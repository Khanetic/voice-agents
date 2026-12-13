"""Phone / email normalisation (constitution: E.164 before store or compare)."""

import phonenumbers

DEFAULT_REGION = "DE"


def normalize_phone(raw: str, region: str = DEFAULT_REGION) -> str:
    """Return E.164 or raise ValueError."""
    if not raw or len(raw) > 40:
        raise ValueError("invalid phone number")
    try:
        num = phonenumbers.parse(raw.strip(), region)
    except phonenumbers.NumberParseException as e:
        raise ValueError("invalid phone number") from e
    if not phonenumbers.is_valid_number(num):
        raise ValueError("invalid phone number")
    return phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)


def normalize_email(raw: str) -> str:
    """Strip + lowercase; light shape check (full check = send a mail, not our job)."""
    email = (raw or "").strip().lower()
    local, _, domain = email.partition("@")
    if not local or "." not in domain or " " in email or len(email) > 254:
        raise ValueError("invalid email")
    return email
