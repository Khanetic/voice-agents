"""SupabaseRepository wire format, checked with httpx.MockTransport (no network)."""

import json
from datetime import UTC, datetime

import httpx
import pytest

from app.core.errors import ConflictError, RepositoryError
from app.db.repository import SupabaseRepository, filter_params

OWNER = "11111111-1111-1111-1111-111111111111"
ROW_ID = "22222222-2222-2222-2222-222222222222"


def make_repo(handler) -> tuple[SupabaseRepository, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    client = httpx.AsyncClient(transport=httpx.MockTransport(wrapped))
    return SupabaseRepository("http://sb.test/", "sb_secret_k", client), seen


def ok(body=None, **kw) -> httpx.Response:
    return httpx.Response(200, json=[] if body is None else body, **kw)


def test_filter_params_in_is_and_values():
    when = datetime(2030, 1, 1, 9, tzinfo=UTC)
    params = filter_params(
        [
            ("status", "in", ["booked", "no show", "a,b"]),
            ("call_id", "is", None),
            ("is_public", "is", True),
            ("starts_at", "gte", when),
            ("reference", "ilike", "AB*"),
        ]
    )
    assert params == [
        ("status", 'in.(booked,"no show","a,b")'),
        ("call_id", "is.null"),
        ("is_public", "is.true"),
        ("starts_at", "gte.2030-01-01T09:00:00+00:00"),
        ("reference", "ilike.AB*"),
    ]


@pytest.mark.parametrize("bad", [("x", "like", 1), ("x;drop", "eq", 1), ("x", "is", "null")])
def test_filter_params_rejects_unknown(bad):
    with pytest.raises(ValueError):
        filter_params([bad])


async def test_headers_and_get_with_owner():
    repo, seen = make_repo(lambda r: ok([{"id": ROW_ID}]))
    row = await repo.get("agents", ROW_ID, owner_id=OWNER)
    assert row == {"id": ROW_ID}
    req = seen[0]
    assert req.method == "GET"
    assert req.url.path == "/rest/v1/agents"
    assert req.url.params.get_list("id") == [f"eq.{ROW_ID}"]
    assert req.url.params.get_list("owner_id") == [f"eq.{OWNER}"]
    assert req.headers["apikey"] == "sb_secret_k"
    assert req.headers["authorization"] == "Bearer sb_secret_k"
    assert req.headers["prefer"] == "return=representation"
    assert req.headers["content-type"] == "application/json"


async def test_get_malformed_id_skips_network():
    repo, seen = make_repo(lambda r: ok())
    assert await repo.get("agents", "nope", owner_id=OWNER) is None
    assert seen == []


async def test_list_params_are_url_encoded():
    repo, seen = make_repo(lambda r: ok())
    await repo.list(
        "appointments",
        [("status", "in", ["booked", "no_show"]), ("customer_id", "is", None)],
        order="starts_at",
        desc=True,
        limit=5,
        offset=10,
    )
    q = seen[0].url.params
    assert q["status"] == "in.(booked,no_show)"
    assert q["customer_id"] == "is.null"
    assert q["order"] == "starts_at.desc"
    assert (q["limit"], q["offset"]) == ("5", "10")
    assert "in.%28booked%2Cno_show%29" in str(seen[0].url)


async def test_count_parses_content_range():
    repo, seen = make_repo(lambda r: ok(headers={"content-range": "0-0/42"}))
    assert await repo.count("calls", [("owner_id", "eq", OWNER)]) == 42
    assert seen[0].headers["prefer"] == "count=exact"
    assert seen[0].headers["range"] == "0-0"


async def test_update_and_delete_scope_owner():
    repo, seen = make_repo(lambda r: ok([]))
    assert await repo.update("agents", ROW_ID, OWNER, {"name": "x", "owner_id": "evil"}) is None
    assert await repo.delete("agents", ROW_ID, OWNER) is False
    assert seen[0].method == "PATCH" and json.loads(seen[0].content) == {"name": "x"}
    for req in seen:
        assert req.url.params["owner_id"] == f"eq.{OWNER}"


async def test_upsert_prefer_and_on_conflict():
    repo, seen = make_repo(lambda r: ok([{"id": ROW_ID}]))
    await repo.upsert("status_records", [{"reference": "A"}], "agent_id,kind,reference")
    req = seen[0]
    assert req.url.params["on_conflict"] == "agent_id,kind,reference"
    assert req.headers["prefer"] == "resolution=merge-duplicates,return=representation"
    assert json.loads(req.content) == [{"reference": "A"}]


async def test_book_appointment_rpc_body_and_empty_result():
    repo, seen = make_repo(lambda r: ok([]))
    start = datetime(2030, 1, 1, 9, tzinfo=UTC)
    assert await repo.book_appointment({"agent_id": ROW_ID, "starts_at": start}) is None
    req = seen[0]
    assert req.url.path == "/rest/v1/rpc/book_appointment"
    assert json.loads(req.content) == {
        "p": {"agent_id": ROW_ID, "starts_at": "2030-01-01T09:00:00+00:00"}
    }


async def test_book_appointment_returns_first_row():
    repo, _ = make_repo(lambda r: ok([{"id": ROW_ID}]))
    assert await repo.book_appointment({"agent_id": ROW_ID}) == {"id": ROW_ID}


@pytest.mark.parametrize(
    "status,body",
    [(409, {"code": "23503"}), (400, {"code": "23505"}), (409, None)],
)
async def test_conflicts(status, body):
    repo, _ = make_repo(lambda r: httpx.Response(status, json=body))
    with pytest.raises(ConflictError):
        await repo.insert("customers", {"phone": "+49"})


@pytest.mark.parametrize("status", [400, 401, 404, 500, 503])
async def test_other_errors_are_repository_errors(status):
    repo, _ = make_repo(lambda r: httpx.Response(status, json={"code": "XX000"}))
    with pytest.raises(RepositoryError):
        await repo.list("agents")


async def test_network_error_is_repository_error():
    def boom(r):
        raise httpx.ConnectError("down")

    repo, _ = make_repo(boom)
    with pytest.raises(RepositoryError):
        await repo.list("agents")
