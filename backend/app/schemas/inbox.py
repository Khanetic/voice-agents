from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

InboxKind = Literal["message", "escalation", "emergency", "ticket", "lead", "callback"]
InboxStatus = Literal["open", "done"]


class InboxUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: InboxStatus


class InboxItemOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    agent_id: str
    call_id: str | None = None
    kind: InboxKind
    caller_name: str | None = None
    caller_phone: str | None = None
    body: str
    urgency: Literal["low", "normal", "high"]
    status: InboxStatus
    created_at: datetime
    updated_at: datetime
