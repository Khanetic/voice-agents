"""One contract, two backends. Supabase runs only when local Supabase is reachable."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from app.core.config import Settings
from app.core.errors import ConflictError
from app.db.repository import InMemoryRepository, SupabaseRepository

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
SLOT = datetime(2030, 1, 7, 10, 0, tzinfo=UTC)


def _supabase_settings() -> Settings | None:
    s = Settings(_env_file=ENV_FILE)
    if not s.supabase_url or not s.supabase_service_role_key:
        return None
    try:
        httpx.get(f"{s.supabase_url}/rest/v1/", timeout=2, headers={"apikey": "x"})
    except httpx.HTTPError:
        return None
    return s


class Ctx:
    """A repo plus two owners, each with one agent."""

    def __init__(self, repo, owners):
        self.repo = repo
        self.a, self.b = owners
        self.agent_a: dict = {}
        self.agent_b: dict = {}


async def _admin_users(s: Settings, client: httpx.AsyncClient, n: int) -> list[str]:
    h = {"apikey": s.supabase_service_role_key,
         "Authorization": f"Bearer {s.supabase_service_role_key}"}
    ids = []
    for _ in range(n):
        r = await client.post(
            f"{s.supabase_url}/auth/v1/admin/users",
            headers=h,
            json={"email": f"t-{uuid.uuid4().hex[:10]}@example.test",
                  "password": uuid.uuid4().hex, "email_confirm": True},
        )
        r.raise_for_status()
        ids.append(r.json()["id"])
    return ids


async def _delete_users(s: Settings, client: httpx.AsyncClient, ids: list[str]) -> None:
    h = {"apikey": s.supabase_service_role_key,
         "Authorization": f"Bearer {s.supabase_service_role_key}"}
    for uid in ids:
        await client.delete(f"{s.supabase_url}/auth/v1/admin/users/{uid}", headers=h)


@pytest.fixture(params=["memory", pytest.param("supabase", marks=pytest.mark.integration)])
async def ctx(request):
    if request.param == "memory":
        c = Ctx(InMemoryRepository(), [str(uuid.uuid4()), str(uuid.uuid4())])
        client = None
    else:
        s = _supabase_settings()
        if s is None:
            pytest.skip("local Supabase not reachable")
        client = httpx.AsyncClient()
        owners = await _admin_users(s, client, 2)
        c = Ctx(SupabaseRepository(s.supabase_url, s.supabase_service_role_key, client), owners)
    c.agent_a = await c.repo.insert(
        "agents", {"owner_id": c.a, "name": "A", "industry": "salon", "business_name": "A Co"}
    )
    c.agent_b = await c.repo.insert(
        "agents", {"owner_id": c.b, "name": "B", "industry": "salon", "business_name": "B Co"}
    )
    yield c
    if client is not None:
        await _delete_users(s, client, [c.a, c.b])  # cascades every row
        await client.aclose()


def booking(agent_id: str, start: datetime = SLOT, minutes: int = 30) -> dict:
    return {
        "agent_id": agent_id,
        "service": "Haircut",
        "starts_at": start,
        "ends_at": start + timedelta(minutes=minutes),
        "source": "manual",
    }


# --- basic CRUD --------------------------------------------------------------
async def test_insert_sets_id_timestamps_and_defaults(ctx):
    a = ctx.agent_a
    assert uuid.UUID(a["id"]) and a["created_at"] and a["updated_at"]
    assert a["capacity"] == 1 and a["timezone"] == "Europe/Berlin"


async def test_get_scoped_by_owner(ctx):
    assert (await ctx.repo.get("agents", ctx.agent_a["id"], owner_id=ctx.a))["name"] == "A"
    assert await ctx.repo.get("agents", ctx.agent_a["id"], owner_id=ctx.b) is None


async def test_get_without_owner_for_trusted_paths(ctx):
    assert (await ctx.repo.get("agents", ctx.agent_b["id"]))["name"] == "B"


async def test_get_malformed_or_missing_id(ctx):
    assert await ctx.repo.get("agents", "not-a-uuid", owner_id=ctx.a) is None
    assert await ctx.repo.get("agents", str(uuid.uuid4()), owner_id=ctx.a) is None


async def test_update_other_owner_changes_nothing(ctx):
    assert await ctx.repo.update("agents", ctx.agent_a["id"], ctx.b, {"name": "hacked"}) is None
    assert (await ctx.repo.get("agents", ctx.agent_a["id"]))["name"] == "A"
    updated = await ctx.repo.update("agents", ctx.agent_a["id"], ctx.a, {"name": "A2"})
    assert updated["name"] == "A2"


async def test_delete_other_owner_changes_nothing(ctx):
    assert await ctx.repo.delete("agents", ctx.agent_a["id"], ctx.b) is False
    assert await ctx.repo.get("agents", ctx.agent_a["id"]) is not None
    assert await ctx.repo.delete("agents", ctx.agent_a["id"], ctx.a) is True
    assert await ctx.repo.get("agents", ctx.agent_a["id"]) is None


async def test_delete_agent_cascades(ctx):
    await ctx.repo.insert(
        "inbox_items", {"owner_id": ctx.a, "agent_id": ctx.agent_a["id"], "body": "hi"}
    )
    await ctx.repo.delete("agents", ctx.agent_a["id"], ctx.a)
    assert await ctx.repo.count("inbox_items", [("owner_id", "eq", ctx.a)]) == 0


async def test_list_filters_order_paging_count(ctx):
    for i, urgency in enumerate(["low", "high", "normal", "high"]):
        await ctx.repo.insert(
            "inbox_items",
            {"owner_id": ctx.a, "agent_id": ctx.agent_a["id"], "body": f"m{i}",
             "urgency": urgency},
        )
    own = [("owner_id", "eq", ctx.a)]
    rows = await ctx.repo.list("inbox_items", own, order="body", desc=True, limit=2, offset=1)
    assert [r["body"] for r in rows] == ["m2", "m1"]
    high = await ctx.repo.list("inbox_items", [*own, ("urgency", "in", ["high", "low"])])
    assert len(high) == 3
    assert await ctx.repo.count("inbox_items", [*own, ("urgency", "eq", "high")]) == 2
    assert await ctx.repo.count("inbox_items", [*own, ("call_id", "is", None)]) == 4
    assert await ctx.repo.count("inbox_items", [*own, ("body", "ilike", "M*")]) == 4


async def test_unique_customer_phone_conflict(ctx):
    row = {"owner_id": ctx.a, "phone": "+4930123456"}
    await ctx.repo.insert("customers", row)
    with pytest.raises(ConflictError):
        await ctx.repo.insert("customers", row)
    await ctx.repo.insert("customers", row | {"owner_id": ctx.b})  # other owner: fine


async def test_upsert_status_record_updates_not_duplicates(ctx):
    row = {"owner_id": ctx.a, "agent_id": ctx.agent_a["id"], "kind": "order",
           "reference": "A-1", "status": "packed"}
    first = (await ctx.repo.upsert("status_records", [row], "agent_id,kind,reference"))[0]
    second = (
        await ctx.repo.upsert(
            "status_records", [row | {"status": "shipped"}], "agent_id,kind,reference"
        )
    )[0]
    assert first["id"] == second["id"] and second["status"] == "shipped"
    assert await ctx.repo.count("status_records", [("owner_id", "eq", ctx.a)]) == 1


async def test_insert_duplicate_status_record_conflict(ctx):
    row = {"owner_id": ctx.a, "agent_id": ctx.agent_a["id"], "reference": "X", "status": "s"}
    await ctx.repo.insert("status_records", row)
    with pytest.raises(ConflictError):
        await ctx.repo.insert("status_records", row)


# --- booking ---------------------------------------------------------------
async def test_book_takes_owner_from_agent(ctx):
    appt = await ctx.repo.book_appointment(booking(ctx.agent_a["id"]) | {"owner_id": ctx.b})
    assert appt["owner_id"] == ctx.a and appt["status"] == "booked"


@pytest.mark.parametrize("capacity", [1, 2])
async def test_concurrent_bookings_respect_capacity(ctx, capacity):
    await ctx.repo.update("agents", ctx.agent_a["id"], ctx.a, {"capacity": capacity})
    results = await asyncio.gather(
        *[ctx.repo.book_appointment(booking(ctx.agent_a["id"])) for _ in range(20)]
    )
    assert sum(r is not None for r in results) == capacity
    filters = [("agent_id", "eq", ctx.agent_a["id"]), ("status", "eq", "booked")]
    assert await ctx.repo.count("appointments", filters) == capacity


async def test_adjacent_slot_and_cancelled_do_not_block(ctx):
    first = await ctx.repo.book_appointment(booking(ctx.agent_a["id"]))
    assert await ctx.repo.book_appointment(booking(ctx.agent_a["id"])) is None
    nxt = await ctx.repo.book_appointment(
        booking(ctx.agent_a["id"], SLOT + timedelta(minutes=30))
    )
    assert nxt is not None
    await ctx.repo.update("appointments", first["id"], ctx.a, {"status": "cancelled"})
    assert await ctx.repo.book_appointment(booking(ctx.agent_a["id"])) is not None
