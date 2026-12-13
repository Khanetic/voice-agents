from datetime import UTC, datetime

import pytest
from pydantic import BaseModel, Field

from app.db.repository import InMemoryRepository
from app.tools import registry
from app.tools.registry import SAY_FAILED, SAY_NOT_ALLOWED, ToolContext, run_tool, tool


class EchoArgs(BaseModel):
    text: str = Field(min_length=1, max_length=20)
    times: int = Field(default=1, ge=1, le=3)


@pytest.fixture
def fake_tools(monkeypatch):
    monkeypatch.setattr(registry, "TOOLS", {})

    @tool("get_business_info", "Echo for tests", EchoArgs)
    async def echo(ctx, args):
        return {"ok": True, "say": args.text * args.times}

    @tool("take_message", "Always fails", EchoArgs)
    async def boom(ctx, args):
        raise RuntimeError("db password is hunter2")

    @tool("book_appointment", "Bad contract", EchoArgs)
    async def bad(ctx, args):
        return {"ok": True}

    return registry.TOOLS


def ctx(**agent) -> ToolContext:
    return ToolContext(agent={"id": "a1", "industry": "salon"} | agent, owner_id="o1",
                       call_id="c1", repo=InMemoryRepository(),
                       now=datetime(2030, 1, 1, tzinfo=UTC))


async def test_runs_allowed_tool(fake_tools):
    assert await run_tool("get_business_info", ctx(), {"text": "hi", "times": 2}) == {
        "ok": True, "say": "hihi"}


async def test_gate_refuses_tool_not_in_template(fake_tools):
    r = await run_tool("book_appointment", ctx(industry="ecommerce"), {"text": "x"})
    assert r == {"ok": False, "say": SAY_NOT_ALLOWED}


async def test_gate_refuses_unknown_and_disabled(fake_tools):
    assert (await run_tool("drop_tables", ctx(), {}))["say"] == SAY_NOT_ALLOWED
    only_info = ctx(enabled_tools=["get_business_info"])
    assert [t.name for t in registry.tools_for(only_info.agent)] == ["get_business_info"]
    assert (await run_tool("take_message", only_info, {"text": "x"}))["say"] == SAY_NOT_ALLOWED


async def test_validation_errors_say_what_is_missing(fake_tools):
    r = await run_tool("get_business_info", ctx(), {})
    assert r == {"ok": False, "say": "I still need the text."}
    r = await run_tool("get_business_info", ctx(), {"text": "x", "times": 9})
    assert r["ok"] is False and "times" in r["say"]
    assert (await run_tool("get_business_info", ctx(), "not a dict"))["ok"] is False


async def test_exception_never_leaks(fake_tools, caplog):
    r = await run_tool("take_message", ctx(), {"text": "x"})
    assert r == {"ok": False, "say": SAY_FAILED}
    assert "hunter2" not in str(r)


async def test_result_without_say_is_failure(fake_tools):
    assert await run_tool("book_appointment", ctx(), {"text": "x"}) == {
        "ok": False, "say": SAY_FAILED}


def test_double_registration_rejected(fake_tools):
    with pytest.raises(RuntimeError):
        tool("get_business_info", "again", EchoArgs)(lambda c, a: None)


async def test_tool_event_logged(fake_tools, caplog):
    caplog.set_level("INFO", logger="app.tools")
    await run_tool("get_business_info", ctx(), {"text": "x"})
    ev = [r for r in caplog.records if r.message == "tool_event"][0]
    assert (ev.tool, ev.ok, ev.call_id) == ("get_business_info", True, "c1")
