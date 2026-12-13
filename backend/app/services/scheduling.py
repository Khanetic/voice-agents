"""Opening hours and free slots. Pure functions: `now` and bookings are passed in.

Slots step in *local wall time* (09:00, 09:30, ...), so DST days give the times a person
expects: on the spring-forward night 02:30 does not exist and is skipped; on the
fall-back night 02:30 happens twice and is offered once (the first one).
"""

from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.schemas.common import DAYS

Range = tuple[datetime, datetime]


def _zone(tz: str | ZoneInfo) -> ZoneInfo:
    return tz if isinstance(tz, ZoneInfo) else ZoneInfo(tz)


def _wall(day: date, hhmm: str) -> datetime:
    """Naive local wall time; "24:00" = midnight at the end of `day`."""
    if hhmm == "24:00":
        return datetime.combine(day + timedelta(days=1), time(0))
    h, m = map(int, hhmm.split(":"))
    return datetime.combine(day, time(h, m))


def _aware(naive: datetime, tz: ZoneInfo) -> datetime | None:
    """Attach tz; None if the wall time does not exist (DST gap)."""
    dt = naive.replace(tzinfo=tz, fold=0)
    if dt.astimezone(UTC).astimezone(tz).replace(tzinfo=None) != naive:
        return None
    return dt


def _aware_or_shift(naive: datetime, tz: ZoneInfo) -> datetime:
    """Like _aware, but a time in the DST gap moves to the first valid time after it."""
    dt = _aware(naive, tz)
    while dt is None:
        naive += timedelta(minutes=15)
        dt = _aware(naive, tz)
    return dt


def _as_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def opening_ranges(day: date, hours: dict[str, list[list[str]]] | None, tz: str | ZoneInfo
                   ) -> list[Range]:
    """Aware (start, end) ranges the business is open on local date `day`."""
    zone = _zone(tz)
    out = []
    for start, end in (hours or {}).get(DAYS[day.weekday()], []):
        out.append((_aware_or_shift(_wall(day, start), zone),
                    _aware_or_shift(_wall(day, end), zone)))
    return out


def is_within_hours(start: datetime, end: datetime, hours: dict | None, tz: str | ZoneInfo
                    ) -> bool:
    """True when [start, end) lies inside one opening range of start's local day."""
    zone = _zone(tz)
    day = start.astimezone(zone).date()
    return any(r0 <= start and end <= r1 for r0, r1 in opening_ranges(day, hours, zone))


def _overlapping(bookings: list[dict], start: datetime, end: datetime) -> int:
    n = 0
    for b in bookings:
        if b.get("status", "booked") != "booked":
            continue
        if _as_dt(b["starts_at"]) < end and _as_dt(b["ends_at"]) > start:
            n += 1
    return n


def spread(slots: list[datetime], n: int) -> list[datetime]:
    """Up to n evenly spaced picks, keeping the first and last. Sorted and unique."""
    slots = sorted(set(slots))
    if n <= 0:
        return []
    if len(slots) <= n:
        return slots
    if n == 1:
        return slots[:1]
    picks = {round(i * (len(slots) - 1) / (n - 1)) for i in range(n)}
    return [slots[i] for i in sorted(picks)]


def available_slots(
    *,
    day: date,
    duration_min: int,
    hours: dict[str, list[list[str]]] | None,
    tz: str | ZoneInfo,
    interval_min: int,
    capacity: int,
    bookings: list[dict],
    now: datetime,
    lead_min: int = 30,
    limit: int | None = 6,
) -> list[datetime]:
    """Free start times on local `day` (aware, in tz). `limit=None` returns all of them,
    otherwise `spread` picks `limit` across the day."""
    if now.tzinfo is None:
        raise ValueError("naive now")
    zone = _zone(tz)
    earliest = now + timedelta(minutes=lead_min)
    duration = timedelta(minutes=duration_min)
    step = timedelta(minutes=interval_min)
    found: list[datetime] = []
    for start, end in (hours or {}).get(DAYS[day.weekday()], []):
        wall, wall_end = _wall(day, start), _wall(day, end)
        while wall + duration <= wall_end:
            slot = _aware(wall, zone)
            if slot is not None and slot >= earliest:
                slot_end = slot + duration
                if _overlapping(bookings, slot, slot_end) < capacity:
                    found.append(slot)
            wall += step
    return found if limit is None else spread(found, limit)
