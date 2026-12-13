"""Tools on the real PostgREST backend: timestamp equality, `in` filters, upserts."""

import httpx
import pytest

from app.db.repository import SupabaseRepository
from app.schemas.agent import AgentCreate
from app.tools.registry import ToolContext, run_tool
from tests.db.test_repository_contract import _admin_users, _delete_users, _supabase_settings
from tests.tools.conftest import NOW

pytestmark = pytest.mark.integration


@pytest.fixture
async def sb():
    s = _supabase_settings()
    if s is None:
        pytest.skip("local Supabase not reachable")
    client = httpx.AsyncClient()
    (owner,) = await _admin_users(s, client, 1)
    repo = SupabaseRepository(s.supabase_url, s.supabase_service_role_key, client)
    yield repo, owner
    await _delete_users(s, client, [owner])
    await client.aclose()


async def make_agent(repo, owner, **fields):
    body = {"name": "Desk", "industry": "salon", "business_name": "Cut & Co"} | fields
    return await repo.insert("agents", AgentCreate.model_validate(body).model_dump(mode="json")
                             | {"owner_id": owner})


async def test_book_retry_find_cancel_on_supabase(sb):
    repo, owner = sb
    agent = await make_agent(repo, owner, capacity=1)
    ctx = ToolContext(agent=agent, owner_id=owner, call_id=None, repo=repo, now=NOW)
    args = {"date": "2030-01-08", "time": "10:00", "service": "Haircut", "name": "Ana",
            "phone": "0151 23456789"}
    first = await run_tool("book_appointment", ctx, args)
    assert first["ok"], first
    again = await run_tool("book_appointment", ctx, args)
    assert again.get("already_booked") and again["ref"] == first["ref"]
    other = await run_tool("book_appointment", ctx, args | {"phone": "+4930123456"})
    assert not other["ok"] and other["alternatives"]
    found = await run_tool("find_appointments", ctx, {"phone": "+4915123456789"})
    assert len(found["appointments"]) == 1
    avail = await run_tool("check_availability", ctx, {"date": "2030-01-08",
                                                       "service": "Haircut"})
    assert "10:00" not in avail["slots"]
    cancel = await run_tool("cancel_appointment", ctx, {"phone": "0151 23456789",
                                                        "date": "2030-01-08", "time": "10:00"})
    assert cancel["ok"] and cancel["ref"] == first["ref"]


async def test_lookup_status_on_supabase(sb):
    repo, owner = sb
    agent = await make_agent(repo, owner, industry="ecommerce")
    await repo.insert("status_records", {"owner_id": owner, "agent_id": agent["id"],
                                         "reference": "A-100", "status": "shipped",
                                         "customer_email": "ana@example.com"})
    ctx = ToolContext(agent=agent, owner_id=owner, call_id=None, repo=repo, now=NOW)
    ok = await run_tool("lookup_status", ctx, {"reference": "a-100", "email": "ANA@example.com"})
    assert ok["ok"] and ok["status"] == "shipped"
    bad = await run_tool("lookup_status", ctx, {"reference": "A-100", "email": "x@example.com"})
    assert not bad["ok"]
