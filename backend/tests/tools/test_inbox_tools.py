import pytest

from app.industries.model import KNOWN_TOOLS
from app.tools.registry import TOOLS


def items(env):
    return list(env.repo.tables["inbox_items"].values())


def test_every_known_tool_registered():
    assert set(TOOLS) == KNOWN_TOOLS


async def test_take_message(env):
    agent = await env.agent()
    r = await env.run(agent, "take_message", name="Ana", phone="0151 23456789",
                      recipient="Mia", reason="Call back about colour")
    assert r["ok"] and "Mia" in r["say"]
    (item,) = items(env)
    assert (item["kind"], item["caller_phone"]) == ("message", "+4915123456789")
    assert item["body"] == "For: Mia\nCall back about colour"


async def test_take_message_bad_phone(env):
    r = await env.run(await env.agent(), "take_message", name="A", phone="1", reason="x")
    assert not r["ok"] and items(env) == []


async def test_create_ticket(env):
    agent = await env.agent(industry="ecommerce")
    r = await env.run(agent, "create_ticket", reason="Broken lid", reference="A-1",
                      name="Ana", email=" Ana@Example.com ", category="return")
    assert r["ok"]
    (item,) = items(env)
    assert item["kind"] == "ticket" and "Email: ana@example.com" in item["body"]
    assert "Reference: A-1" in item["body"]


@pytest.mark.parametrize("contact", [{}, {"phone": "1"}, {"email": "nope"}])
async def test_ticket_needs_valid_contact(env, contact):
    agent = await env.agent(industry="ecommerce")
    r = await env.run(agent, "create_ticket", reason="x", name="Ana", **contact)
    assert not r["ok"] and items(env) == []


async def test_ticket_category_validated(env):
    agent = await env.agent(industry="ecommerce")
    r = await env.run(agent, "create_ticket", reason="x", name="A", phone="+4930123456",
                      category="refund-now")
    assert not r["ok"]


async def test_transfer_is_high_urgency(env):
    r = await env.run(await env.agent(), "transfer_to_human", reason="Angry customer")
    assert r["ok"] and "number" in r["say"]  # asks for a number when none given
    (item,) = items(env)
    assert (item["kind"], item["urgency"]) == ("escalation", "high")


async def test_flag_emergency_links_call_and_safety(env):
    agent = await env.agent(industry="home_services")
    from app.tools.registry import run_tool

    r = await run_tool("flag_emergency", env.ctx(agent, call_id="call-9"),
                       {"kind": "gas", "address": "Main St 1"})
    assert r["ok"] and "leave the building" in r["say"] and "112" in r["say"]
    (item,) = items(env)
    assert (item["kind"], item["urgency"], item["call_id"]) == ("emergency", "high", "call-9")


async def test_flag_emergency_not_for_salon(env):
    r = await env.run(await env.agent(), "flag_emergency", kind="gas")
    assert r["say"] == "That isn't something I can help with."


async def test_end_call(env):
    r = await env.run(await env.agent(), "end_call")
    assert r == {"ok": True, "end": True, "say": "Thanks for calling. Goodbye!"}
