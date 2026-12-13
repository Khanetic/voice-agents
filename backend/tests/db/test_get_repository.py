from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException

from app.core.config import Settings
from app.db.repository import InMemoryRepository, SupabaseRepository, get_repository


def req(http=None):
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(http=http)))


def test_memory_backend_is_singleton():
    s = Settings(_env_file=None, database_backend="memory")
    a, b = get_repository(req(), s), get_repository(req(), s)
    assert isinstance(a, InMemoryRepository) and a is b


async def test_supabase_backend_uses_shared_client():
    client = httpx.AsyncClient()
    s = Settings(_env_file=None, database_backend="supabase",
                 supabase_url="http://sb.test", supabase_service_role_key="k")
    repo = get_repository(req(client), s)
    assert isinstance(repo, SupabaseRepository) and repo.client is client
    await client.aclose()


@pytest.mark.parametrize("url,key", [("", "k"), ("http://sb.test", "")])
def test_supabase_missing_config_fails_closed(url, key):
    s = Settings(_env_file=None, database_backend="supabase",
                 supabase_url=url, supabase_service_role_key=key)
    with pytest.raises(HTTPException) as e:
        get_repository(req(httpx.AsyncClient()), s)
    assert e.value.status_code == 503
