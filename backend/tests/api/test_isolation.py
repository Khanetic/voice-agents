"""Owner B must not see or change owner A's data: always 404, nothing changed."""

import asyncio
import copy

import pytest

NO_AUTH_ROUTES = [
    ("GET", "/agents"), ("POST", "/agents"), ("GET", "/agents/x"), ("PATCH", "/agents/x"),
    ("DELETE", "/agents/x"), ("GET", "/appointments"), ("POST", "/appointments"),
    ("PATCH", "/appointments/x"), ("GET", "/calls"), ("GET", "/calls/x"), ("GET", "/inbox"),
    ("PATCH", "/inbox/x"), ("GET", "/status-records"), ("POST", "/status-records"),
    ("POST", "/status-records/import"),
]


@pytest.mark.parametrize("method,path", NO_AUTH_ROUTES)
@pytest.mark.parametrize("auth", [None, "Bearer garbage"])
def test_owner_routes_need_jwt(api, method, path, auth):
    headers = {"Authorization": auth} if auth else {}
    assert api.client.request(method, path, headers=headers, json={}).status_code == 401


@pytest.fixture
def seeded(api):
    """Owner A's agent with one row in every table."""
    agent = api.agent()
    run = asyncio.run
    call = run(api.repo.insert("calls", {"owner_id": api.a_id, "agent_id": agent["id"]}))
    appt = api.client.post(
        "/appointments",
        json={"agent_id": agent["id"], "service": "Haircut", "starts_at": "2030-01-08T09:00:00Z"},
        headers=api.a,
    ).json()
    item = run(api.repo.insert("inbox_items",
                               {"owner_id": api.a_id, "agent_id": agent["id"], "body": "hi"}))
    rec = run(api.repo.insert("status_records", {
        "owner_id": api.a_id, "agent_id": agent["id"], "reference": "R1", "status": "s",
        "customer_phone": "+4930123456"}))
    return {"agent": agent["id"], "call": call["id"], "appt": appt["id"],
            "inbox": item["id"], "rec": rec["id"]}


CROSS_OWNER = [
    ("GET", "/agents/{agent}", None),
    ("PATCH", "/agents/{agent}", {"name": "hacked"}),
    ("DELETE", "/agents/{agent}", None),
    ("PATCH", "/appointments/{appt}", {"status": "cancelled"}),
    ("GET", "/calls/{call}", None),
    ("PATCH", "/inbox/{inbox}", {"status": "done"}),
    ("GET", "/appointments?from=2030-01-01T00:00:00Z&to=2030-02-01T00:00:00Z&agent_id={agent}",
     None),
    ("GET", "/calls?agent_id={agent}", None),
    ("GET", "/inbox?agent_id={agent}", None),
    ("GET", "/status-records?agent_id={agent}", None),
    ("POST", "/appointments",
     {"agent_id": "{agent}", "service": "Haircut", "starts_at": "2030-01-08T11:00:00Z"}),
    ("POST", "/status-records",
     {"agent_id": "{agent}", "reference": "R1", "status": "hacked",
      "customer_phone": "+4930123456"}),
]


def _fill(value, ids):
    if isinstance(value, str):
        return value.format(**ids)
    if isinstance(value, dict):
        return {k: _fill(v, ids) for k, v in value.items()}
    return value


@pytest.mark.parametrize("method,path,body", CROSS_OWNER,
                         ids=[f"{m} {p.split('?')[0]}" for m, p, _ in CROSS_OWNER])
def test_other_owner_gets_404_and_nothing_changes(api, seeded, method, path, body):
    before = copy.deepcopy(dict(api.repo.tables))
    r = api.client.request(method, _fill(path, seeded), json=_fill(body, seeded), headers=api.b)
    assert r.status_code == 404, r.text
    assert dict(api.repo.tables) == before


def test_other_owner_csv_import_404(api, seeded):
    r = api.client.post("/status-records/import", data={"agent_id": seeded["agent"]},
                        files={"file": ("a.csv", b"reference,status\nR1,x\n")}, headers=api.b)
    assert r.status_code == 404


def test_other_owner_lists_are_empty(api, seeded):
    for path in ["/agents", "/calls", "/inbox", "/status-records"]:
        assert api.client.get(path, headers=api.b).json() == []
