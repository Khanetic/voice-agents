def upload(api, agent_id, csv_text, headers=None):
    return api.client.post(
        "/status-records/import",
        data={"agent_id": agent_id},
        files={"file": ("orders.csv", csv_text.encode(), "text/csv")},
        headers=headers or api.a,
    )


CSV = """kind,reference,customer_phone,customer_email,status,eta,tracking_url,carrier
order,A-1,0151 23456789,,shipped,2030-01-10,https://track/1,DHL
order,A-2,,ann@example.com,packed,,,
job,J-7,+4930123456,,technician on the way,14:00,,
order,,0151 23456789,,lost,,,
"""


def test_upsert_single_and_search(api):
    agent = api.agent(industry="ecommerce")
    body = {"agent_id": agent["id"], "reference": "AB-100", "customer_phone": "030 123456",
            "status": "packed"}
    r = api.client.post("/status-records", json=body, headers=api.a)
    assert r.status_code == 201 and r.json()["customer_phone"] == "+4930123456"
    r = api.client.post("/status-records", json=body | {"status": "shipped"}, headers=api.a)
    assert r.status_code == 201 and r.json()["status"] == "shipped"
    assert len(api.repo.tables["status_records"]) == 1
    assert len(api.client.get("/status-records?q=AB", headers=api.a).json()) == 1
    assert api.client.get("/status-records?q=ZZ", headers=api.a).json() == []
    assert api.client.get("/status-records?q=A*,(", headers=api.a).status_code == 422


def test_needs_contact(api):
    agent = api.agent(industry="ecommerce")
    r = api.client.post("/status-records", json={"agent_id": agent["id"], "reference": "X",
                                                  "status": "s"}, headers=api.a)
    assert r.status_code == 422


def test_csv_import_3_good_1_bad(api):
    agent = api.agent(industry="ecommerce")
    r = upload(api, agent["id"], CSV)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["imported"] == 3
    assert [e["row"] for e in out["errors"]] == [4]
    assert "reference" in out["errors"][0]["detail"]
    rec = next(x for x in api.repo.tables["status_records"].values() if x["reference"] == "A-1")
    assert rec["customer_phone"] == "+4915123456789"
    assert rec["details"] == {"eta": "2030-01-10", "tracking_url": "https://track/1",
                              "carrier": "DHL"}


def test_csv_import_twice_updates(api):
    agent = api.agent(industry="ecommerce")
    upload(api, agent["id"], CSV)
    upload(api, agent["id"], CSV.replace("shipped", "delivered"))
    assert len(api.repo.tables["status_records"]) == 3
    statuses = {x["reference"]: x["status"] for x in api.repo.tables["status_records"].values()}
    assert statuses["A-1"] == "delivered"


def test_csv_too_big_413(api):
    agent = api.agent(industry="ecommerce")
    big = "reference,status,customer_phone\n" + "R,s,+4930123456\n" * 80_000
    assert upload(api, agent["id"], big).status_code == 413
    rows = "reference,status,customer_phone\n" + "".join(
        f"R{i},s,+4930123456\n" for i in range(5001)
    )
    assert upload(api, agent["id"], rows).status_code == 413


def test_csv_needs_header(api):
    agent = api.agent(industry="ecommerce")
    assert upload(api, agent["id"], "").status_code == 422


def test_details_size_capped(api):
    agent = api.agent(industry="ecommerce")
    body = {"agent_id": agent["id"], "reference": "R", "customer_phone": "+4930123456",
            "status": "s"}
    for details in [{f"k{i}": "v" for i in range(21)}, {"k": "x" * 501}, {"k": {"nested": 1}}]:
        r = api.client.post("/status-records", json=body | {"details": details}, headers=api.a)
        assert r.status_code == 422
