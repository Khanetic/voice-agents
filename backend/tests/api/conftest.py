import uuid
from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.db.repository import InMemoryRepository, get_repository
from app.main import app
from tests.conftest import fake_settings, make_token


@dataclass
class Api:
    client: TestClient
    repo: InMemoryRepository
    a: dict  # owner A auth headers
    b: dict  # owner B auth headers
    a_id: str
    b_id: str

    def agent(self, headers=None, **fields) -> dict:
        body = {"name": "Desk", "industry": "salon", "business_name": "Cut & Co"} | fields
        r = self.client.post("/agents", json=body, headers=headers or self.a)
        assert r.status_code == 201, r.text
        return r.json()


@pytest.fixture
def api(trust_test_key):
    repo = InMemoryRepository()
    app.dependency_overrides[get_settings] = fake_settings
    app.dependency_overrides[get_repository] = lambda: repo
    a_id, b_id = str(uuid.uuid4()), str(uuid.uuid4())
    yield Api(
        client=TestClient(app),
        repo=repo,
        a={"Authorization": f"Bearer {make_token(sub=a_id)}"},
        b={"Authorization": f"Bearer {make_token(sub=b_id)}"},
        a_id=a_id,
        b_id=b_id,
    )
    app.dependency_overrides.clear()
