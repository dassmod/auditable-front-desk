"""
The two parsers. `parse_booking` reads a typed command for the scripted loop.
`parse_arguments` checks the arguments of the model's book_appointment call.
"""

import pytest

from clinic.parser import parse_arguments, parse_booking

NOW = "2026-10-01T09:12"   # a Thursday


@pytest.mark.parametrize("text, start", [
    ("book tuesday 15:00", "2026-10-06T15:00"),
    ("book tuesday 9:00", "2026-10-06T09:00"),
    ("book thursday 10:00", "2026-10-08T10:00"),   # a weekday means its next occurrence, never today
    ("BOOK Tuesday 15:00", "2026-10-06T15:00"),
])
def test_a_typed_booking_becomes_a_slot_start(text, start):
    assert parse_booking(text, NOW) == start


@pytest.mark.parametrize("text", [
    "book tuesday banana",       # no time
    "book banana 15:00",         # no such day
    "book sunday 10:00",         # the clinic is closed, so the parser knows no Sunday
    "reserve tuesday 15:00",     # another verb
    "book tuesday",              # too few words
    "book tuesday at 15:00",     # too many
])
def test_a_command_it_cannot_read_gives_none(text):
    assert parse_booking(text, NOW) is None


def test_the_same_text_and_clock_always_give_the_same_slot():
    assert parse_booking("book tuesday 15:00", NOW) == parse_booking("book tuesday 15:00", NOW)
    # one week later the same words mean the following Tuesday
    assert parse_booking("book tuesday 15:00", "2026-10-08T09:12") == "2026-10-13T15:00"


@pytest.mark.parametrize("arguments, status", [
    ('{"start": "2026-10-12T10:00"}', "ok"),
    ("{}", "missing_start"),
    ("not json", "invalid_json"),
    ("[]", "not_an_object"),
    ('"2026-10-12T10:00"', "not_an_object"),
])
def test_parse_arguments_names_the_layer_that_failed(arguments, status):
    assert parse_arguments(arguments) == status
