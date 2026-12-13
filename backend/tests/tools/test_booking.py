import pytest

from app.tools.registry import TOOLS, schema_for, tools_for
from tests.tools.conftest import OWNER

TUE = "2030-01-08"
PHONE = "0151 23456789"


def book_args(**kw):
    return {"date": TUE, "time": "10:00", "service": "Haircut", "name": "Ana",
            "phone": PHONE} | kw


async def booked_count(env, agent):
    return await env.repo.count("appointments", [("agent_id", "eq", agent["id"]),
                                                 ("status", "eq", "booked")])


# --- get_business_info -------------------------------------------------------
async def test_business_info(env):
    agent = await env.agent(knowledge="Parking is at the back.\nWe accept cards.",
                            business_address="Main St 1")
    r = await env.run(agent, "get_business_info", topic="parking")
    assert r["ok"] and r["address"] == "Main St 1"
    assert r["knowledge"] == "Parking is at the back."
    assert {s["name"] for s in r["services"]} == {"Haircut", "Colour", "Beard trim"}
    assert "Tuesday" in r["say"]


# --- check_availability ----------------------------------------------------
async def test_availability_lists_up_to_6(env):
    r = await env.run(await env.agent(), "check_availability", date=TUE, service="haircut")
    assert r["ok"] and 1 <= len(r["slots"]) <= 6
    assert r["slots"][0] == "09:00" and r["say"].startswith("On Tuesday 8 January I have")


async def test_availability_unknown_service_lists_offered(env):
    r = await env.run(await env.agent(), "check_availability", date=TUE, service="Massage")
    assert not r["ok"] and r["services"] == ["Haircut", "Colour", "Beard trim"]


async def test_availability_closed_day_offers_next_day(env):
    r = await env.run(await env.agent(), "check_availability", date="today", service="Haircut")
    assert r["slots"] == [] and r["next_date"] == TUE and "next free day" in r["say"]


@pytest.mark.parametrize("date", ["2030-01-01", "someday"])
async def test_availability_bad_or_past_date(env, date):
    r = await env.run(await env.agent(), "check_availability", date=date, service="Haircut")
    assert not r["ok"]


# --- book_appointment --------------------------------------------------------
async def test_book_success(env):
    agent = await env.agent()
    r = await env.run(agent, "book_appointment", **book_args())
    assert r["ok"] and r["ref"] and "Tuesday 8 January at 10:00" in r["say"]
    appt = env.repo.tables["appointments"][r["ref"]]
    assert appt["source"] == "voice" and appt["service"] == "Haircut"
    customer = env.repo.tables["customers"][appt["customer_id"]]
    assert customer["phone"] == "+4915123456789" and customer["owner_id"] == OWNER


async def test_book_outside_hours_says_hours(env):
    agent = await env.agent()
    r = await env.run(agent, "book_appointment", **book_args(time="18:30"))
    assert not r["ok"] and "09:00 to 18:00" in r["say"]
    r = await env.run(agent, "book_appointment", **book_args(date="2030-01-14"))  # Monday
    assert not r["ok"] and "closed" in r["say"]


async def test_book_too_soon(env):
    agent = await env.agent(business_hours={"monday": [["07:00", "12:00"]]})
    r = await env.run(agent, "book_appointment", **book_args(date="today", time="08:15"))
    assert not r["ok"] and "too soon" in r["say"]


async def test_party_too_big_suggests_message(env):
    agent = await env.agent(industry="restaurant")
    r = await env.run(agent, "book_appointment",
                      **book_args(service="Dinner", time="19:00", party_size=12))
    assert not r["ok"] and r["suggest"] == "take_message" and "events team" in r["say"]


async def test_restaurant_asks_party_size(env):
    agent = await env.agent(industry="restaurant")
    r = await env.run(agent, "book_appointment", **book_args(service="Dinner", time="19:00"))
    assert r["missing"] == ["party_size"] and "How many" in r["say"]


async def test_home_services_asks_address(env):
    agent = await env.agent(industry="home_services")
    r = await env.run(agent, "book_appointment",
                      **book_args(service="Inspection", details={"problem": "leak"}))
    assert not r["ok"] and r["missing"] == ["address"] and "address" in r["say"]
    r = await env.run(agent, "book_appointment", **book_args(
        service="Inspection", details={"problem": "leak", "address": "Main St 1"}))
    assert r["ok"]


async def test_unknown_detail_field_refused(env):
    r = await env.run(await env.agent(), "book_appointment",
                      **book_args(details={"outside_hours": True}))
    assert not r["ok"]


async def test_retry_is_idempotent(env):
    agent = await env.agent()
    first = await env.run(agent, "book_appointment", **book_args())
    again = await env.run(agent, "book_appointment", **book_args(phone="+4915123456789"))
    assert again["ok"] and again["already_booked"] and again["ref"] == first["ref"]
    assert await booked_count(env, agent) == 1


async def test_full_slot_gives_alternatives(env):
    agent = await env.agent(capacity=1)
    await env.run(agent, "book_appointment", **book_args(phone="+4930123456"))
    r = await env.run(agent, "book_appointment", **book_args())
    assert not r["ok"] and len(r["alternatives"]) == 3
    assert "10:00 is taken" in r["say"]


async def test_full_day_offers_next_day(env):
    agent = await env.agent(capacity=1, business_hours={"tuesday": [["10:00", "10:45"]],
                                                        "wednesday": [["09:00", "12:00"]]})
    await env.run(agent, "book_appointment", **book_args(phone="+4930123456"))
    r = await env.run(agent, "book_appointment", **book_args())
    assert not r["ok"] and "Wednesday 9 January" in r["say"] and r["alternatives"]


async def test_bad_phone_time_date(env):
    agent = await env.agent()
    assert "phone" in (await env.run(agent, "book_appointment", **book_args(phone="12")))["say"]
    assert "time" in (await env.run(agent, "book_appointment", **book_args(time="noon")))["say"]
    assert "date" in (await env.run(agent, "book_appointment", **book_args(date="x")))["say"]


async def test_missing_args_say(env):
    r = await env.run(await env.agent(), "book_appointment", date=TUE, service="Haircut")
    assert not r["ok"] and r["say"].startswith("I still need the")


# --- find / cancel -----------------------------------------------------------
async def test_find_only_own_upcoming_max_3(env):
    agent = await env.agent(capacity=5)
    for t in ["09:00", "10:00", "11:00", "12:00"]:
        await env.run(agent, "book_appointment", **book_args(time=t))
    await env.run(agent, "book_appointment", **book_args(time="13:00", phone="+4930123456"))
    r = await env.run(agent, "find_appointments", phone=PHONE)
    assert len(r["appointments"]) == 3
    assert "13:00" not in str(r)  # another caller's booking never shows
    r = await env.run(agent, "find_appointments", phone="+4930999999")
    assert r["appointments"] == []


async def test_find_scoped_to_agent(env):
    a1, a2 = await env.agent(), await env.agent(name="Other")
    await env.run(a1, "book_appointment", **book_args())
    assert (await env.run(a2, "find_appointments", phone=PHONE))["appointments"] == []


async def test_cancel_only_exact_match(env):
    agent = await env.agent(capacity=5)
    one = await env.run(agent, "book_appointment", **book_args(time="10:00"))
    two = await env.run(agent, "book_appointment", **book_args(time="14:00"))
    r = await env.run(agent, "cancel_appointment", phone=PHONE, date=TUE, time="14:00")
    assert r["ok"] and r["ref"] == two["ref"]
    assert env.repo.tables["appointments"][one["ref"]]["status"] == "booked"
    assert env.repo.tables["appointments"][two["ref"]]["status"] == "cancelled"


async def test_cancel_wrong_phone_or_time(env):
    agent = await env.agent()
    await env.run(agent, "book_appointment", **book_args())
    r = await env.run(agent, "cancel_appointment", phone="+4930123456", date=TUE, time="10:00")
    assert not r["ok"]
    r = await env.run(agent, "cancel_appointment", phone=PHONE, date=TUE, time="10:30")
    assert not r["ok"]
    assert await booked_count(env, agent) == 1


# --- gate + per-agent schema -------------------------------------------------
async def test_ecommerce_cannot_book(env):
    agent = await env.agent(industry="ecommerce")
    r = await env.run(agent, "book_appointment", **book_args())
    assert r == {"ok": False, "say": "That isn't something I can help with."}


async def test_booking_schema_per_agent(env):
    home = schema_for(TOOLS["book_appointment"], await env.agent(industry="home_services"))
    assert set(home["properties"]["details"]["properties"]) == {"address", "problem",
                                                                "access_notes"}
    assert home["properties"]["details"]["required"] == ["address", "problem"]
    assert "details" in home["required"] and "party_size" not in home["properties"]
    rest = schema_for(TOOLS["book_appointment"], await env.agent(industry="restaurant"))
    assert "party_size" in rest["required"]
    assert TOOLS["book_appointment"].schema["properties"].get("party_size")  # base untouched


async def test_tools_for_salon(env):
    names = [t.name for t in tools_for(await env.agent())]
    assert names[:5] == ["get_business_info", "check_availability", "book_appointment",
                         "find_appointments", "cancel_appointment"]


async def test_dst_gap_time_refused(env):
    agent = await env.agent(business_hours={"sunday": [["00:00", "06:00"]]})
    env.now = env.now.replace(month=3, day=20)
    r = await env.run(agent, "book_appointment", **book_args(date="2030-03-31", time="02:30",
                                                             service="Beard trim"))
    assert not r["ok"] and "clock change" in r["say"]
