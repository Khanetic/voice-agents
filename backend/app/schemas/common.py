"""Shared field types: business hours, services, phone/email, paging."""

import re
from functools import lru_cache
from typing import Annotated, Any
from zoneinfo import available_timezones

from fastapi import Query
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.core.config import get_settings
from app.services.phone import normalize_email, normalize_phone

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _time_range(v: list[str]) -> list[str]:
    if len(v) != 2:
        raise ValueError("a range is [start, end]")
    start, end = v
    if not _HHMM.match(start) or not (_HHMM.match(end) or end == "24:00"):
        raise ValueError("times must be HH:MM")
    if start >= end:
        raise ValueError("range start must be before end")
    return [start, end]


TimeRange = Annotated[list[str], AfterValidator(_time_range)]


def _business_hours(v: dict[str, list[list[str]]]) -> dict[str, list[list[str]]]:
    unknown = set(v) - set(DAYS)
    if unknown:
        raise ValueError(f"unknown day(s): {', '.join(sorted(unknown))}")
    out = {}
    for day in DAYS:  # a missing day = closed
        ranges = sorted(v.get(day, []))
        for prev, cur in zip(ranges, ranges[1:], strict=False):
            if cur[0] < prev[1]:
                raise ValueError(f"{day}: ranges overlap")
        out[day] = ranges
    return out


BusinessHours = Annotated[dict[str, list[TimeRange]], AfterValidator(_business_hours)]


@lru_cache
def _zones() -> frozenset[str]:
    return frozenset(available_timezones())


def _timezone(v: str) -> str:
    if v not in _zones():
        raise ValueError("timezone must be an IANA name, e.g. Europe/Berlin")
    return v


Timezone = Annotated[str, AfterValidator(_timezone)]


def _phone(v: str) -> str:
    phone = normalize_phone(v, get_settings().default_phone_region)
    if phone is None:
        raise ValueError("invalid phone number")
    return phone


def _email(v: str) -> str:
    email = normalize_email(v)
    if email is None:
        raise ValueError("invalid email")
    return email


Phone = Annotated[str, Field(max_length=40), AfterValidator(_phone)]
Email = Annotated[str, Field(max_length=254), AfterValidator(_email)]


def _small_details(v: dict[str, Any]) -> dict[str, Any]:
    if len(v) > 20:
        raise ValueError("too many detail fields (max 20)")
    for key, value in v.items():
        if not key or len(key) > 40:
            raise ValueError("detail keys must be 1-40 characters")
        if not isinstance(value, str | bool | int | float | None):
            raise ValueError("detail values must be plain text, numbers or true/false")
        if isinstance(value, str) and len(value) > 500:
            raise ValueError(f"{key}: too long (max 500)")
    return v


# free-form extra fields stored as jsonb: small, flat, scalar values only
Details = Annotated[dict[str, Any], AfterValidator(_small_details)]


class Service(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=80)
    duration_min: int = Field(ge=5, le=480)
    price: str | None = Field(default=None, max_length=40)
    description: str | None = Field(default=None, max_length=500)


def _unique_services(v: list[Service]) -> list[Service]:
    names = [s.name.casefold() for s in v]
    if len(names) != len(set(names)):
        raise ValueError("service names must be unique")
    return v


Services = Annotated[list[Service], Field(max_length=100), AfterValidator(_unique_services)]


class Page:
    """`?limit=` 1–100 (default 50) and `?offset=`."""

    def __init__(
        self,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
    ):
        self.limit = limit
        self.offset = offset
