import asyncio


def insert(api, table, row):
    return asyncio.run(api.repo.insert(table, row))


def test_calls_list_and_detail(api):
    agent = api.agent()
    for t in ["2030-01-01T10:00:00Z", "2030-01-02T10:00:00Z"]:
        insert(api, "calls", {"owner_id": api.a_id, "agent_id": agent["id"], "started_at": t,
                              "transcript": [{"role": "user", "text": "hi", "t": 0.5}]})
    listed = api.client.get("/calls", headers=api.a).json()
    assert [c["started_at"][:10] for c in listed] == ["2030-01-02", "2030-01-01"]
    assert "transcript" not in listed[0]
    one = api.client.get(f"/calls/{listed[0]['id']}", headers=api.a).json()
    assert one["transcript"][0]["text"] == "hi" and one["tool_events"] == []


def test_inbox_high_urgency_first_with_paging(api):
    agent = api.agent()
    for i, urgency in enumerate(["low", "high", "normal", "high", "normal"]):
        row = insert(api, "inbox_items", {"owner_id": api.a_id, "agent_id": agent["id"],
                                          "body": f"m{i}", "urgency": urgency})
        api.repo.tables["inbox_items"][row["id"]]["created_at"] = f"2030-01-0{i + 1}T00:00:00+00:00"
    bodies = [x["body"] for x in api.client.get("/inbox", headers=api.a).json()]
    assert bodies == ["m3", "m1", "m4", "m2", "m0"]
    page = api.client.get("/inbox?limit=2&offset=1", headers=api.a).json()
    assert [x["body"] for x in page] == ["m1", "m4"]


def test_inbox_filter_and_patch(api):
    agent = api.agent()
    item = insert(api, "inbox_items", {"owner_id": api.a_id, "agent_id": agent["id"],
                                       "body": "call me", "kind": "callback"})
    assert len(api.client.get("/inbox?kind=callback", headers=api.a).json()) == 1
    assert api.client.get("/inbox?kind=ticket", headers=api.a).json() == []
    r = api.client.patch(f"/inbox/{item['id']}", json={"status": "done"}, headers=api.a)
    assert r.status_code == 200 and r.json()["status"] == "done"
    assert api.client.get("/inbox", headers=api.a).json() == []
    assert len(api.client.get("/inbox?status=done", headers=api.a).json()) == 1
    bad = api.client.patch(f"/inbox/{item['id']}", json={"status": "gone"}, headers=api.a)
    assert bad.status_code == 422
