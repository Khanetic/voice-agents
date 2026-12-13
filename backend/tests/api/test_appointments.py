import pytest

# 2030-01-08 is a Tuesday; salon defaults open Tue 09:00-18:00 (Europe/Berlin)
TUE_10 = "2030-01-08T09:00:00Z"  # 10:00 Berlin


def book(api, agent, headers=None, **kw):
    body = {"agent_id": agent["id"], "service": "Haircut", "starts_at": TUE_10} | kw
    return api.client.post("/appointments", json=body, headers=headers or api.a)


def test_book_sets_end_from_service_and_customer(api):
    agent = api.agent(capacity=1)
    r = book(api, agent, customer={"name": "Ana", "phone": "0151 23456789"})
    assert r.status_code == 201, r.text
    appt = r.json()
    assert appt["ends_at"].startswith("2030-01-08T09:45")  # Haircut = 45 min
    assert appt["source"] == "manual" and appt["status"] == "booked"
    assert "outside_hours" not in appt["details"]
    customer = api.repo.tables["customers"][appt["customer_id"]]
    assert customer["phone"] == "+4915123456789"


def test_same_phone_reuses_customer(api):
    agent = api.agent(capacity=5)
    one = book(api, agent, customer={"phone": "+4915123456789"}).json()
    two = book(api, agent, customer={"phone": "0151 23456789", "name": "Ana"}).json()
    assert one["customer_id"] == two["customer_id"]
    assert len(api.repo.tables["customers"]) == 1


def test_slot_full_409(api):
    agent = api.agent(capacity=1)
    assert book(api, agent).status_code == 201
    r = book(api, agent)
    assert r.status_code == 409 and r.json() == {"detail": "Slot is full"}


def test_outside_hours_flagged(api):
    agent = api.agent()
    r = book(api, agent, starts_at="2030-01-07T09:00:00Z")  # Monday: salon closed
    assert r.status_code == 201 and r.json()["details"]["outside_hours"] is True


@pytest.mark.parametrize(
    "kw",
    [
        {"service": "Massage"},
        {"starts_at": "2030-01-08T10:00:00"},  # naive datetime
        {"ends_at": "2030-01-08T08:00:00Z"},
        {"details": {"x": {"nested": 1}}},
    ],
)
def test_bad_booking_422(api, kw):
    assert book(api, api.agent(), **kw).status_code == 422


def test_restaurant_needs_party_size_and_max(api):
    agent = api.agent(industry="restaurant")
    assert book(api, agent, service="Dinner").status_code == 422
    assert book(api, agent, service="Dinner", party_size=9).status_code == 422
    assert book(api, agent, service="Dinner", party_size=4).status_code == 201


def test_home_services_required_details(api):
    agent = api.agent(industry="home_services")
    r = book(api, agent, service="Inspection", details={"address": "Main St 1"})
    assert r.status_code == 422
    r = book(api, agent, service="Inspection",
             details={"address": "Main St 1", "problem": "leak"})
    assert r.status_code == 201


def test_ecommerce_takes_no_bookings(api):
    agent = api.agent(industry="ecommerce", services=[{"name": "Haircut", "duration_min": 30}])
    assert book(api, agent).status_code == 409


def test_list_range_and_order(api):
    agent = api.agent(capacity=5)
    book(api, agent, starts_at="2030-01-08T12:00:00Z")
    book(api, agent, starts_at="2030-01-08T09:00:00Z")
    r = api.client.get(
        "/appointments", params={"from": "2030-01-08T00:00:00Z", "to": "2030-01-09T00:00:00Z"},
        headers=api.a,
    )
    assert [x["starts_at"][11:16] for x in r.json()] == ["09:00", "12:00"]
    r = api.client.get(
        "/appointments", params={"from": "2030-01-01T00:00:00Z", "to": "2030-03-15T00:00:00Z"},
        headers=api.a,
    )
    assert r.status_code == 422  # > 62 days
    assert api.client.get("/appointments", headers=api.a).status_code == 422


def test_status_transitions(api):
    appt = book(api, api.agent()).json()
    url = f"/appointments/{appt['id']}"
    r = api.client.patch(url, json={"status": "cancelled"}, headers=api.a)
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert api.client.patch(url, json={"status": "completed"}, headers=api.a).status_code == 409
    assert api.client.patch(url, json={"notes": "called back"}, headers=api.a).status_code == 200
    assert api.client.patch(url, json={"status": "booked"}, headers=api.a).status_code == 422


@pytest.mark.parametrize(
    "details",
    [
        {"outside_hours": False},  # not a salon booking field: client cannot spoof the flag
        {"stylist": 5},  # wrong type
        {"first_visit": "yes"},
        {"stylist": "x" * 81},  # maxLength 80
    ],
)
def test_details_must_match_booking_fields(api, details):
    assert book(api, api.agent(), details=details).status_code == 422


def test_known_details_accepted(api):
    r = book(api, api.agent(), details={"stylist": "Mia", "first_visit": True})
    assert r.status_code == 201 and r.json()["details"] == {"stylist": "Mia", "first_visit": True}
