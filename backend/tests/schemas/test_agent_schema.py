import pytest
from pydantic import ValidationError

from app.industries.registry import REGISTRY, effective_tools
from app.schemas.agent import AgentCreate
from app.schemas.status_record import StatusRecordIn
from app.services.phone import normalize_email, normalize_phone

BASE = {"name": "Front desk", "industry": "salon", "business_name": "Cut & Co"}


def make(**kw) -> AgentCreate:
    return AgentCreate.model_validate(BASE | kw)


def test_minimal_agent_gets_template_defaults():
    a = make()
    assert a.capacity == REGISTRY["salon"].defaults["capacity"]
    assert [s.name for s in a.services] == ["Haircut", "Colour", "Beard trim"]
    assert "Cut & Co" in a.greeting and "AI" in a.greeting
    assert set(a.business_hours) == {
        "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"
    }


def test_given_fields_win_over_defaults():
    a = make(capacity=7, services=[], greeting="Hi, AI here")
    assert (a.capacity, a.services, a.greeting) == (7, [], "Hi, AI here")


def test_missing_day_is_closed_and_ranges_sorted():
    a = make(business_hours={"monday": [["14:00", "18:00"], ["09:00", "13:00"]]})
    assert a.business_hours["monday"] == [["09:00", "13:00"], ["14:00", "18:00"]]
    assert a.business_hours["sunday"] == []


def test_phone_and_email_normalised():
    a = make(business_phone="030 1234567", business_email="  Info@Cut.DE ")
    assert a.business_phone == "+49301234567"
    assert a.business_email == "info@cut.de"


@pytest.mark.parametrize(
    "fields",
    [
        {"timezone": "Mars/Base"},
        {"business_hours": {"monday": [["10:00", "09:00"]]}},  # start >= end
        {"business_hours": {"monday": [["09:00", "09:00"]]}},
        {"business_hours": {"monday": [["9:00", "17:00"]]}},  # bad HH:MM
        {"business_hours": {"monday": [["09:00", "25:00"]]}},
        {"business_hours": {"monday": [["09:00", "13:00"], ["12:00", "18:00"]]}},  # overlap
        {"business_hours": {"funday": []}},
        {"industry": "spaceport"},
        {"enabled_tools": ["create_ticket"]},  # not a salon tool
        {"capacity": 0},
        {"capacity": 501},
        {"knowledge": "x" * 20_001},
        {"services": [{"name": "Cut", "duration_min": 30}, {"name": "cut", "duration_min": 20}]},
        {"services": [{"name": "Cut", "duration_min": 4}]},
        {"slot_interval_min": 241},
        {"language": "english"},
        {"business_phone": "12"},
        {"business_email": "nope"},
        {"name": ""},
        {"unknown_field": 1},
    ],
    ids=lambda f: next(iter(f)),
)
def test_invalid_agents_rejected(fields):
    with pytest.raises(ValidationError):
        make(**fields)


def test_unknown_industry_lists_valid_keys():
    with pytest.raises(ValidationError) as e:
        make(industry="spaceport")
    assert "general" in str(e.value) and "restaurant" in str(e.value)


def test_enabled_tools_subset_and_effective_tools():
    a = make(enabled_tools=["end_call", "book_appointment", "end_call"])
    assert a.enabled_tools == ["end_call", "book_appointment"]
    assert effective_tools(a.model_dump()) == ["book_appointment", "end_call"]
    assert effective_tools({"industry": "salon", "enabled_tools": None}) == list(
        REGISTRY["salon"].tools
    )
    assert effective_tools({"industry": "gone"}) == []


def test_every_default_greeting_discloses_ai():
    for t in REGISTRY.values():
        assert "AI" in t.defaults["greeting"]


def test_registry_has_five_keys():
    assert set(REGISTRY) == {"general", "salon", "home_services", "ecommerce", "restaurant"}
    assert REGISTRY["ecommerce"].booking_label is None


def test_status_record_needs_contact():
    with pytest.raises(ValidationError):
        StatusRecordIn(agent_id="00000000-0000-0000-0000-000000000001", reference="A",
                       status="x")


@pytest.mark.parametrize("raw", ["", "abc", "+1", "0"])
def test_bad_phones(raw):
    with pytest.raises(ValueError):
        normalize_phone(raw)


def test_phone_with_region_and_email():
    assert normalize_phone("+44 20 7946 0958") == "+442079460958"
    assert normalize_email(" A@B.com ") == "a@b.com"
