"""Call bookkeeping. `tool_events` column arrives in migration 0002 (T3.1): log only until then."""

import logging
from typing import Any

log = logging.getLogger("app.tools")


async def append_tool_event(ctx: Any, tool: str, ok: bool, ms: int, ref: str | None = None) -> None:
    log.info(
        "tool_event",
        extra={
            "tool": tool,
            "ok": ok,
            "ms": ms,
            "ref": ref,
            "agent_id": ctx.agent.get("id"),
            "call_id": ctx.call_id,
        },
    )
