"""Booking rules shared by the owner API and the voice/chat tools."""

from typing import Any

_JSON_TYPES: dict[str, Any] = {"string": str, "boolean": bool, "integer": int,
                               "number": int | float}


def find_service(agent: dict, name: str) -> dict | None:
    wanted = (name or "").strip().casefold()
    return next((s for s in agent.get("services") or [] if s["name"].casefold() == wanted), None)


def validate_details(details: dict[str, Any], fields: dict[str, dict]) -> dict[str, Any]:
    """Only the template's booking fields, with their JSON-schema type and length.

    Raises ValueError(field, message)."""
    out = {}
    for key, value in (details or {}).items():
        spec = fields.get(key)
        if spec is None:
            raise ValueError(key, f"unknown field; allowed: {', '.join(fields) or 'none'}")
        if value is None or value == "":
            continue
        type_name = spec.get("type", "string")
        expected = _JSON_TYPES.get(type_name, str)
        if not isinstance(value, expected) or (type_name != "boolean" and isinstance(value, bool)):
            raise ValueError(key, f"must be {type_name}")
        if isinstance(value, str) and len(value) > spec.get("maxLength", 500):
            raise ValueError(key, "too long")
        out[key] = value
    return out


def missing_required(required: tuple[str, ...], party_size: int | None,
                     details: dict[str, Any]) -> list[str]:
    """Names of required booking fields not given ("party_size" = top-level field)."""
    out = []
    for field in required:
        given = party_size is not None if field == "party_size" else bool(details.get(field))
        if not given:
            out.append(field)
    return out
