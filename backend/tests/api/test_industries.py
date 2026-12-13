from fastapi.testclient import TestClient

from app.main import app


def test_industries_public_without_prompts():
    r = TestClient(app).get("/industries")
    assert r.status_code == 200
    body = r.json()
    assert {t["key"] for t in body} == {
        "general", "salon", "home_services", "ecommerce", "restaurant"
    }
    for t in body:
        assert "role_prompt" not in t and "policies" not in t
        assert set(t) == {"key", "label", "booking_label", "tools", "booking_fields",
                          "booking_required", "defaults"}
