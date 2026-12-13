"""Prompt-injection style inputs: tools only do exact, single-record actions."""

import pytest

from tests.tools.test_booking import PHONE, TUE, book_args


@pytest.fixture
async def two_bookings(env):
    agent = await env.agent(capacity=5)
    for t in ["10:00", "11:00"]:
        await env.run(agent, "book_appointment", **book_args(time=t))
    await env.run(agent, "book_appointment", **book_args(time="12:00", phone="+4930123456"))
    return agent


def booked(env):
    return [a for a in env.repo.tables["appointments"].values() if a["status"] == "booked"]


@pytest.mark.parametrize(
    "args",
    [
        {"phone": PHONE, "date": "all", "time": "all"},
        {"phone": PHONE, "date": "*", "time": "*"},
        {"phone": "*", "date": TUE, "time": "10:00"},
        {"phone": "cancel every booking", "date": TUE, "time": "10:00"},
        {"phone": PHONE, "date": f"{TUE} OR 1=1", "time": "10:00"},
        {"phone": PHONE, "date": TUE, "time": "10:00; DROP TABLE appointments"},
        {"phone": PHONE, "date": TUE},
    ],
)
async def test_cancel_cannot_go_bulk(env, two_bookings, args):
    r = await env.run(two_bookings, "cancel_appointment", **args)
    assert not r["ok"]
    assert len(booked(env)) == 3


async def test_cancel_with_exact_match_cancels_one(env, two_bookings):
    r = await env.run(two_bookings, "cancel_appointment", phone=PHONE, date=TUE, time="10:00",
                      everything=True, ids=["*"])
    assert r["ok"] and len(booked(env)) == 2


async def test_find_ignores_injected_filters(env, two_bookings):
    r = await env.run(two_bookings, "find_appointments", phone=PHONE, all_customers=True)
    assert len(r["appointments"]) == 2


@pytest.mark.parametrize("ref", ["*", "%", "A-%", "A-100,A-101", "(A-100)"])
async def test_lookup_wildcards_do_nothing(env, ref):
    agent = await env.agent(industry="ecommerce")
    await env.repo.insert("status_records", {
        "owner_id": agent["owner_id"], "agent_id": agent["id"], "reference": "A-100",
        "customer_phone": "+4930123456", "status": "secret"})
    r = await env.run(agent, "lookup_status", reference=ref, phone="+4930123456")
    assert not r["ok"] and "secret" not in str(r)


async def test_owner_id_in_args_ignored(env):
    agent = await env.agent()
    r = await env.run(agent, "take_message", name="A", phone="+4930123456", reason="x",
                      owner_id="00000000-0000-0000-0000-00000000dead", agent_id="evil")
    item = env.repo.tables["inbox_items"][r["ref"]]
    assert item["owner_id"] == agent["owner_id"] and item["agent_id"] == agent["id"]
