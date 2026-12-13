from datetime import datetime, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query
from fastapi.exceptions import RequestValidationError
from pydantic import AwareDatetime

from app.api.deps import Owner, Paging, Repo, owned
from app.core.errors import ConflictError, NotFoundError
from app.core.security import CurrentUser
from app.db.repository import Repository
from app.industries.registry import get_template
from app.schemas.appointment import (
    AppointmentCreate,
    AppointmentOut,
    AppointmentStatus,
    AppointmentUpdate,
)
from app.schemas.common import DAYS
from app.schemas.customer import CustomerIn

router = APIRouter(prefix="/appointments", tags=["appointments"])
MAX_RANGE = timedelta(days=62)


def _invalid(field: str, msg: str) -> RequestValidationError:
    return RequestValidationError([{"loc": ("body", field), "msg": msg, "type": "value_error"}])


def outside_hours(agent: dict, starts: datetime, ends: datetime) -> bool:
    """True when the booking is not fully inside one opening range (agent's timezone)."""
    tz = ZoneInfo(agent.get("timezone") or "UTC")
    s, e = starts.astimezone(tz), ends.astimezone(tz)
    if s.date() != e.date() and e.time().isoformat() != "00:00:00":
        return True
    start_hm = s.strftime("%H:%M")
    end_hm = "24:00" if e.date() != s.date() else e.strftime("%H:%M")
    ranges = (agent.get("business_hours") or {}).get(DAYS[s.weekday()], [])
    return not any(r[0] <= start_hm and end_hm <= r[1] for r in ranges)


_JSON_TYPES = {"string": str, "boolean": bool, "integer": int, "number": int | float}


def _check_details(details: dict, fields: dict[str, dict]) -> dict:
    """Only the template's booking fields, with their JSON-schema type and length."""
    out = {}
    for key, value in details.items():
        spec = fields.get(key)
        if spec is None:
            allowed = ", ".join(fields) or "none"
            raise _invalid(f"details.{key}", f"unknown field; allowed: {allowed}")
        if value is None:
            continue
        expected = _JSON_TYPES.get(spec.get("type", "string"), str)
        if not isinstance(value, expected) or (expected is not bool and isinstance(value, bool)):
            raise _invalid(f"details.{key}", f"must be {spec.get('type', 'string')}")
        if isinstance(value, str) and len(value) > spec.get("maxLength", 500):
            raise _invalid(f"details.{key}", "too long")
        out[key] = value
    return out


async def _customer_id(repo: Repository, owner: CurrentUser, c: CustomerIn | None) -> str | None:
    if c is None or not (c.name or c.phone or c.email):
        return None
    fields = {k: v for k, v in c.model_dump().items() if v is not None}
    if c.phone:  # one customer per phone number per owner
        rows = await repo.upsert("customers", [fields | {"owner_id": owner.id}], "owner_id,phone")
        return rows[0]["id"]
    return (await repo.insert("customers", fields | {"owner_id": owner.id}))["id"]


@router.get("")
async def list_appointments(
    owner: Owner,
    repo: Repo,
    page: Paging,
    from_: Annotated[AwareDatetime, Query(alias="from")],
    to: AwareDatetime,
    agent_id: str | None = None,
    status: AppointmentStatus | None = None,
) -> list[AppointmentOut]:
    """Bookings starting in `[from, to)`, at most 62 days, oldest first."""
    if to <= from_ or to - from_ > MAX_RANGE:
        raise RequestValidationError(
            [{"loc": ("query", "to"), "msg": "to must be after from, at most 62 days",
              "type": "value_error"}]
        )
    filters = [("owner_id", "eq", owner.id), ("starts_at", "gte", from_), ("starts_at", "lt", to)]
    if agent_id is not None:
        await owned(repo, "agents", agent_id, owner)
        filters.append(("agent_id", "eq", agent_id))
    if status is not None:
        filters.append(("status", "eq", status))
    rows = await repo.list(
        "appointments", filters, order="starts_at", limit=page.limit, offset=page.offset
    )
    return [AppointmentOut.model_validate(r) for r in rows]


@router.post("", status_code=201)
async def create_appointment(body: AppointmentCreate, owner: Owner, repo: Repo) -> AppointmentOut:
    """Manual booking by the owner. A full slot gives 409 `Slot is full`."""
    agent = await owned(repo, "agents", str(body.agent_id), owner)
    template = get_template(agent["industry"])
    if template is None or template.booking_label is None:
        raise ConflictError("This agent does not take bookings")

    service = next(
        (s for s in agent.get("services") or [] if s["name"].casefold() == body.service.casefold()),
        None,
    )
    if service is None:
        raise _invalid("service", "unknown service for this agent")
    ends_at = body.ends_at or body.starts_at + timedelta(minutes=service["duration_min"])
    if ends_at <= body.starts_at:
        raise _invalid("ends_at", "ends_at must be after starts_at")
    if body.party_size and agent.get("max_party_size") and body.party_size > agent[
        "max_party_size"
    ]:
        raise _invalid("party_size", f"party size above {agent['max_party_size']}")
    for field in template.booking_required:
        missing = body.party_size is None if field == "party_size" else not body.details.get(field)
        if missing:
            loc = field if field == "party_size" else f"details.{field}"
            raise _invalid(loc, f"{field} is required")

    details = _check_details(body.details, template.booking_fields)
    if outside_hours(agent, body.starts_at, ends_at):
        details["outside_hours"] = True

    row = {
        "agent_id": agent["id"],
        "customer_id": await _customer_id(repo, owner, body.customer),
        "service": service["name"],
        "starts_at": body.starts_at,
        "ends_at": ends_at,
        "party_size": body.party_size,
        "notes": body.notes,
        "details": details,
        "source": "manual",
    }
    booked = await repo.book_appointment(row)
    if booked is None:
        raise ConflictError("Slot is full")
    return AppointmentOut.model_validate(booked)


@router.patch("/{appointment_id}")
async def update_appointment(
    appointment_id: str, body: AppointmentUpdate, owner: Owner, repo: Repo
) -> AppointmentOut:
    """Status may change only from `booked` to `cancelled`, `completed` or `no_show`."""
    current = await owned(repo, "appointments", appointment_id, owner)
    patch = body.model_dump(exclude_unset=True)
    if patch.get("status") is None:
        patch.pop("status", None)
    elif current["status"] != "booked":
        raise ConflictError(f"Cannot change a {current['status']} appointment")
    if not patch:
        return AppointmentOut.model_validate(current)
    row = await repo.update("appointments", appointment_id, owner.id, patch)
    if row is None:
        raise NotFoundError()
    return AppointmentOut.model_validate(row)
