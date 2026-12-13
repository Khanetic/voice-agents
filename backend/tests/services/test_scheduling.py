from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.services.scheduling import available_slots, is_within_hours, opening_ranges, spread

BERLIN = ZoneInfo("Europe/Berlin")
HOURS = {"monday": [["09:00", "12:00"]], "tuesday": [["09:00", "11:00"], ["14:00", "15:00"]],
         "sunday": [["00:00", "06:00"]]}
MON = date(2030, 1, 7)
EARLY = datetime(2030, 1, 1, tzinfo=UTC)


def slots(day=MON, hours=HOURS, now=EARLY, **kw):
    args = {"duration_min": 30, "interval_min": 30, "capacity": 1, "bookings": [], "limit": None}
    return available_slots(day=day, hours=hours, tz="Europe/Berlin", now=now, **(args | kw))


def hm(xs):
    return [x.astimezone(BERLIN).strftime("%H:%M") for x in xs]


def test_closed_day_empty():
    assert slots(day=date(2030, 1, 9)) == []  # Wednesday not in HOURS
    assert opening_ranges(date(2030, 1, 9), HOURS, BERLIN) == []


def test_slot_must_fit_before_range_end():
    assert hm(slots(duration_min=45)) == ["09:00", "09:30", "10:00", "10:30", "11:00"]
    assert hm(slots(duration_min=180)) == ["09:00"]
    assert slots(duration_min=181) == []


def test_split_shift():
    assert hm(slots(day=date(2030, 1, 8), duration_min=60)) == ["09:00", "09:30", "10:00",
                                                                 "14:00"]


def test_lead_time():
    now = datetime(2030, 1, 7, 9, 50, tzinfo=BERLIN)
    got = slots(now=now, interval_min=10)
    assert hm(got)[0] == "10:20" and got[0] >= now + timedelta(minutes=30)


@pytest.mark.parametrize("taken,expected_free", [(1, True), (2, False)])
def test_capacity(taken, expected_free):
    start = datetime(2030, 1, 7, 10, 0, tzinfo=BERLIN)
    bookings = [{"starts_at": start.isoformat(), "ends_at": (start + timedelta(minutes=30))
                 .isoformat(), "status": "booked"}] * taken
    free = "10:00" in hm(slots(capacity=2, bookings=bookings))
    assert free is expected_free


def test_cancelled_bookings_ignored_and_partial_overlap_blocks():
    start = datetime(2030, 1, 7, 10, 15, tzinfo=BERLIN)
    b = {"starts_at": start, "ends_at": start + timedelta(minutes=30)}
    got = hm(slots(bookings=[b]))
    assert "10:00" not in got and "10:30" not in got and "11:00" in got
    assert "10:00" in hm(slots(bookings=[b | {"status": "cancelled"}]))


def test_spring_forward_no_missing_or_fake_hour():
    day = date(2030, 3, 31)  # Sunday, Berlin skips 02:00-03:00
    got = slots(day=day, interval_min=60, duration_min=60)
    assert hm(got) == ["00:00", "01:00", "03:00", "04:00", "05:00"]
    assert len({g.astimezone(UTC) for g in got}) == len(got)


def test_fall_back_no_duplicate_wall_time():
    day = date(2030, 10, 27)  # Sunday, Berlin repeats 02:00-03:00
    got = slots(day=day, interval_min=60, duration_min=60)
    assert hm(got) == ["00:00", "01:00", "02:00", "03:00", "04:00", "05:00"]


def test_tomorrow_late_evening_uses_local_date():
    from app.services.timeutil import parse_local_date

    now = datetime(2030, 1, 6, 22, 50, tzinfo=UTC)  # 23:50 Sunday in Berlin
    day = parse_local_date("tomorrow", BERLIN, now=now)
    assert day == MON
    assert hm(slots(day=day, now=now))[0] == "09:00"


def test_limit_spreads():
    got = hm(slots(interval_min=15, limit=3))
    assert got == ["09:00", "10:15", "11:30"]


@pytest.mark.parametrize("n", [0, 1, 2, 3, 5, 20])
def test_spread_properties(n):
    xs = [EARLY + timedelta(minutes=15 * i) for i in range(10)]
    out = spread(xs + xs[:3], n)
    assert len(out) <= n and out == sorted(set(out))
    if n >= 2:
        assert out[0] == xs[0] and out[-1] == xs[-1]


def test_is_within_hours():
    s = datetime(2030, 1, 7, 9, 0, tzinfo=BERLIN)
    assert is_within_hours(s, s + timedelta(hours=3), HOURS, BERLIN)
    assert not is_within_hours(s, s + timedelta(hours=3, minutes=1), HOURS, BERLIN)
    tue = datetime(2030, 1, 8, 10, 30, tzinfo=BERLIN)
    assert not is_within_hours(tue, tue + timedelta(hours=4), HOURS, BERLIN)  # spans lunch gap
    assert not is_within_hours(s + timedelta(days=2), s + timedelta(days=2, hours=1), HOURS,
                               BERLIN)


def test_naive_now_rejected():
    with pytest.raises(ValueError):
        slots(now=datetime(2030, 1, 1))
