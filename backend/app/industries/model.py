"""Industry template: everything industry-specific is data (constitution §4)."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# Every tool an agent can be given. T2.5 checks this equals the tool registry.
KNOWN_TOOLS = frozenset({
    "get_business_info", "check_availability", "book_appointment", "find_appointments",
    "cancel_appointment", "take_message", "create_ticket", "lookup_status", "flag_emergency",
    "transfer_to_human", "end_call",
})
BOOKING_TOOLS = frozenset({"check_availability", "book_appointment", "find_appointments",
                           "cancel_appointment"})
DEFAULT_KEYS = frozenset({"greeting", "business_hours", "services", "capacity",
                          "slot_interval_min", "max_party_size", "custom_instructions"})
FIELD_TYPES = frozenset({"string", "boolean", "integer", "number"})
AI_DISCLOSURE = ("AI assistant", "virtual assistant", "AI receptionist")


class IndustryTemplate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    key: str = Field(pattern=r"^[a-z][a-z0-9_]{1,39}$")
    label: str = Field(min_length=1, max_length=60)
    role_prompt: str = Field(min_length=20)
    policies: tuple[str, ...] = Field(min_length=1)
    tools: tuple[str, ...] = Field(min_length=1)
    booking_label: str | None = None
    booking_fields: dict[str, dict[str, Any]] = Field(default_factory=dict)
    booking_required: tuple[str, ...] = ()  # "party_size" means the top-level field
    defaults: dict[str, Any] = Field(default_factory=dict)

    @field_validator("tools")
    @classmethod
    def _known_tools(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        unknown = sorted(set(v) - KNOWN_TOOLS)
        if unknown:
            raise ValueError(f"unknown tool(s): {', '.join(unknown)}")
        if len(set(v)) != len(v):
            raise ValueError("duplicate tools")
        return v

    @model_validator(mode="after")
    def _consistent(self):
        books = bool(set(self.tools) & BOOKING_TOOLS)
        if books != (self.booking_label is not None):
            raise ValueError("booking_label must be set exactly when booking tools are listed")
        for name, spec in self.booking_fields.items():
            if spec.get("type", "string") not in FIELD_TYPES:
                raise ValueError(f"booking field {name}: unsupported type")
        for name in self.booking_required:
            if name != "party_size" and name not in self.booking_fields:
                raise ValueError(f"required field {name} is not a booking field")
        bad = sorted(set(self.defaults) - DEFAULT_KEYS)
        if bad:
            raise ValueError(f"unknown default(s): {', '.join(bad)}")
        greeting = self.defaults.get("greeting", "")
        if not any(p.lower() in greeting.lower() for p in AI_DISCLOSURE):
            raise ValueError("default greeting must disclose the AI (EU AI Act)")
        if "{business_name}" not in self.role_prompt:
            raise ValueError("role_prompt must contain {business_name}")
        return self

    def public(self) -> dict[str, Any]:
        """What GET /industries shows: no prompts, no policies."""
        return self.model_dump(exclude={"role_prompt", "policies"})
