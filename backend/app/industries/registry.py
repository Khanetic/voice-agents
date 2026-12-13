"""Industry key registry — stub until T2.2 loads the YAML templates.

Same public API as the final version: `REGISTRY` and `get_template(key)`.
"""

from dataclasses import dataclass, field
from typing import Any

INFO = "get_business_info"
AVAIL = "check_availability"
BOOK = "book_appointment"
FIND = "find_appointments"
CANCEL = "cancel_appointment"
MESSAGE = "take_message"
STATUS = "lookup_status"
TICKET = "create_ticket"
EMERGENCY = "flag_emergency"
TRANSFER = "transfer_to_human"
END = "end_call"

_WEEKDAY_9_17 = {d: [["09:00", "17:00"]] for d in
                 ("monday", "tuesday", "wednesday", "thursday", "friday")}
_CLOSED_WEEKEND = {"saturday": [], "sunday": []}


@dataclass(frozen=True)
class IndustryStub:
    key: str
    label: str
    tools: tuple[str, ...]
    booking_label: str | None
    booking_fields: dict[str, dict] = field(default_factory=dict)  # JSON-schema properties
    booking_required: tuple[str, ...] = ()  # "party_size" means the top-level field
    defaults: dict[str, Any] = field(default_factory=dict)


def _greeting(business: str = "{business_name}") -> str:
    return f"Hello, you're speaking with the AI assistant of {business}. How can I help?"


REGISTRY: dict[str, IndustryStub] = {
    t.key: t
    for t in [
        IndustryStub(
            key="general",
            label="General front desk",
            tools=(INFO, AVAIL, BOOK, FIND, CANCEL, MESSAGE, STATUS, TRANSFER, END),
            booking_label="meeting",
            booking_fields={"reason": {"type": "string", "maxLength": 300}},
            defaults={
                "greeting": _greeting(),
                "business_hours": _WEEKDAY_9_17 | _CLOSED_WEEKEND,
                "services": [{"name": "Meeting", "duration_min": 30}],
                "capacity": 1,
                "slot_interval_min": 30,
            },
        ),
        IndustryStub(
            key="salon",
            label="Salon, spa & barber",
            tools=(INFO, AVAIL, BOOK, FIND, CANCEL, MESSAGE, TRANSFER, END),
            booking_label="appointment",
            booking_fields={
                "stylist": {"type": "string", "maxLength": 80},
                "first_visit": {"type": "boolean"},
            },
            defaults={
                "greeting": _greeting(),
                "business_hours": {d: [["09:00", "18:00"]] for d in
                                   ("tuesday", "wednesday", "thursday", "friday")}
                | {"monday": [], "saturday": [["09:00", "14:00"]], "sunday": []},
                "services": [
                    {"name": "Haircut", "duration_min": 45, "price": "€35"},
                    {"name": "Colour", "duration_min": 90, "price": "€70"},
                    {"name": "Beard trim", "duration_min": 20, "price": "€15"},
                ],
                "capacity": 2,
                "slot_interval_min": 15,
            },
        ),
        IndustryStub(
            key="home_services",
            label="Home services",
            tools=(INFO, AVAIL, BOOK, FIND, CANCEL, MESSAGE, TICKET, STATUS, EMERGENCY,
                   TRANSFER, END),
            booking_label="technician visit",
            booking_fields={
                "address": {"type": "string", "maxLength": 300},
                "problem": {"type": "string", "maxLength": 500},
                "access_notes": {"type": "string", "maxLength": 300},
            },
            booking_required=("address", "problem"),
            defaults={
                "greeting": _greeting(),
                "business_hours": {d: [["08:00", "17:00"]] for d in _WEEKDAY_9_17}
                | _CLOSED_WEEKEND,
                "services": [
                    {"name": "Repair visit", "duration_min": 120, "price": "€89 call-out"},
                    {"name": "Inspection", "duration_min": 60, "price": "€59"},
                ],
                "capacity": 3,
                "slot_interval_min": 60,
            },
        ),
        IndustryStub(
            key="ecommerce",
            label="E-commerce support",
            tools=(INFO, STATUS, TICKET, MESSAGE, TRANSFER, END),
            booking_label=None,
            defaults={
                "greeting": _greeting(),
                "business_hours": _WEEKDAY_9_17 | _CLOSED_WEEKEND,
                "services": [],
                "capacity": 1,
                "slot_interval_min": 30,
            },
        ),
        IndustryStub(
            key="restaurant",
            label="Restaurant",
            tools=(INFO, AVAIL, BOOK, FIND, CANCEL, MESSAGE, TRANSFER, END),
            booking_label="reservation",
            booking_fields={
                "occasion": {"type": "string", "maxLength": 120},
                "dietary_needs": {"type": "string", "maxLength": 300},
            },
            booking_required=("party_size",),
            defaults={
                "greeting": _greeting(),
                "business_hours": {d: [["12:00", "14:30"], ["18:00", "22:00"]] for d in
                                   ("tuesday", "wednesday", "thursday", "friday", "saturday")}
                | {"sunday": [["12:00", "15:00"]], "monday": []},
                "services": [
                    {"name": "Lunch", "duration_min": 90},
                    {"name": "Dinner", "duration_min": 120},
                ],
                "capacity": 10,
                "slot_interval_min": 15,
                "max_party_size": 8,
            },
        ),
    ]
}


def get_template(key: str | None) -> IndustryStub | None:
    return REGISTRY.get(key) if key else None


def effective_tools(agent: Any) -> list[str]:
    """Tool gate: template tools ∩ enabled_tools (or all template tools). Template order kept."""
    get = agent.get if isinstance(agent, dict) else lambda k: getattr(agent, k, None)
    template = get_template(get("industry"))
    if template is None:
        return []
    enabled = get("enabled_tools")
    if enabled is None:
        return list(template.tools)
    return [t for t in template.tools if t in set(enabled)]
