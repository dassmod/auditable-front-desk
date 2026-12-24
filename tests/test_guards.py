"""
The booking guards and the free-slot lookup: pure functions of their arguments.
"""

import pytest

from clinic.guards import not_in_past, slot_is_free, within_opening_hours
from clinic.tools import find_free_slots

MONDAY = "2026-12-14"
SUNDAY = "2026-12-20"


def test_a_slot_is_free_only_while_the_calendar_lacks_it():
    assert slot_is_free("2026-12-17T10:00", []) == "allow"
    assert slot_is_free("2026-12-17T10:00", ["2026-12-17T10:30"]) == "allow"
    assert slot_is_free("2026-12-17T10:00", ["2026-12-17T10:00"]) == "deny"


@pytest.mark.parametrize("start, decision", [
    ("2026-12-14T09:00", "allow"),   # Monday, the first slot
    ("2026-12-14T17:30", "allow"),   # the last slot: it ends at 18:00 exactly
    ("2026-12-14T17:31", "deny"),    # would end one minute after closing
    ("2026-12-14T08:59", "deny"),    # one minute before opening
    ("2026-12-14T18:00", "deny"),    # starts at closing time
    ("2026-12-14T23:45", "deny"),    # ends on the next day
    ("2026-12-19T10:00", "deny"),    # Saturday
    ("2026-12-20T10:00", "deny"),    # Sunday
])
def test_opening_hours(start, decision):
    assert within_opening_hours(start) == decision


def test_a_slot_has_to_be_later_than_now():
    now = "2026-12-14T09:00"
    assert not_in_past("2026-12-14T09:01", now) == "allow"
    assert not_in_past("2026-12-14T09:00", now) == "deny"   # now itself is not later than now
    assert not_in_past("2026-12-07T10:00", now) == "deny"


def test_not_in_past_reads_no_clock():
    # the same slot against two values of `now`: only the argument decides
    assert not_in_past("2026-12-17T10:00", "2026-12-14T09:00") == "allow"
    assert not_in_past("2026-12-17T10:00", "2026-12-21T09:00") == "deny"


def test_an_open_day_with_nothing_booked_has_eighteen_slots():
    free = find_free_slots(MONDAY, [])

    assert len(free) == 18
    assert (free[0], free[-1]) == ("2026-12-14T09:00", "2026-12-14T17:30")
    assert free == sorted(free)


def test_booked_slots_are_left_out_and_a_closed_day_has_none():
    free = find_free_slots(MONDAY, ["2026-12-14T09:00", "2026-12-14T10:30"])

    assert len(free) == 16
    assert "2026-12-14T09:00" not in free and "2026-12-14T10:30" not in free
    assert find_free_slots(SUNDAY, []) == []
