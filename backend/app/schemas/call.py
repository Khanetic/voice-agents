from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class CallSummaryOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    agent_id: str
    provider: str
    channel: Literal["web_voice", "web_chat", "phone"]
    status: Literal["active", "completed", "failed"]
    started_at: datetime
    ended_at: datetime | None = None
    duration_sec: int | None = None
    outcome: str | None = None
    cost_usd: Decimal | None = None


class CallOut(CallSummaryOut):
    transcript: list[dict[str, Any]] = []
    summary: str | None = None
    tool_events: list[dict[str, Any]] = []  # column arrives in migration 0002 (T3.1)
