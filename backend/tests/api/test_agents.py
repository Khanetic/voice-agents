def test_create_fills_defaults_and_effective_tools(api):
    a = api.agent()
    assert a["owner_id"] == api.a_id
    assert a["capacity"] == 2 and len(a["services"]) == 3
    assert "book_appointment" in a["effective_tools"]
    assert "AI" in a["greeting"]


def test_create_validation_422(api):
    r = api.client.post(
        "/agents", json={"name": "x", "industry": "nope", "business_name": "y"}, headers=api.a
    )
    assert r.status_code == 422


def test_list_get_patch_delete(api):
    first = api.agent(name="One")
    second = api.agent(name="Two")
    listed = api.client.get("/agents", headers=api.a).json()
    assert [x["name"] for x in listed] == ["Two", "One"]  # newest first
    assert api.client.get(f"/agents/{first['id']}", headers=api.a).json()["name"] == "One"

    r = api.client.patch(f"/agents/{first['id']}", json={"capacity": 5}, headers=api.a)
    assert r.status_code == 200 and r.json()["capacity"] == 5

    r = api.client.delete(f"/agents/{second['id']}", headers=api.a)
    assert r.status_code == 204
    assert api.client.get(f"/agents/{second['id']}", headers=api.a).status_code == 404


def test_patch_revalidates_merged_agent(api):
    a = api.agent(enabled_tools=["book_appointment"])
    # ecommerce has no book_appointment, so the existing enabled_tools no longer fit
    r = api.client.patch(f"/agents/{a['id']}", json={"industry": "ecommerce"}, headers=api.a)
    assert r.status_code == 422
    r = api.client.patch(
        f"/agents/{a['id']}",
        json={"industry": "ecommerce", "enabled_tools": ["lookup_status"]},
        headers=api.a,
    )
    assert r.status_code == 200
    assert r.json()["effective_tools"] == ["lookup_status"]


def test_patch_bad_field_422_and_unchanged(api):
    a = api.agent()
    r = api.client.patch(f"/agents/{a['id']}", json={"timezone": "Mars/Base"}, headers=api.a)
    assert r.status_code == 422
    assert api.client.get(f"/agents/{a['id']}", headers=api.a).json()["timezone"] == a["timezone"]


def test_malformed_id_is_404(api):
    assert api.client.get("/agents/not-a-uuid", headers=api.a).status_code == 404


def test_paging_limits(api):
    assert api.client.get("/agents?limit=0", headers=api.a).status_code == 422
    assert api.client.get("/agents?limit=101", headers=api.a).status_code == 422


def test_delete_cascades_children(api):
    a = api.agent()
    api.client.post(
        "/appointments",
        json={"agent_id": a["id"], "service": "Haircut", "starts_at": "2030-01-08T10:00:00Z"},
        headers=api.a,
    )
    api.client.delete(f"/agents/{a['id']}", headers=api.a)
    assert api.repo.tables["appointments"] == {}


def test_docs_list_every_route(api):
    paths = api.client.get("/openapi.json").json()["paths"]
    for p in ["/agents", "/agents/{agent_id}", "/appointments", "/appointments/{appointment_id}",
              "/calls", "/calls/{call_id}", "/inbox", "/inbox/{item_id}", "/status-records",
              "/status-records/import"]:
        assert p in paths
    assert "AgentCreate" in api.client.get("/openapi.json").json()["components"]["schemas"]
