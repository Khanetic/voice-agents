from pathlib import Path

import pytest
import yaml

from app.industries.model import AI_DISCLOSURE, KNOWN_TOOLS
from app.industries.registry import REGISTRY, TEMPLATE_DIR, load_templates


def test_five_templates_loaded():
    assert set(REGISTRY) == {"general", "salon", "home_services", "ecommerce", "restaurant"}


def test_every_default_greeting_discloses_ai():
    for t in REGISTRY.values():
        assert any(p.lower() in t.defaults["greeting"].lower() for p in AI_DISCLOSURE), t.key


def test_tool_table_matches_spec():
    assert "book_appointment" not in REGISTRY["ecommerce"].tools
    assert REGISTRY["ecommerce"].booking_label is None
    assert {"create_ticket", "flag_emergency", "lookup_status"} <= set(
        REGISTRY["home_services"].tools
    )
    assert REGISTRY["home_services"].booking_required == ("address", "problem")
    assert REGISTRY["restaurant"].booking_required == ("party_size",)
    assert REGISTRY["restaurant"].defaults["max_party_size"] == 8
    for t in REGISTRY.values():
        assert set(t.tools) <= KNOWN_TOOLS


def _write(tmp_path: Path, key: str, **changes) -> Path:
    data = yaml.safe_load((TEMPLATE_DIR / "salon.yaml").read_text()) | {"key": key} | changes
    (tmp_path / f"{key}.yaml").write_text(yaml.safe_dump(data))
    return tmp_path


@pytest.mark.parametrize(
    "changes,needle",
    [
        ({"tools": ["get_business_info", "teleport"]}, "unknown tool"),
        ({"defaults": {"greeting": "Hello, how can I help?"}}, "disclose"),
        ({"booking_label": None}, "booking_label"),
        ({"booking_required": ["colour"]}, "not a booking field"),
        ({"role_prompt": "You are a receptionist at a salon."}, "business_name"),
        ({"defaults": {"greeting": "AI assistant here", "price_list": 1}}, "unknown default"),
    ],
)
def test_bad_template_fails_fast(tmp_path, changes, needle):
    with pytest.raises(RuntimeError) as e:
        load_templates(_write(tmp_path, "salon", **changes))
    assert needle in str(e.value) and "salon.yaml" in str(e.value)


def test_key_must_match_file_name(tmp_path):
    _write(tmp_path, "salon")
    (tmp_path / "salon.yaml").rename(tmp_path / "spa.yaml")
    with pytest.raises(RuntimeError, match="must match"):
        load_templates(tmp_path)


def test_empty_directory_fails(tmp_path):
    with pytest.raises(RuntimeError):
        load_templates(tmp_path)


def test_good_copy_loads(tmp_path):
    assert list(load_templates(_write(tmp_path, "barber"))) == ["barber"]
