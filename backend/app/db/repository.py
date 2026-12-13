"""Data access: one small interface, two backends.

`InMemoryRepository` is for unit tests and quick local runs. `SupabaseRepository` talks to
PostgREST with the service-role key, which bypasses RLS: every owner-facing call must pass
`owner_id` (constitution §1). Both backends raise the same errors so tests catch what
Postgres would.
"""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import re
import uuid
from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, date, datetime
from typing import Annotated, Any, Protocol

import httpx
from fastapi import Depends, HTTPException, Request

from app.core.config import Settings, get_settings
from app.core.errors import ConflictError, RepositoryError

log = logging.getLogger(__name__)

Filter = tuple[str, str, Any]  # (column, op, value)
OPS = frozenset({"eq", "neq", "gt", "gte", "lt", "lte", "in", "is", "ilike"})
TIMEOUT_SEC = 10.0


class Repository(Protocol):
    async def insert(self, table: str, row: dict) -> dict: ...
    async def get(self, table: str, id: str, owner_id: str | None = None) -> dict | None: ...
    async def list(
        self,
        table: str,
        filters: list[Filter] | None = None,
        order: str | None = None,
        desc: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict]: ...
    async def count(self, table: str, filters: list[Filter] | None = None) -> int: ...
    async def update(self, table: str, id: str, owner_id: str, patch: dict) -> dict | None: ...
    async def upsert(self, table: str, rows: list[dict], on_conflict: str) -> list[dict]: ...
    async def delete(self, table: str, id: str, owner_id: str) -> bool: ...
    async def book_appointment(self, row: dict) -> dict | None: ...  # None = slot full


# --- helpers shared by both backends ----------------------------------------
def is_uuid(value: Any) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except ValueError:
        return False


def to_jsonable(value: Any) -> Any:
    """Datetimes -> ISO (UTC), UUIDs -> str, recursively."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise ValueError("naive datetime")  # constitution: no naive datetimes
        return value.astimezone(UTC).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, dict):
        return {k: to_jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [to_jsonable(v) for v in value]
    return value


def _check_filters(filters: Iterable[Filter]) -> None:
    for col, op, _ in filters:
        if op not in OPS:
            raise ValueError(f"unsupported filter op {op!r}")
        if not re.fullmatch(r"[a-z_][a-z0-9_]*", col):
            raise ValueError(f"bad column {col!r}")


# --- in-memory backend --------------------------------------------------------
_DEFAULTS: dict[str, dict[str, Any]] = {
    "agents": {
        "timezone": "Europe/Berlin",
        "language": "en",
        "business_hours": {
            "monday": [["09:00", "17:00"]],
            "tuesday": [["09:00", "17:00"]],
            "wednesday": [["09:00", "17:00"]],
            "thursday": [["09:00", "17:00"]],
            "friday": [["09:00", "17:00"]],
            "saturday": [],
            "sunday": [],
        },
        "services": [],
        "capacity": 1,
        "slot_interval_min": 30,
        "is_public": False,
    },
    "calls": {
        "provider": "elevenlabs",
        "channel": "web_voice",
        "status": "active",
        "transcript": [],
    },
    "appointments": {"status": "booked", "details": {}, "source": "voice"},
    "inbox_items": {"kind": "message", "urgency": "normal", "status": "open"},
    "status_records": {"kind": "order", "details": {}},
    "customers": {},
}
# unique keys enforced like Postgres (rows with a null in the key never clash)
_UNIQUE: dict[str, list[tuple[str, ...]]] = {
    "customers": [("owner_id", "phone")],
    "status_records": [("agent_id", "kind", "reference")],
    "calls": [("provider", "external_id")],
}
# child tables removed when their agent is deleted (on delete cascade)
_CASCADE_ON_AGENT = ("calls", "appointments", "inbox_items", "status_records")

_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")


def _cmp(value: Any) -> Any:
    """Make ISO timestamps comparable regardless of their offset."""
    if isinstance(value, datetime):
        return value.astimezone(UTC)
    if isinstance(value, str) and _ISO_RE.match(value):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)
        except ValueError:
            return value
    return value


def _ilike(value: Any, pattern: str) -> bool:
    if value is None:
        return False
    parts = re.split(r"[*%]", pattern)
    regex = ".*".join(re.escape(p) for p in parts)
    return re.fullmatch(regex, str(value), flags=re.IGNORECASE | re.DOTALL) is not None


def _match(row: dict, f: Filter) -> bool:
    col, op, val = f
    cur = row.get(col)
    if op == "is":
        return cur is val if val in (None, True, False) else False
    if op == "in":
        return str(cur) in {str(v) for v in val}
    if op == "ilike":
        return _ilike(cur, val)
    if cur is None:
        return False  # SQL: comparison with null is never true
    a, b = _cmp(cur), _cmp(to_jsonable(val))
    if isinstance(a, datetime) != isinstance(b, datetime):
        a, b = str(cur), str(to_jsonable(val))
    if op == "eq":
        return str(a) == str(b) if isinstance(a, str) or isinstance(b, str) else a == b
    if op == "neq":
        return not _match(row, (col, "eq", val))
    try:
        return {"gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b}[op]
    except TypeError:
        return False


class InMemoryRepository:
    def __init__(self) -> None:
        self.tables: dict[str, dict[str, dict]] = defaultdict(dict)
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    # internal ---------------------------------------------------------------
    def _now(self) -> str:
        return datetime.now(UTC).isoformat()

    def _check_unique(self, table: str, row: dict, skip_id: str | None = None) -> None:
        for cols in _UNIQUE.get(table, []):
            if any(row.get(c) is None for c in cols):
                continue
            for other in self.tables[table].values():
                if other["id"] != skip_id and all(
                    str(other.get(c)) == str(row.get(c)) for c in cols
                ):
                    raise ConflictError(f"duplicate key on {table}{cols}")

    def _new_row(self, table: str, row: dict) -> dict:
        now = self._now()
        new = copy.deepcopy(_DEFAULTS.get(table, {})) | to_jsonable(row)
        new.setdefault("id", str(uuid.uuid4()))
        new["created_at"] = now
        new["updated_at"] = now
        if table == "calls":
            new.setdefault("started_at", now)
        return new

    # interface ---------------------------------------------------------------
    async def insert(self, table: str, row: dict) -> dict:
        new = self._new_row(table, row)
        self._check_unique(table, new)
        self.tables[table][new["id"]] = new
        return copy.deepcopy(new)

    async def get(self, table: str, id: str, owner_id: str | None = None) -> dict | None:
        row = self.tables[table].get(str(id))
        if row is None or (owner_id is not None and row["owner_id"] != str(owner_id)):
            return None
        return copy.deepcopy(row)

    async def list(
        self,
        table: str,
        filters: list[Filter] | None = None,
        order: str | None = None,
        desc: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict]:
        filters = filters or []
        _check_filters(filters)
        rows = [r for r in self.tables[table].values() if all(_match(r, f) for f in filters)]
        if order:
            present = [r for r in rows if r.get(order) is not None]
            missing = [r for r in rows if r.get(order) is None]
            present.sort(key=lambda r: _cmp(r[order]), reverse=desc)
            rows = present + missing  # Postgres: nulls last on asc, first on desc
            if desc:
                rows = missing + present
        return copy.deepcopy(rows[offset : offset + limit])

    async def count(self, table: str, filters: list[Filter] | None = None) -> int:
        filters = filters or []
        _check_filters(filters)
        return sum(all(_match(r, f) for f in filters) for r in self.tables[table].values())

    async def update(self, table: str, id: str, owner_id: str, patch: dict) -> dict | None:
        row = self.tables[table].get(str(id))
        if row is None or row["owner_id"] != str(owner_id):
            return None
        new = row | to_jsonable({k: v for k, v in patch.items() if k not in ("id", "owner_id")})
        new["updated_at"] = self._now()
        self._check_unique(table, new, skip_id=row["id"])
        self.tables[table][row["id"]] = new
        return copy.deepcopy(new)

    async def upsert(self, table: str, rows: list[dict], on_conflict: str) -> list[dict]:
        cols = tuple(c.strip() for c in on_conflict.split(","))
        out = []
        for row in rows:
            row = to_jsonable(row)
            existing = next(
                (
                    r
                    for r in self.tables[table].values()
                    if all(str(r.get(c)) == str(row.get(c)) for c in cols)
                ),
                None,
            )
            if existing is None:
                out.append(await self.insert(table, row))
            else:
                new = existing | {k: v for k, v in row.items() if k != "id"}
                new["updated_at"] = self._now()
                self._check_unique(table, new, skip_id=existing["id"])
                self.tables[table][existing["id"]] = new
                out.append(copy.deepcopy(new))
        return out

    async def delete(self, table: str, id: str, owner_id: str) -> bool:
        row = self.tables[table].get(str(id))
        if row is None or row["owner_id"] != str(owner_id):
            return False
        del self.tables[table][row["id"]]
        if table == "agents":
            for child in _CASCADE_ON_AGENT:
                self.tables[child] = {
                    k: v for k, v in self.tables[child].items() if v.get("agent_id") != row["id"]
                }
        return True

    async def book_appointment(self, row: dict) -> dict | None:
        """Mirror of the SQL function: lock per agent, owner+capacity from the agent row."""
        agent_id = str(row["agent_id"]).lower()
        async with self._locks[agent_id]:
            agent = self.tables["agents"].get(agent_id)
            if agent is None:
                raise RepositoryError(f"agent {agent_id} not found")
            await asyncio.sleep(0)  # yield, so the lock is what keeps bookings apart
            starts, ends = _cmp(to_jsonable(row["starts_at"])), _cmp(to_jsonable(row["ends_at"]))
            taken = sum(
                1
                for a in self.tables["appointments"].values()
                if a["agent_id"] == agent_id
                and a["status"] == "booked"
                and _cmp(a["starts_at"]) < ends
                and _cmp(a["ends_at"]) > starts
            )
            if taken >= agent["capacity"]:
                return None
            allowed = (
                "customer_id call_id service starts_at ends_at party_size notes details source"
            ).split()
            new = {k: row[k] for k in allowed if row.get(k) is not None}
            return await self.insert(
                "appointments", new | {"agent_id": agent_id, "owner_id": agent["owner_id"]}
            )


# --- Supabase (PostgREST) backend ---------------------------------------------
def _fmt(value: Any) -> str:
    value = to_jsonable(value)
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _quote_in(value: Any) -> str:
    s = _fmt(value)
    if re.search(r'[,()"\s]', s):
        s = '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return s


def filter_params(filters: Iterable[Filter]) -> list[tuple[str, str]]:
    """(column, op, value) -> PostgREST query params. httpx URL-encodes the values."""
    filters = list(filters)
    _check_filters(filters)
    params = []
    for col, op, val in filters:
        if op == "in":
            params.append((col, "in.(" + ",".join(_quote_in(v) for v in val) + ")"))
        elif op == "is":
            if val not in (None, True, False):
                raise ValueError("'is' takes None, True or False")
            params.append((col, f"is.{_fmt(val)}"))
        else:
            params.append((col, f"{op}.{_fmt(val)}"))
    return params


class SupabaseRepository:
    def __init__(self, base_url: str, key: str, client: httpx.AsyncClient):
        self.rest = base_url.rstrip("/") + "/rest/v1"
        self.client = client
        self.headers = {
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        }

    async def _request(
        self,
        method: str,
        path: str,
        params: list[tuple[str, str]] | None = None,
        body: Any = None,
        headers: dict | None = None,
    ) -> httpx.Response:
        try:
            r = await self.client.request(
                method,
                f"{self.rest}/{path}",
                params=params,
                content=None if body is None else json.dumps(to_jsonable(body)),
                headers=self.headers | (headers or {}),
                timeout=TIMEOUT_SEC,
            )
        except httpx.HTTPError as e:
            log.error("postgrest unreachable", extra={"path": path, "error": type(e).__name__})
            raise RepositoryError(f"postgrest unreachable: {type(e).__name__}") from e
        if r.status_code >= 400:
            try:
                err = r.json()
            except ValueError:
                err = None
            code = err.get("code") if isinstance(err, dict) else None
            log.warning(
                "postgrest error", extra={"path": path, "status_code": r.status_code, "pg": code}
            )
            if r.status_code == 409 or code == "23505":
                raise ConflictError()
            raise RepositoryError(f"postgrest {r.status_code} {code}")
        return r

    @staticmethod
    def _owner_params(id: str, owner_id: str | None) -> list[tuple[str, str]]:
        params = [("id", f"eq.{id}")]
        if owner_id is not None:
            params.append(("owner_id", f"eq.{owner_id}"))
        return params

    async def insert(self, table: str, row: dict) -> dict:
        r = await self._request("POST", table, body=row)
        return r.json()[0]

    async def get(self, table: str, id: str, owner_id: str | None = None) -> dict | None:
        if not is_uuid(id) or (owner_id is not None and not is_uuid(owner_id)):
            return None  # malformed id -> not found, not a Postgres 400
        r = await self._request("GET", table, params=self._owner_params(id, owner_id))
        rows = r.json()
        return rows[0] if rows else None

    async def list(
        self,
        table: str,
        filters: list[Filter] | None = None,
        order: str | None = None,
        desc: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict]:
        params = filter_params(filters or [])
        if order:
            params.append(("order", f"{order}.{'desc' if desc else 'asc'}"))
        params += [("limit", str(limit)), ("offset", str(offset))]
        r = await self._request("GET", table, params=params)
        return r.json()

    async def count(self, table: str, filters: list[Filter] | None = None) -> int:
        params = [("select", "id"), *filter_params(filters or [])]
        r = await self._request(
            "GET", table, params=params, headers={"Prefer": "count=exact", "Range": "0-0"}
        )
        total = r.headers.get("content-range", "*/0").rsplit("/", 1)[-1]
        return int(total) if total.isdigit() else 0

    async def update(self, table: str, id: str, owner_id: str, patch: dict) -> dict | None:
        if not is_uuid(id) or not is_uuid(owner_id):
            return None
        patch = {k: v for k, v in patch.items() if k not in ("id", "owner_id")}
        r = await self._request(
            "PATCH", table, params=self._owner_params(id, owner_id), body=patch
        )
        rows = r.json()
        return rows[0] if rows else None

    async def upsert(self, table: str, rows: list[dict], on_conflict: str) -> list[dict]:
        if not rows:
            return []
        r = await self._request(
            "POST",
            table,
            params=[("on_conflict", on_conflict)],
            body=rows,
            headers={"Prefer": "resolution=merge-duplicates,return=representation"},
        )
        return r.json()

    async def delete(self, table: str, id: str, owner_id: str) -> bool:
        if not is_uuid(id) or not is_uuid(owner_id):
            return False
        r = await self._request("DELETE", table, params=self._owner_params(id, owner_id))
        return bool(r.json())

    async def book_appointment(self, row: dict) -> dict | None:
        r = await self._request("POST", "rpc/book_appointment", body={"p": row})
        result = r.json()
        return result[0] if result else None


# --- FastAPI dependency -----------------------------------------------------
_memory_repo: InMemoryRepository | None = None


def memory_repository() -> InMemoryRepository:
    global _memory_repo
    if _memory_repo is None:
        _memory_repo = InMemoryRepository()
    return _memory_repo


def get_repository(
    request: Request, s: Annotated[Settings, Depends(get_settings)]
) -> Repository:
    if s.database_backend == "memory":
        return memory_repository()
    client = getattr(request.app.state, "http", None)
    if not s.supabase_url or not s.supabase_service_role_key or client is None:
        raise HTTPException(503, "Database not configured")  # fail closed
    return SupabaseRepository(s.supabase_url, s.supabase_service_role_key, client)
