"""Small helpers shared by tool handlers."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.schemas.common import DAYS
from app.services.scheduling import _aware
from app.tools.registry import ToolContext

LEAD_MIN = 30  # earliest booking: now + 30 min


def tz(ctx: ToolContext) -> ZoneInfo:
    return ZoneInfo(ctx.agent.get("timezone") or "UTC")


def spoken_day(d: date) -> str:
    return f"{d:%A} {d.day} {d:%B}"


def hhmm(dt: datetime, zone: ZoneInfo) -> str:
    return dt.astimezone(zone).strftime("%H:%M")


def join_words(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def day_hours_say(agent: dict, d: date) -> str:
    day = DAYS[d.weekday()]
    ranges = (agent.get("business_hours") or {}).get(day) or []
    if not ranges:
        return f"On {day.capitalize()}s we're closed."
    parts = [f"{a} to {b}" for a, b in ranges]
    return f"On {day.capitalize()}s we're open {join_words(parts)}."


def local_start(d: date, t: time, zone: ZoneInfo) -> datetime | None:
    """Aware local datetime; None when the wall time doesn't exist (DST gap)."""
    return _aware(datetime.combine(d, t), zone)


def day_bounds(d: date, zone: ZoneInfo) -> tuple[datetime, datetime]:
    start = datetime.combine(d, time(0)).replace(tzinfo=zone)
    return start, datetime.combine(d + timedelta(days=1), time(0)).replace(tzinfo=zone)
