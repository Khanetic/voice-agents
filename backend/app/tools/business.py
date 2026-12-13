from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import DAYS
from app.tools.common import join_words
from app.tools.registry import ToolContext, tool

KNOWLEDGE_SNIPPET = 600


class BusinessInfoArgs(BaseModel):
    model_config = ConfigDict(extra="ignore")
    topic: str | None = Field(default=None, max_length=80,
                              description="What the caller asks about, e.g. parking, prices")


def _knowledge_snippet(knowledge: str, topic: str | None) -> str:
    """Paragraphs that mention a topic word, else the start of the knowledge text."""
    knowledge = (knowledge or "").strip()
    if not knowledge:
        return ""
    if topic:
        words = {w for w in topic.lower().split() if len(w) > 2}
        hits = [p.strip() for p in knowledge.split("\n") if p.strip()
                and any(w in p.lower() for w in words)]
        if hits:
            return "\n".join(hits)[:KNOWLEDGE_SNIPPET]
    return knowledge[:KNOWLEDGE_SNIPPET]


@tool("get_business_info", "Opening hours, address, phone, services with prices, and facts "
      "from the business's knowledge base.", BusinessInfoArgs)
async def get_business_info(ctx: ToolContext, args: BusinessInfoArgs) -> dict:
    a = ctx.agent
    hours = a.get("business_hours") or {}
    open_days = [d.capitalize() for d in DAYS if hours.get(d)]
    services = [{k: s.get(k) for k in ("name", "duration_min", "price") if s.get(k) is not None}
                for s in a.get("services") or []]
    say = f"{a.get('business_name')} is open on {join_words(open_days)}." if open_days else (
        f"{a.get('business_name')} has no regular opening hours listed.")
    return {
        "ok": True,
        "say": say,
        "business_name": a.get("business_name"),
        "hours": hours,
        "timezone": a.get("timezone"),
        "address": a.get("business_address"),
        "phone": a.get("business_phone"),
        "services": services,
        "knowledge": _knowledge_snippet(a.get("knowledge") or "", args.topic),
    }
