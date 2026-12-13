"""Phone / email normalisation (constitution: E.164 before store or compare).

Both return `None` for invalid input, so tools can say "please repeat" instead of failing.
Schemas wrap them and raise `ValueError` (see `schemas/common.py`).
"""

import phonenumbers

from app.core.config import get_settings


def normalize_phone(raw: str | None, region: str | None = None) -> str | None:
    """E.164 (`+4915123456789`) or None. Numbers without +country use `region` (default DE)."""
    if not raw or len(raw) > 40:
        return None
    region = region or get_settings().default_phone_region
    try:
        num = phonenumbers.parse(raw.strip(), region)
    except phonenumbers.NumberParseException:
        return None
    if not phonenumbers.is_valid_number(num):
        return None
    return phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)


def normalize_email(raw: str | None) -> str | None:
    """Strip + lowercase; light shape check (full check = send a mail, not our job)."""
    email = (raw or "").strip().lower()
    local, _, domain = email.partition("@")
    if not local or "." not in domain or " " in email or "@" in domain or len(email) > 254:
        return None
    return email
