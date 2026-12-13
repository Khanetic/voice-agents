from datetime import UTC, date, datetime, time

import pytest

from app.services.timeutil import fmt_spoken, parse_local_date, parse_local_time, to_local

BERLIN = "Europe/Berlin"


def test_to_local_and_naive_rejected():
    local = to_local(datetime(2026, 7, 1, 8, 0, tzinfo=UTC), BERLIN)
    assert (local.hour, local.utcoffset().total_seconds()) == (10, 7200)
    with pytest.raises(ValueError):
        to_local(datetime(2026, 7, 1, 8, 0), BERLIN)


def test_parse_iso_date():
    assert parse_local_date("2026-12-03", BERLIN) == date(2026, 12, 3)


@pytest.mark.parametrize("s", [None, "", "next friday", "2026-13-01", "03.12.2026"])
def test_bad_dates(s):
    assert parse_local_date(s, BERLIN, now=datetime(2026, 1, 1, tzinfo=UTC)) is None


def test_tomorrow_uses_agent_date_not_server_date():
    now = datetime(2026, 12, 3, 22, 50, tzinfo=UTC)  # 23:50 in Berlin, still Dec 3 in UTC
    assert parse_local_date("tomorrow", BERLIN, now=now) == date(2026, 12, 4)
    assert parse_local_date("Today", BERLIN, now=now) == date(2026, 12, 3)
    now = datetime(2026, 12, 3, 23, 30, tzinfo=UTC)  # 00:30 Dec 4 in Berlin
    assert parse_local_date("tomorrow", BERLIN, now=now) == date(2026, 12, 5)


def test_relative_needs_now():
    with pytest.raises(ValueError):
        parse_local_date("today", BERLIN)


@pytest.mark.parametrize(
    "s,t",
    [("10:30", time(10, 30)), ("9.15", time(9, 15)), ("14h00", time(14)), ("10am", time(10)),
     ("3:15 pm", time(15, 15)), ("12am", time(0)), ("12 p.m.", time(12)), (" 7 ", time(7))],
)
def test_times(s, t):
    assert parse_local_time(s) == t


@pytest.mark.parametrize("s", [None, "", "noon", "25:00", "10:61", "13pm", "0am", "10:5"])
def test_bad_times(s):
    assert parse_local_time(s) is None


def test_fmt_spoken():
    dt = to_local(datetime(2026, 12, 1, 9, 30, tzinfo=UTC), BERLIN)
    assert fmt_spoken(dt) == "Tuesday 1 December at 10:30"
