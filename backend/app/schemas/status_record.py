from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.common import Details, Email, Phone

StatusKind = Literal["order", "job"]


class StatusRecordIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    agent_id: UUID
    kind: StatusKind = "order"
    reference: str = Field(min_length=1, max_length=64)
    customer_phone: Phone | None = None
    customer_email: Email | None = None
    status: str = Field(min_length=1, max_length=120)
    details: Details = Field(default_factory=dict)

    @model_validator(mode="after")
    def _contact_needed(self):
        # lookups need reference + matching phone/email (constitution §3)
        if not self.customer_phone and not self.customer_email:
            raise ValueError("customer_phone or customer_email is required")
        return self


class StatusRecordOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    agent_id: str
    kind: StatusKind
    reference: str
    customer_phone: str | None = None
    customer_email: str | None = None
    status: str
    details: dict[str, Any] = {}
    created_at: datetime
    updated_at: datetime
