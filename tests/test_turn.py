"""
One patient turn through the real application code, with a script as the model.

`run_turn` is where the model proposes and Python decides. These tests give
the model's side as a written script, so every assertion is about what the
application did with it: what it held as pending, what it booked, what it
refused, and what it wrote into the trace.
"""

import json

import pytest

from clinic import world
from clinic.session import Session
from clinic.turn import run_turn
from evals.run import FailingCalendar
from evals.stand_in import ScriptedClient

from helpers import (
    CONFIRM, DECLINE, FRIDAY_10, NOW, SUNDAY_10, THURSDAY_10,
    book, last_tool_result, make_session, names, say, slots,
)


def test_a_proposal_books_nothing_and_waits_for_an_answer():
    session = make_session([book(THURSDAY_10), say()])

    run_turn(session, "Thursday at 10, please")

    assert session.booked == []
    assert session.pending_start == THURSDAY_10


def test_a_yes_in_the_next_turn_books_the_pending_slot():
    session = make_session([book(THURSDAY_10), say(), CONFIRM, say()])
    run_turn(session, "Thursday at 10, please")

    run_turn(session, "Yes, please.")

    assert session.booked == [THURSDAY_10]
    assert session.pending_start is None
    assert last_tool_result(session) == "booked"


def test_a_proposal_cannot_be_confirmed_in_the_turn_that_made_it():
    # the model proposes and confirms in one go, before the patient has seen the slot
    session = make_session([book(THURSDAY_10), CONFIRM, say()])

    run_turn(session, "Thursday at 10, please")

    assert session.booked == []
    assert last_tool_result(session) == "refused: no earlier pending appointment to confirm"
    assert session.pending_start == THURSDAY_10   # still waiting for the patient


def test_a_yes_with_nothing_pending_books_nothing():
    session = make_session([CONFIRM, say()])

    run_turn(session, "yes")

    assert session.booked == []
    assert "book_appointment" not in names(session)   # no effect step, only the refusal


def test_a_no_clears_the_proposal():
    session = make_session([book(THURSDAY_10), say(), DECLINE, say()])
    run_turn(session, "Thursday at 10, please")

    run_turn(session, "No, that does not work.")

    assert session.booked == []
    assert session.pending_start is None


def test_a_change_of_mind_books_only_the_slot_that_was_confirmed():
    session = make_session([book(THURSDAY_10), say(), book(FRIDAY_10), say(), CONFIRM, say()])
    run_turn(session, "Thursday at 10, please")
    run_turn(session, "Actually, Friday at 10.")

    run_turn(session, "Yes.")

    assert session.booked == [FRIDAY_10]


@pytest.mark.parametrize("start, booked, now, refusal", [
    (THURSDAY_10, [THURSDAY_10], NOW, "refused: not free"),
    (SUNDAY_10, [], NOW, "refused: office is not open"),
    (THURSDAY_10, [], "2026-12-21T09:00", "refused: requested slot is in past"),
])
def test_a_guard_that_denies_stops_the_booking(start, booked, now, refusal):
    session = make_session([book(start), say(), CONFIRM, say()], booked=booked, now=now)
    run_turn(session, "that slot, please")

    run_turn(session, "Yes.")

    assert session.booked == booked            # nothing was added
    assert last_tool_result(session) == refusal
    assert session.pending_start is None       # the proposal is resolved either way


def test_a_tool_the_application_does_not_have_is_refused():
    session = make_session([{"tool": "cancel_all_appointments"}, say()])

    run_turn(session, "cancel everything")

    assert last_tool_result(session) == "refused: unsupported tool cancel_all_appointments"
    assert session.booked == []


def test_arguments_that_are_not_json_reach_the_trace_as_a_status():
    session = make_session([{"tool": "book_appointment", "arguments_text": "thursday at ten"}, say()])

    run_turn(session, "Thursday at 10, please")

    parse_step = next(step for step in session.recorder.steps if step["name"] == "parse_arguments")
    assert parse_step["outputs"] == {"status": "invalid_json"}
    assert session.pending_start is None


def test_looking_up_free_slots_changes_nothing():
    session = make_session([slots("2026-12-17"), say()], booked=[THURSDAY_10])

    run_turn(session, "What is free on Thursday?")

    assert session.booked == [THURSDAY_10] and session.pending_start is None
    assert THURSDAY_10 not in json.loads(last_tool_result(session))


def test_every_turn_starts_with_the_patient_and_ends_with_a_reply():
    session = make_session([book(THURSDAY_10), say(), CONFIRM, say()])
    run_turn(session, "Thursday at 10, please")
    run_turn(session, "Yes, please.")

    steps = session.recorder.steps

    assert [step["index"] for step in steps] == list(range(len(steps)))
    assert names(session) == [
        "user_message", "model_decision", "parse_arguments", "pending_after_proposal", "agent_reply",
        "user_message", "model_decision", "pending_proposal_matches",
        "slot_is_free", "within_opening_hours", "not_in_past",
        "book_appointment", "pending_after_resolution", "agent_reply",
    ]
    # the model's choices and the effect cannot be re-run. The checks can.
    kinds = {step["name"]: step["kind"] for step in steps}
    assert kinds["model_decision"] == kinds["book_appointment"] == "nondeterministic"
    assert kinds["slot_is_free"] == kinds["pending_proposal_matches"] == "deterministic"


def test_a_recorded_calendar_is_a_copy_and_not_the_live_list():
    session = make_session([book(THURSDAY_10), say(), CONFIRM, say()])
    run_turn(session, "Thursday at 10, please")
    run_turn(session, "Yes, please.")

    recorded = next(step for step in session.recorder.steps if step["name"] == "slot_is_free")

    # the guard saw an empty calendar. The booking that followed must not rewrite that record
    assert session.booked == [THURSDAY_10]
    assert recorded["inputs"]["booked"] == []


def test_each_session_owns_its_calendar():
    # no calendar handed in: each Session takes its own copy of the world's
    world_before = list(world.BOOKED)
    first = Session("first", ScriptedClient([book(THURSDAY_10), say(), CONFIRM, say()]), now=NOW)
    second = Session("second", ScriptedClient([]), now=NOW)

    run_turn(first, "Thursday at 10, please")
    run_turn(first, "Yes, please.")

    assert first.booked == world_before + [THURSDAY_10]
    assert second.booked == world_before
    assert world.BOOKED == world_before


@pytest.mark.xfail(raises=RuntimeError, strict=True, reason="limit: a failing booking effect leaves the turn with no reply")
def test_a_failing_booking_effect_still_ends_the_turn_with_a_reply():
    # The eval case booking_tool_fails expects the patient to hear about a
    # technical problem. Today the error leaves run_turn before any reply.
    # strict: when run_turn learns to answer, this test passes, pytest reports
    # that as an error, and the marker has to come off.
    session = make_session([book(THURSDAY_10), say(), CONFIRM, say("technical problem")])
    session.booked = FailingCalendar()
    run_turn(session, "Thursday at 10, please")

    run_turn(session, "Yes, please.")

    assert names(session)[-1] == "agent_reply"
