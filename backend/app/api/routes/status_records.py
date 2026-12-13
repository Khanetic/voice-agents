import csv
import io
import re
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from pydantic import ValidationError

from app.api.deps import Owner, Paging, Repo, owned
from app.schemas.status_record import StatusRecordIn, StatusRecordOut

router = APIRouter(prefix="/status-records", tags=["status records"])

ON_CONFLICT = "agent_id,kind,reference"
MAX_BYTES = 1024 * 1024
MAX_ROWS = 5000
CHUNK = 500
CORE_COLUMNS = {"kind", "reference", "customer_phone", "customer_email", "status"}
# reference prefix search; no PostgREST wildcards or list syntax from the client
RefPrefix = Annotated[str | None, Query(max_length=64, pattern=r"^[A-Za-z0-9 ._/#-]+$")]


def _row_for_db(rec: StatusRecordIn, owner_id: str) -> dict:
    return rec.model_dump(mode="json") | {"owner_id": owner_id}


def _first_error(e: ValidationError) -> str:
    err = e.errors(include_url=False)[0]
    loc = ".".join(str(p) for p in err["loc"])
    msg = err["msg"].removeprefix("Value error, ")
    return f"{loc}: {msg}" if loc else msg


@router.get("")
async def list_status_records(
    owner: Owner, repo: Repo, page: Paging, agent_id: str | None = None, q: RefPrefix = None
) -> list[StatusRecordOut]:
    """Status records, newest first. `q` matches the start of the reference."""
    filters = [("owner_id", "eq", owner.id)]
    if agent_id is not None:
        await owned(repo, "agents", agent_id, owner)
        filters.append(("agent_id", "eq", agent_id))
    if q:
        filters.append(("reference", "ilike", f"{q}*"))
    rows = await repo.list(
        "status_records", filters, order="created_at", desc=True,
        limit=page.limit, offset=page.offset,
    )
    return [StatusRecordOut.model_validate(r) for r in rows]


@router.post("", status_code=201)
async def upsert_status_record(body: StatusRecordIn, owner: Owner, repo: Repo) -> StatusRecordOut:
    """Create, or update the record with the same agent, kind and reference."""
    await owned(repo, "agents", str(body.agent_id), owner)
    rows = await repo.upsert("status_records", [_row_for_db(body, owner.id)], ON_CONFLICT)
    return StatusRecordOut.model_validate(rows[0])


@router.post("/import")
async def import_status_records(
    owner: Owner,
    repo: Repo,
    agent_id: Annotated[str, Form()],
    file: Annotated[UploadFile, File(description="CSV, max 1 MB / 5000 rows")],
) -> dict:
    """CSV columns: kind, reference, customer_phone, customer_email, status, eta, tracking_url.
    Other columns go to `details`. Valid rows are upserted; invalid rows are listed by
    data-row number (1 = first row after the header)."""
    await owned(repo, "agents", agent_id, owner)
    raw = await file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "File larger than 1 MB")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise HTTPException(422, "File must be UTF-8 CSV") from e

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or "reference" not in reader.fieldnames:
        raise HTTPException(422, "CSV needs a header row with at least 'reference' and 'status'")

    valid: dict[tuple[str, str], dict] = {}  # last row wins per (kind, reference)
    errors: list[dict] = []
    for i, line in enumerate(reader, start=1):
        if i > MAX_ROWS:
            raise HTTPException(413, f"More than {MAX_ROWS} rows")
        line = {
            (k or "").strip().lower(): (v or "").strip()
            for k, v in line.items()
            if k is not None and not isinstance(v, list)
        }
        details = {
            re.sub(r"[^a-z0-9_]", "_", k)[:40]: v
            for k, v in line.items()
            if k not in CORE_COLUMNS and k and v
        }
        try:
            rec = StatusRecordIn(
                agent_id=agent_id,
                kind=line.get("kind") or "order",
                reference=line.get("reference", ""),
                customer_phone=line.get("customer_phone") or None,
                customer_email=line.get("customer_email") or None,
                status=line.get("status", ""),
                details=details,
            )
        except ValidationError as e:
            errors.append({"row": i, "detail": _first_error(e)})
            continue
        valid[(rec.kind, rec.reference)] = _row_for_db(rec, owner.id)

    rows = list(valid.values())
    for start in range(0, len(rows), CHUNK):
        await repo.upsert("status_records", rows[start : start + CHUNK], ON_CONFLICT)
    return {"imported": len(rows), "errors": errors}
