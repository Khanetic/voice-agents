from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import Email, Phone


class CustomerIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, max_length=120)
    phone: Phone | None = None
    email: Email | None = None


class CustomerOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    name: str | None = None
    phone: str | None = None
    email: str | None = None
    created_at: datetime
