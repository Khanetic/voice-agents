"""Tool registry: the security boundary (constitution §3).

Every agent action is a tool we run. `run_tool` applies, in order: the gate (template tools ∩
enabled tools), argument validation (tool input is untrusted), the handler, and a catch-all that
never leaks exception text. Results are `{"ok": bool, "say": str, ...data}`.
"""

import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ValidationError

from app.db.repository import Repository
from app.industries.registry import effective_tools, get_template
from app.services.calls import append_tool_event

log = logging.getLogger("app.tools")

SAY_NOT_ALLOWED = "That isn't something I can help with."
SAY_FAILED = "Sorry, something went wrong. I can take a message instead."


@dataclass
class ToolContext:
    agent: dict
    owner_id: str
    call_id: str | None
    repo: Repository
    now: datetime


Handler = Callable[[ToolContext, Any], Awaitable[dict]]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    schema: dict
    handler: Handler
    args_model: type[BaseModel]


TOOLS: dict[str, Tool] = {}


def tool(name: str, description: str, args_model: type[BaseModel]):
    """Register `async def handler(ctx, args: args_model) -> dict`."""

    def register(fn: Handler) -> Handler:
        if name in TOOLS:
            raise RuntimeError(f"tool {name} registered twice")
        schema = args_model.model_json_schema()
        schema.pop("title", None)
        TOOLS[name] = Tool(name, description, schema, fn, args_model)
        return fn

    return register


def tools_for(agent: dict) -> list[Tool]:
    """Tools this agent may use (gate applied), in template order."""
    return [TOOLS[n] for n in effective_tools(agent) if n in TOOLS]


def schema_for(t: Tool, agent: dict) -> dict:
    """Per-agent schema: booking tool gets the template's booking fields and party size."""
    if t.name != "book_appointment":
        return t.schema
    template = get_template(agent.get("industry"))
    schema = {**t.schema, "properties": dict(t.schema.get("properties", {}))}
    required = list(schema.get("required", []))
    if template is not None:
        fields = {k: {kk: vv for kk, vv in v.items() if kk in ("type", "maxLength", "description")}
                  for k, v in template.booking_fields.items()}
        schema["properties"]["details"] = {
            "type": "object",
            "properties": fields,
            "required": [f for f in template.booking_required if f != "party_size"],
            "additionalProperties": False,
        }
        if "party_size" not in template.booking_required and not agent.get("max_party_size"):
            schema["properties"].pop("party_size", None)
        elif "party_size" in template.booking_required:
            required.append("party_size")
        if any(f != "party_size" for f in template.booking_required):
            required.append("details")
    schema["required"] = list(dict.fromkeys(required))
    return schema


def _say_for_errors(e: ValidationError) -> str:
    missing, bad = [], []
    for err in e.errors(include_url=False):
        field = str(err["loc"][0]).replace("_", " ") if err["loc"] else "details"
        (missing if err["type"] == "missing" else bad).append(field)
    if missing:
        return f"I still need the {' and '.join(dict.fromkeys(missing))}."
    return f"The {' and '.join(dict.fromkeys(bad))} doesn't look right. Could you repeat it?"


async def run_tool(name: str, ctx: ToolContext, args: dict | None) -> dict:
    start = time.perf_counter()
    result: dict
    allowed = {t.name for t in tools_for(ctx.agent)}
    if name not in allowed:
        log.warning("tool refused by gate", extra={"tool": name, "agent_id": ctx.agent.get("id")})
        result = {"ok": False, "say": SAY_NOT_ALLOWED}
    else:
        t = TOOLS[name]
        try:
            parsed = t.args_model.model_validate(args if isinstance(args, dict) else {})
        except ValidationError as e:
            result = {"ok": False, "say": _say_for_errors(e)}
        else:
            try:
                result = await t.handler(ctx, parsed)
                if not isinstance(result, dict) or not isinstance(result.get("say"), str):
                    raise TypeError("tool returned no say")
                result.setdefault("ok", True)
            except Exception:
                log.exception("tool failed", extra={"tool": name, "call_id": ctx.call_id})
                result = {"ok": False, "say": SAY_FAILED}
    ms = round((time.perf_counter() - start) * 1000)
    await append_tool_event(ctx, name, bool(result.get("ok")), ms, result.get("ref"))
    return result
