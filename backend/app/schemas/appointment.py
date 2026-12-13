from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from app.schemas.customer import CustomerIn

AppointmentStatus = Literal["booked", "cancelled", "completed", "no_show"]


class AppointmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    agent_id: UUID
    service: str = Field(min_length=1, max_length=80)
    starts_at: AwareDatetime
    ends_at: AwareDatetime | None = None
    party_size: int | None = Field(default=None, ge=1, le=500)
    customer: CustomerIn | None = None
    notes: str | None = Field(default=None, max_length=1000)
    details: dict[str, Any] = Field(default_factory=dict)

    @field_validator("details")
    @classmethod
    def _small_details(cls, v: dict[str, Any]) -> dict[str, Any]:
        if len(v) > 20:
            raise ValueError("too many detail fields")
        for key, value in v.items():
            if len(key) > 40:
                raise ValueError("detail key too long")
            if not isinstance(value, str | bool | int | float | None):
                raise ValueError("detail values must be plain text, numbers or true/false")
            if isinstance(value, str) and len(value) > 500:
                raise ValueError(f"{key}: too long")
        return v


class AppointmentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    status: Literal["cancelled", "completed", "no_show"] | None = None
    notes: str | None = Field(default=None, max_length=1000)


class AppointmentOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    agent_id: str
    customer_id: str | None = None
    call_id: str | None = None
    service: str
    starts_at: datetime
    ends_at: datetime
    party_size: int | None = None
    status: AppointmentStatus
    notes: str | None = None
    details: dict[str, Any] = {}
    source: str
    created_at: datetime
    updated_at: datetime
