import pytest

from app.services.phone import normalize_email, normalize_phone


@pytest.mark.parametrize("raw", ["0151 2345 6789", "+49 151 23456789", "0049-151-23456789"])
def test_german_mobile_forms_same_e164(raw):
    assert normalize_phone(raw) == "+4915123456789"


@pytest.mark.parametrize("raw", [None, "", "abc", "+1", "0", "12", "1" * 41])
def test_garbage_is_none(raw):
    assert normalize_phone(raw) is None


def test_region_override_and_foreign_number():
    assert normalize_phone("020 7946 0958", region="GB") == "+442079460958"
    assert normalize_phone("+44 20 7946 0958") == "+442079460958"


@pytest.mark.parametrize(
    "raw,out", [(" A@B.com ", "a@b.com"), ("x.y@sub.example.de", "x.y@sub.example.de")]
)
def test_email_ok(raw, out):
    assert normalize_email(raw) == out


@pytest.mark.parametrize("raw", [None, "", "nope", "a@b", "a b@c.de", "@c.de", "a@b@c.de"])
def test_email_bad(raw):
    assert normalize_email(raw) is None
