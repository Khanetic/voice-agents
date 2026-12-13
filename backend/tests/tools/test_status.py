import pytest

from app.tools.status import SAY_NO_MATCH


@pytest.fixture
async def shop(env):
    agent = await env.agent(industry="ecommerce")
    await env.repo.insert("status_records", {
        "owner_id": agent["owner_id"], "agent_id": agent["id"], "kind": "order",
        "reference": "A-100", "customer_phone": "+4915123456789",
        "customer_email": "ana@example.com", "status": "shipped",
        "details": {"eta": "Friday", "tracking_url": "https://t/1", "internal": "x"}})
    return agent


async def test_right_reference_wrong_phone_refuses_without_status(env, shop):
    r = await env.run(shop, "lookup_status", reference="A-100", phone="+4930123456")
    assert r == {"ok": False, "say": SAY_NO_MATCH}
    assert "shipped" not in str(r)


async def test_email_case_insensitive_match(env, shop):
    r = await env.run(shop, "lookup_status", reference="a-100", email="ANA@Example.COM")
    assert r["ok"] and r["status"] == "shipped" and "Friday" in r["say"]
    assert r["details"] == {"eta": "Friday", "tracking_url": "https://t/1"}  # no internal


async def test_phone_match(env, shop):
    r = await env.run(shop, "lookup_status", reference="A-100", phone="0151 23456789")
    assert r["ok"]


async def test_needs_contact_and_unknown_reference(env, shop):
    r = await env.run(shop, "lookup_status", reference="A-100")
    assert not r["ok"] and "phone number or email" in r["say"]
    r = await env.run(shop, "lookup_status", reference="Z-9", phone="0151 23456789")
    assert r == {"ok": False, "say": SAY_NO_MATCH}


async def test_other_agents_records_invisible(env, shop):
    other = await env.agent(industry="ecommerce", name="Other shop")
    r = await env.run(other, "lookup_status", reference="A-100", phone="0151 23456789")
    assert not r["ok"]


async def test_lookup_logged_without_pii(env, shop, caplog):
    caplog.set_level("INFO", logger="app.tools")
    await env.run(shop, "lookup_status", reference="A-100", phone="0151 23456789")
    rec = [r for r in caplog.records if r.message == "status_lookup"][0]
    assert rec.ok is True and rec.reference == "A-100"
    assert "151" not in str(rec.__dict__)
