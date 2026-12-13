from datetime import UTC, datetime

from app.agents.prompt_builder import (
    NOW_PLACEHOLDER,
    VOICE_STYLE,
    build_prompt,
    build_prompt_template,
)
from app.industries.registry import REGISTRY

SALON = REGISTRY["salon"]
AGENT = {
    "business_name": "Cut & Co",
    "timezone": "Europe/Berlin",
    "business_hours": {
        "monday": [],
        "tuesday": [["09:00", "13:00"], ["14:00", "18:00"]],
        "saturday": [["10:00", "14:00"]],
    },
    "services": [
        {"name": "Haircut", "duration_min": 45, "price": "€35"},
        {"name": "Wash", "duration_min": 15, "description": "Quick rinse"},
    ],
    "business_address": "Main St 1, Berlin",
    "business_phone": "+49301234567",
    "knowledge": "Parking at the back.",
    "custom_instructions": "Always mention our loyalty card.",
}
NOW = datetime(2026, 3, 29, 1, 30, tzinfo=UTC)  # DST switch night in Berlin

EXPECTED = """You are the AI receptionist of Cut & Co, a salon. You help callers choose a service, find a time, and book, move or cancel appointments.

Now it is Sunday 29 March 2026, 03:30 (Europe/Berlin).

Opening hours (Europe/Berlin):
- Monday: closed
- Tuesday: 09:00-13:00, 14:00-18:00
- Wednesday: closed
- Thursday: closed
- Friday: closed
- Saturday: 10:00-14:00
- Sunday: closed
Services:
- Haircut: 45 min, €35
- Wash: 15 min. Quick rinse
Address: Main St 1, Berlin
Phone: +49301234567

Knowledge:
Parking at the back.

Rules you must always follow:
- Offer only the listed services with their listed durations and prices.
- Ask whether the caller has a preferred stylist.
- Colour treatments may need a patch test; say so only if the knowledge base mentions it.
- Never give skin, hair-loss or medical advice; suggest asking the stylist or a doctor.

""" + VOICE_STYLE + """

Additional instructions from the business:
Always mention our loyalty card."""  # noqa: E501


def test_salon_prompt_snapshot():
    assert build_prompt(AGENT, SALON, NOW) == EXPECTED


def test_section_order():
    p = build_prompt(AGENT, SALON, NOW)
    marks = ["Cut & Co", "Now it is", "Opening hours", "Services:", "Address:", "Phone:",
             "Knowledge:", "Rules you must always follow:", "How to speak:",
             "Additional instructions from the business:"]
    positions = [p.index(m) for m in marks]
    assert positions == sorted(positions)
    assert p.rstrip().endswith("loyalty card.")  # custom instructions last


def test_dst_time_line():
    assert "Now it is Sunday 29 March 2026, 03:30 (Europe/Berlin)." in build_prompt(
        AGENT, SALON, NOW
    )


def test_empty_knowledge_and_no_custom_section():
    agent = AGENT | {"knowledge": "  ", "custom_instructions": None, "services": []}
    p = build_prompt(agent, SALON, NOW)
    assert "Knowledge:\n(none)" in p
    assert "Additional instructions" not in p
    assert "(none listed)" in p


def test_template_version_has_placeholder_no_time():
    p = build_prompt_template(AGENT, SALON)
    assert f"Now it is {NOW_PLACEHOLDER} (Europe/Berlin)." in p
    assert "03:30" not in p and "2026" not in p


def test_business_name_braces_safe():
    p = build_prompt(AGENT | {"business_name": "Hair {by} Ana"}, SALON, NOW)
    assert p.startswith("You are the AI receptionist of Hair {by} Ana")


def test_every_template_builds():
    for t in REGISTRY.values():
        p = build_prompt(AGENT, t, NOW)
        assert "Cut & Co" in p and "AI assistant" in p
