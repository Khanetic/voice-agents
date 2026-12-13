"""Booking tools: availability, book, find, cancel. Caller input is untrusted.

Privacy: a caller only ever sees bookings of the phone number they give, at this agent.
No tool takes a list or a wildcard, so there is no bulk path.
"""

from datetime import date, datetime, timedelta

from pydantic import BaseModel, ConfigDict, Field

from app.industries.registry import get_template
from app.schemas.common import Details
from app.services.booking_rules import find_service, missing_required, validate_details
from app.services.phone import normalize_phone
from app.services.scheduling import available_slots, is_within_hours
from app.services.timeutil import fmt_spoken, parse_local_date, parse_local_time, to_local
from app.tools.common import (
    LEAD_MIN,
    day_bounds,
    day_hours_say,
    hhmm,
    join_words,
    local_start,
    spoken_day,
    tz,
)
from app.tools.registry import ToolContext, tool

MAX_DAYS_AHEAD = 14  # how far "next free day" searches
SAY_DATE = "I didn't catch the date. Which day would you like?"
SAY_TIME = "I didn't catch the time. What time would you like?"
SAY_PHONE = "Sorry, I didn't get a valid phone number. Could you say it again, digit by digit?"
FIELD_QUESTIONS = {
    "party_size": "How many people will it be?",
    "address": "What's the full address?",
    "problem": "Can you briefly describe the problem?",
}

DateStr = Field(max_length=40, description="YYYY-MM-DD, or today / tomorrow")
TimeStr = Field(max_length=20, description="HH:MM, 24-hour, local time")
PhoneStr = Field(max_length=40, description="Caller's phone number")


class AvailabilityArgs(BaseModel):
    model_config = ConfigDict(extra="ignore")
    date: str = DateStr
    service: str = Field(min_length=1, max_length=80)


class BookArgs(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    date: str = DateStr
    time: str = TimeStr
    service: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=120)
    phone: str = PhoneStr
    party_size: int | None = Field(default=None, ge=1, le=500)
    details: Details = Field(default_factory=dict)
    notes: str | None = Field(default=None, max_length=500)


class FindArgs(BaseModel):
    model_config = ConfigDict(extra="ignore")
    phone: str = PhoneStr


class CancelArgs(BaseModel):
    model_config = ConfigDict(extra="ignore")
    phone: str = PhoneStr
    date: str = DateStr
    time: str = TimeStr


# --- helpers ------------------------------------------------------------------
async def _bookings_on(ctx: ToolContext, day: date) -> list[dict]:
    start, end = day_bounds(day, tz(ctx))
    return await ctx.repo.list(
        "appointments",
        [("agent_id", "eq", ctx.agent["id"]), ("status", "eq", "booked"),
         ("starts_at", "lt", end), ("ends_at", "gt", start)],
        limit=1000,
    )


async def _free(ctx: ToolContext, day: date, service: dict, limit: int | None) -> list[datetime]:
    a = ctx.agent
    return available_slots(
        day=day, duration_min=service["duration_min"], hours=a.get("business_hours"),
        tz=tz(ctx), interval_min=a.get("slot_interval_min") or 30,
        capacity=a.get("capacity") or 1, bookings=await _bookings_on(ctx, day), now=ctx.now,
        lead_min=LEAD_MIN, limit=limit,
    )


async def _next_free_day(ctx: ToolContext, after: date, service: dict
                         ) -> tuple[date, list[datetime]] | None:
    for i in range(1, MAX_DAYS_AHEAD + 1):
        day = after + timedelta(days=i)
        slots = await _free(ctx, day, service, limit=3)
        if slots:
            return day, slots
    return None


async def _customer(ctx: ToolContext, phone: str) -> dict | None:
    rows = await ctx.repo.list(
        "customers", [("owner_id", "eq", ctx.owner_id), ("phone", "eq", phone)], limit=1
    )
    return rows[0] if rows else None


def _services_say(agent: dict) -> str:
    names = [s["name"] for s in agent.get("services") or []]
    return f"We offer {join_words(names)}." if names else "There are no bookable services."


def _today(ctx: ToolContext) -> date:
    return to_local(ctx.now, tz(ctx)).date()


# --- tools ------------------------------------------------------------------
@tool("check_availability", "Free start times for a service on a date (local time).",
      AvailabilityArgs)
async def check_availability(ctx: ToolContext, args: AvailabilityArgs) -> dict:
    zone = tz(ctx)
    day = parse_local_date(args.date, zone, now=ctx.now)
    if day is None:
        return {"ok": False, "say": SAY_DATE}
    if day < _today(ctx):
        return {"ok": False, "say": "That date is in the past. Which day would you like?"}
    service = find_service(ctx.agent, args.service)
    if service is None:
        names = [s["name"] for s in ctx.agent.get("services") or []]
        return {"ok": False, "say": f"I don't know that service. {_services_say(ctx.agent)}",
                "services": names}

    slots = await _free(ctx, day, service, limit=6)
    if slots:
        times = [hhmm(s, zone) for s in slots]
        return {"ok": True, "date": day.isoformat(), "slots": times,
                "say": f"On {spoken_day(day)} I have {join_words(times)}."}
    nxt = await _next_free_day(ctx, day, service)
    if nxt is None:
        return {"ok": True, "date": day.isoformat(), "slots": [],
                "say": f"Sorry, nothing is free on {spoken_day(day)} or the two weeks after. "
                       "I can take a message instead."}
    next_day, next_slots = nxt
    times = [hhmm(s, zone) for s in next_slots]
    return {"ok": True, "date": day.isoformat(), "slots": [],
            "next_date": next_day.isoformat(), "next_slots": times,
            "say": f"Nothing is free on {spoken_day(day)}. The next free day is "
                   f"{spoken_day(next_day)}, for example at {join_words(times)}."}


@tool("book_appointment", "Book a service at a date and time for the caller. Confirm the "
      "details with the caller first.", BookArgs)
async def book_appointment(ctx: ToolContext, args: BookArgs) -> dict:
    a, zone = ctx.agent, tz(ctx)
    template = get_template(a.get("industry"))
    if template is None or template.booking_label is None:
        return {"ok": False, "say": "I can't make bookings here. I can take a message instead."}

    phone = normalize_phone(args.phone)
    if phone is None:
        return {"ok": False, "say": SAY_PHONE}
    day = parse_local_date(args.date, zone, now=ctx.now)
    if day is None:
        return {"ok": False, "say": SAY_DATE}
    t = parse_local_time(args.time)
    if t is None:
        return {"ok": False, "say": SAY_TIME}
    start = local_start(day, t, zone)
    if start is None:
        return {"ok": False, "say": "That time doesn't exist on that day because of the clock "
                                    "change. Could you pick another time?"}
    service = find_service(a, args.service)
    if service is None:
        return {"ok": False, "say": f"I don't know that service. {_services_say(a)}"}
    end = start + timedelta(minutes=service["duration_min"])

    if start < ctx.now + timedelta(minutes=LEAD_MIN):
        return {"ok": False, "say": "That's too soon or already past. Could you pick a later "
                                    "time?"}
    if not is_within_hours(start, end, a.get("business_hours"), zone):
        return {"ok": False, "say": f"That's outside our opening hours. "
                                    f"{day_hours_say(a, day)}"}
    max_party = a.get("max_party_size")
    if args.party_size and max_party and args.party_size > max_party:
        return {"ok": False, "suggest": "take_message",
                "say": f"For groups larger than {max_party}, our events team handles the "
                       "booking. Shall I take a message for them?"}
    try:
        details = validate_details(args.details, template.booking_fields)
    except ValueError as e:
        return {"ok": False, "say": f"I couldn't use the {str(e.args[0]).replace('_', ' ')}. "
                                    "Could you repeat it?"}
    missing = missing_required(template.booking_required, args.party_size, details)
    if missing:
        field = missing[0]
        return {"ok": False, "missing": missing,
                "say": FIELD_QUESTIONS.get(field, f"What is the {field.replace('_', ' ')}?")}

    # Idempotent: a retry of the same request returns the booking it already made.
    customer = await _customer(ctx, phone)
    if customer is not None:
        existing = await ctx.repo.list(
            "appointments",
            [("agent_id", "eq", a["id"]), ("customer_id", "eq", customer["id"]),
             ("status", "eq", "booked"), ("starts_at", "eq", start)],
            limit=1,
        )
        if existing:
            return {"ok": True, "ref": existing[0]["id"], "already_booked": True,
                    "say": f"You're already booked for {service['name']} on "
                           f"{fmt_spoken(start)}."}

    rows = await ctx.repo.upsert(
        "customers", [{"owner_id": ctx.owner_id, "phone": phone, "name": args.name}],
        "owner_id,phone",
    )
    booked = await ctx.repo.book_appointment({
        "agent_id": a["id"], "customer_id": rows[0]["id"], "call_id": ctx.call_id,
        "service": service["name"], "starts_at": start, "ends_at": end,
        "party_size": args.party_size, "notes": args.notes, "details": details,
        "source": "voice",
    })
    if booked is not None:
        return {"ok": True, "ref": booked["id"], "starts_at": start.isoformat(),
                "say": f"Done. {args.name}, you're booked for {service['name']} on "
                       f"{fmt_spoken(start)}."}

    # Full: up to 3 nearest free times that day, else the next free day.
    same_day = await _free(ctx, day, service, limit=None)
    nearest = sorted(sorted(same_day, key=lambda s: abs(s - start))[:3])
    if nearest:
        times = [hhmm(s, zone) for s in nearest]
        return {"ok": False, "alternatives": [s.isoformat() for s in nearest],
                "say": f"Sorry, {hhmm(start, zone)} is taken. I could do {join_words(times)} "
                       "instead."}
    nxt = await _next_free_day(ctx, day, service)
    if nxt is None:
        return {"ok": False, "alternatives": [],
                "say": "Sorry, that time is taken and nothing is free soon. "
                       "I can take a message instead."}
    next_day, slots = nxt
    return {"ok": False, "alternatives": [s.isoformat() for s in slots],
            "say": f"Sorry, that day is fully booked. On {spoken_day(next_day)} I could do "
                   f"{join_words([hhmm(s, zone) for s in slots])}."}


@tool("find_appointments", "Upcoming bookings for the caller's phone number (max 3).", FindArgs)
async def find_appointments(ctx: ToolContext, args: FindArgs) -> dict:
    phone = normalize_phone(args.phone)
    if phone is None:
        return {"ok": False, "say": SAY_PHONE}
    customer = await _customer(ctx, phone)
    rows = [] if customer is None else await ctx.repo.list(
        "appointments",
        [("agent_id", "eq", ctx.agent["id"]), ("customer_id", "eq", customer["id"]),
         ("status", "eq", "booked"), ("starts_at", "gte", ctx.now)],
        order="starts_at", limit=3,
    )
    if not rows:
        return {"ok": True, "appointments": [],
                "say": "I can't find any upcoming bookings for that number."}
    zone = tz(ctx)
    items = [{"service": r["service"],
              "starts_at": to_local(datetime.fromisoformat(r["starts_at"]), zone).isoformat()}
             for r in rows]
    spoken = [f"{r['service']} on {fmt_spoken(datetime.fromisoformat(r['starts_at']))}"
              for r in items]
    return {"ok": True, "appointments": items,
            "say": f"I found {len(items)}: {join_words(spoken)}."}


@tool("cancel_appointment", "Cancel one booking: needs the caller's phone number plus the exact "
      "date and time of the booking.", CancelArgs)
async def cancel_appointment(ctx: ToolContext, args: CancelArgs) -> dict:
    zone = tz(ctx)
    phone = normalize_phone(args.phone)
    if phone is None:
        return {"ok": False, "say": SAY_PHONE}
    day = parse_local_date(args.date, zone, now=ctx.now)
    if day is None:
        return {"ok": False, "say": SAY_DATE}
    t = parse_local_time(args.time)
    if t is None:
        return {"ok": False, "say": SAY_TIME}
    start = local_start(day, t, zone)
    customer = await _customer(ctx, phone)
    rows = [] if customer is None or start is None else await ctx.repo.list(
        "appointments",
        [("agent_id", "eq", ctx.agent["id"]), ("customer_id", "eq", customer["id"]),
         ("status", "eq", "booked"), ("starts_at", "eq", start)],
        limit=1,
    )
    if not rows:
        return {"ok": False,
                "say": "I can't find a booking for that number at that date and time."}
    updated = await ctx.repo.update("appointments", rows[0]["id"], ctx.owner_id,
                                    {"status": "cancelled"})
    if updated is None:
        return {"ok": False, "say": "I couldn't cancel that booking. I can take a message."}
    return {"ok": True, "ref": updated["id"],
            "say": f"Your {updated['service']} on {fmt_spoken(start)} is cancelled."}
