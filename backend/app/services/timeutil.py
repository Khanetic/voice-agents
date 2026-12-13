"""Local date/time helpers. Pure: callers pass `now` and the agent's timezone."""

import re
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

_RELATIVE = {"today": 0, "tomorrow": 1, "day after tomorrow": 2}
_TIME_RE = re.compile(
    r"^\s*(?P<h>\d{1,2})(?:[:.h](?P<m>\d{2}))?\s*(?P<ampm>a\.?m\.?|p\.?m\.?)?\s*$", re.IGNORECASE
)


def to_local(dt: datetime, tz: str | ZoneInfo) -> datetime:
    """Aware datetime in the agent's timezone. Naive input is a bug, not a guess."""
    if dt.tzinfo is None:
        raise ValueError("naive datetime")
    return dt.astimezone(tz if isinstance(tz, ZoneInfo) else ZoneInfo(tz))


def parse_local_date(s: str | None, tz: str | ZoneInfo, now: datetime | None = None) -> date | None:
    """`YYYY-MM-DD`, or `today` / `tomorrow` / `day after tomorrow` relative to `now` in `tz`.

    Relative words use the *agent's* local date: 23:50 in Berlin + "tomorrow" is the next
    Berlin day even when the server clock (UTC) is still on the previous day.
    """
    if not s:
        return None
    key = s.strip().lower()
    if key in _RELATIVE:
        if now is None:
            raise ValueError("now is required for relative dates")
        return to_local(now, tz).date() + timedelta(days=_RELATIVE[key])
    try:
        return date.fromisoformat(key)
    except ValueError:
        return None


def parse_local_time(s: str | None) -> time | None:
    """`10:30`, `9.15`, `14h00`, `10am`, `3:15 pm` -> time; anything else None."""
    m = _TIME_RE.match(s or "")
    if not m:
        return None
    h, minute = int(m["h"]), int(m["m"] or 0)
    if ampm := m["ampm"]:
        if not 1 <= h <= 12:
            return None
        h = h % 12 + (12 if ampm.lower().startswith("p") else 0)
    if h > 23 or minute > 59:
        return None
    return time(h, minute)


def fmt_spoken(dt: datetime) -> str:
    """`Tuesday 3 December at 10:30` (in dt's own timezone)."""
    return f"{dt:%A} {dt.day} {dt:%B} at {dt:%H:%M}"
