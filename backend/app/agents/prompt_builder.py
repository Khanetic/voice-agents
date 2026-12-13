"""System prompt for an agent: template role + live business data + rules.

Order is fixed (spec T2.3). The business's own instructions come last, after our rules,
so they can add detail but are read in the context of the policies above them.
"""

from datetime import datetime
from typing import Any

from app.industries.model import IndustryTemplate
from app.schemas.common import DAYS
from app.services.timeutil import to_local

NOW_PLACEHOLDER = "{{now_local}}"

VOICE_STYLE = """How to speak:
- Use short, natural sentences. Ask one question at a time.
- Read phone numbers, order numbers and codes digit by digit.
- Before booking or cancelling, repeat the details and wait for a clear yes.
- Never invent facts, prices, availability or policies. Use your tools or say you don't know.
- You are an AI assistant. Say so at the start and whenever someone asks.
- When you are unsure or cannot help, offer to take a message."""


def _get(agent: Any, key: str) -> Any:
    return agent.get(key) if isinstance(agent, dict) else getattr(agent, key, None)


def _fmt_now(now: datetime, tz: str) -> str:
    local = to_local(now, tz)
    return f"{local:%A} {local.day} {local:%B %Y, %H:%M}"


def _hours(hours: dict[str, list[list[str]]] | None) -> str:
    hours = hours or {}
    lines = []
    for day in DAYS:
        ranges = hours.get(day) or []
        text = ", ".join(f"{start}-{end}" for start, end in ranges) or "closed"
        lines.append(f"- {day.capitalize()}: {text}")
    return "\n".join(lines)


def _services(services: list[Any] | None) -> str:
    lines = []
    for s in services or []:
        s = s if isinstance(s, dict) else s.model_dump()
        parts = [f"{s['duration_min']} min"]
        if s.get("price"):
            parts.append(s["price"])
        line = f"- {s['name']}: {', '.join(parts)}"
        if s.get("description"):
            line += f". {s['description']}"
        lines.append(line)
    return "\n".join(lines) or "(none listed)"


def _build(agent: Any, template: IndustryTemplate, time_line: str) -> str:
    business = _get(agent, "business_name") or "the business"
    tz = _get(agent, "timezone") or "UTC"
    sections = [
        template.role_prompt.replace("{business_name}", business),
        f"Now it is {time_line} ({tz}).",
        "\n".join(
            [
                f"Opening hours ({tz}):",
                _hours(_get(agent, "business_hours")),
                "Services:",
                _services(_get(agent, "services")),
                f"Address: {_get(agent, 'business_address') or '(not given)'}",
                f"Phone: {_get(agent, 'business_phone') or '(not given)'}",
            ]
        ),
        "Knowledge:\n" + ((_get(agent, "knowledge") or "").strip() or "(none)"),
        "Rules you must always follow:\n" + "\n".join(f"- {p}" for p in template.policies),
        VOICE_STYLE,
    ]
    custom = (_get(agent, "custom_instructions") or "").strip()
    if custom:
        sections.append("Additional instructions from the business:\n" + custom)
    return "\n\n".join(sections)


def build_prompt(agent: Any, template: IndustryTemplate, now: datetime) -> str:
    """Prompt with the current local time filled in (text chat)."""
    return _build(agent, template, _fmt_now(now, _get(agent, "timezone") or "UTC"))


def build_prompt_template(agent: Any, template: IndustryTemplate) -> str:
    """Prompt with `{{now_local}}` for the voice provider to fill per call."""
    return _build(agent, template, NOW_PLACEHOLDER)
