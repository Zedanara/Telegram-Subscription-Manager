"""app.domain.pricing — every boundary is midnight Europe/Warsaw, independent
of the server's local timezone, and only ever compared as an aware instant.

Expected prices are written out literally on purpose: the schedule is the
thing under test, so the tests must not read it back from the module.
"""
from datetime import datetime, timedelta, timezone

import pytest

from app.domain import pricing
from app.domain.pricing import PRICING_TZ, format_price, get_current_price


def test_oct_1_boundary_is_midnight_warsaw_not_utc():
    # Oct 1 00:00 Warsaw (CEST, UTC+2) is Sep 30 22:00 UTC.
    switch = datetime(2026, 9, 30, 22, 0, tzinfo=timezone.utc)
    assert get_current_price(switch - timedelta(microseconds=1)) == 45
    assert get_current_price(switch) == 55
    # Under the old naive/UTC comparison these two hours still showed 45.
    assert get_current_price(datetime(2026, 9, 30, 23, 59, tzinfo=timezone.utc)) == 55


def test_dec_1_boundary_is_midnight_warsaw_not_utc():
    # Dec 1 00:00 Warsaw (CET, UTC+1) is Nov 30 23:00 UTC.
    switch = datetime(2026, 11, 30, 23, 0, tzinfo=timezone.utc)
    assert get_current_price(switch - timedelta(microseconds=1)) == 55
    assert get_current_price(switch) == 35


def test_jan_1_boundary_is_midnight_warsaw_not_utc():
    # Jan 1 00:00 Warsaw (CET, UTC+1) is Dec 31 23:00 UTC.
    switch = datetime(2026, 12, 31, 23, 0, tzinfo=timezone.utc)
    assert get_current_price(switch - timedelta(microseconds=1)) == 35
    assert get_current_price(switch) == 55


@pytest.mark.parametrize(
    ("local", "expected"),
    [
        (datetime(2026, 9, 1, 12, 0, tzinfo=PRICING_TZ), 45),
        (datetime(2026, 9, 30, 23, 59, 59, tzinfo=PRICING_TZ), 45),
        (datetime(2026, 10, 1, 0, 0, tzinfo=PRICING_TZ), 55),
        (datetime(2026, 11, 2, 12, 0, tzinfo=PRICING_TZ), 55),
        (datetime(2026, 11, 30, 23, 59, 59, tzinfo=PRICING_TZ), 55),
        (datetime(2026, 12, 1, 0, 0, 0, tzinfo=PRICING_TZ), 35),
        (datetime(2026, 12, 15, 12, 0, tzinfo=PRICING_TZ), 35),
        (datetime(2026, 12, 31, 23, 59, 59, tzinfo=PRICING_TZ), 35),
        (datetime(2027, 1, 1, 0, 0, 0, tzinfo=PRICING_TZ), 55),
        (datetime(2027, 6, 1, 12, 0, tzinfo=PRICING_TZ), 55),
    ],
)
def test_price_by_warsaw_wall_clock(local, expected):
    assert get_current_price(local) == expected


def test_default_reads_the_shared_utc_clock(monkeypatch):
    for instant, expected in [
        (datetime(2026, 9, 1, tzinfo=timezone.utc), 45),
        (datetime(2026, 11, 2, tzinfo=timezone.utc), 55),
        (datetime(2026, 12, 15, tzinfo=timezone.utc), 35),
        (datetime(2027, 1, 2, tzinfo=timezone.utc), 55),
    ]:
        monkeypatch.setattr(pricing, "utcnow", lambda instant=instant: instant)
        assert get_current_price() == expected


def test_naive_datetime_is_rejected():
    with pytest.raises(ValueError):
        get_current_price(datetime(2026, 11, 2))


def test_format_price():
    assert format_price(35) == "35 zł"
    assert format_price(55) == "55 zł"


def test_the_shipped_schedule_is_valid():
    pricing._validate_schedule(pricing._PRICE_SCHEDULE)


def test_unsorted_schedule_is_rejected():
    schedule = (
        (datetime(2026, 12, 1, tzinfo=PRICING_TZ), 35),
        (datetime(2026, 10, 1, tzinfo=PRICING_TZ), 55),
    )
    with pytest.raises(ValueError, match="increasing"):
        pricing._validate_schedule(schedule)


def test_duplicate_start_is_rejected():
    start = datetime(2026, 12, 1, tzinfo=PRICING_TZ)
    with pytest.raises(ValueError, match="increasing"):
        pricing._validate_schedule(((start, 35), (start, 55)))


def test_naive_schedule_entry_is_rejected():
    with pytest.raises(ValueError, match="timezone-aware"):
        pricing._validate_schedule(((datetime(2026, 12, 1), 35),))


def test_unsorted_schedule_fails_at_import():
    """The module-level check is what makes a bad edit fail loudly: re-run
    the module source with a swapped schedule and expect the import to die."""
    source = pricing.__file__
    text = open(source, encoding="utf-8").read()
    swapped = text.replace(
        "datetime(2026, 10, 1, tzinfo=PRICING_TZ), 55),\n"
        "    (datetime(2026, 12, 1, tzinfo=PRICING_TZ), 35)",
        "datetime(2026, 12, 1, tzinfo=PRICING_TZ), 35),\n"
        "    (datetime(2026, 10, 1, tzinfo=PRICING_TZ), 55)",
    )
    assert swapped != text, "schedule layout changed — update this test's swap"
    with pytest.raises(ValueError, match="increasing"):
        exec(compile(swapped, source, "exec"), {"__name__": "pricing_unsorted"})
