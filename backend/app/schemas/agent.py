"""Agent in/out models. Industry rules come from the registry (constitution §4)."""

from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.industries.registry import REGISTRY, effective_tools, get_template
from app.schemas.common import DAYS, BusinessHours, Email, Phone, Services, Timezone

Name = Annotated[str, Field(min_length=1, max_length=80)]
BusinessName = Annotated[str, Field(min_length=1, max_length=120)]
Language = Annotated[str, Field(pattern=r"^[a-z]{2}$")]
Capacity = Annotated[int, Field(ge=1, le=500)]
SlotInterval = Annotated[int, Field(ge=5, le=240)]
PartySize = Annotated[int, Field(ge=1, le=500)]


class AgentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: Name
    industry: str
    business_name: BusinessName
    business_phone: Phone | None = None
    business_email: Email | None = None
    business_address: str | None = Field(default=None, max_length=300)
    timezone: Timezone = "Europe/Berlin"
    language: Language = "en"
    voice_id: str | None = Field(default=None, max_length=100)
    greeting: str | None = Field(default=None, max_length=500)
    custom_instructions: str | None = Field(default=None, max_length=4000)
    knowledge: str | None = Field(default=None, max_length=20_000)
    business_hours: BusinessHours | None = None
    services: Services | None = None
    capacity: Capacity | None = None
    slot_interval_min: SlotInterval | None = None
    max_party_size: PartySize | None = None
    is_public: bool = False
    enabled_tools: list[str] | None = None

    @model_validator(mode="before")
    @classmethod
    def _fill_defaults(cls, data: Any) -> Any:
        """Missing optional fields come from the template's defaults."""
        if not isinstance(data, dict):
            return data
        template = get_template(data.get("industry"))
        if template is None:
            return data
        out = dict(data)
        for key, value in template.defaults.items():
            if key not in out:
                out[key] = value
        if "greeting" in template.defaults and "greeting" not in data:
            out["greeting"] = template.defaults["greeting"].replace(
                "{business_name}", str(data.get("business_name") or "our business")
            )
        return out

    @model_validator(mode="after")
    def _check_industry_rules(self):
        template = get_template(self.industry)
        if template is None:
            raise ValueError(
                f"unknown industry {self.industry!r}; valid: {', '.join(sorted(REGISTRY))}"
            )
        if self.enabled_tools is not None:
            bad = sorted(set(self.enabled_tools) - set(template.tools))
            if bad:
                raise ValueError(f"tools not available for {self.industry}: {', '.join(bad)}")
            self.enabled_tools = list(dict.fromkeys(self.enabled_tools))
        # NOT NULL columns: an explicit null means "use the default"
        if self.business_hours is None:
            self.business_hours = {d: [] for d in DAYS} | template.defaults.get(
                "business_hours", {}
            )
        if self.services is None:
            self.services = []
        if self.capacity is None:
            self.capacity = template.defaults.get("capacity", 1)
        if self.slot_interval_min is None:
            self.slot_interval_min = template.defaults.get("slot_interval_min", 30)
        return self


class AgentUpdate(BaseModel):
    """Partial update. The route validates the merged object with `AgentCreate`."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: Name | None = None
    industry: str | None = None
    business_name: BusinessName | None = None
    business_phone: Phone | None = None
    business_email: Email | None = None
    business_address: str | None = Field(default=None, max_length=300)
    timezone: Timezone | None = None
    language: Language | None = None
    voice_id: str | None = Field(default=None, max_length=100)
    greeting: str | None = Field(default=None, max_length=500)
    custom_instructions: str | None = Field(default=None, max_length=4000)
    knowledge: str | None = Field(default=None, max_length=20_000)
    business_hours: BusinessHours | None = None
    services: Services | None = None
    capacity: Capacity | None = None
    slot_interval_min: SlotInterval | None = None
    max_party_size: PartySize | None = None
    is_public: bool | None = None
    enabled_tools: list[str] | None = None


EDITABLE_FIELDS = tuple(AgentCreate.model_fields)


class AgentOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    owner_id: str
    name: str
    industry: str
    business_name: str
    business_phone: str | None = None
    business_email: str | None = None
    business_address: str | None = None
    timezone: str
    language: str
    voice_id: str | None = None
    greeting: str | None = None
    custom_instructions: str | None = None
    knowledge: str | None = None
    business_hours: dict[str, list[list[str]]]
    services: list[dict[str, Any]]
    capacity: int
    slot_interval_min: int
    max_party_size: int | None = None
    is_public: bool
    enabled_tools: list[str] | None = None
    elevenlabs_agent_id: str | None = None
    created_at: datetime
    updated_at: datetime
    effective_tools: list[str] = []

    @classmethod
    def from_row(cls, row: dict) -> "AgentOut":
        return cls.model_validate(row | {"effective_tools": effective_tools(row)})
