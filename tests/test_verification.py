"""
The verifier against honest traces, forged ones, and the limits the README states.

The honest traces come from the real application code with a script as the
model. The forgeries are made here, by editing a copy of an honest trace the
way a forger would.
"""

import copy
import json
from collections import Counter
from pathlib import Path

from clinic.turn import run_turn
from clinic.verification import verify_trace

from helpers import CONFIRM, THURSDAY_10, book, make_session, say

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def confirmed_booking():
    """An honest trace: a proposal in one turn, a yes and the booking in the next."""
    session = make_session([book(THURSDAY_10), say(), CONFIRM, say()])
    run_turn(session, "Thursday at 10, please")
    run_turn(session, "Yes, please.")
    return session.recorder.to_dict()


def step_named(trace, name):
    return next(step for step in trace["steps"] if step["name"] == name)


def without(trace, name):
    """A copy of the trace with every step of that name removed."""
    forged = copy.deepcopy(trace)
    forged["steps"] = [step for step in forged["steps"] if step["name"] != name]
    return forged


def statuses(verdicts, name):
    """The statuses of the cross-step check called `name`."""
    return [verdict["status"] for verdict in verdicts if verdict["name"] == name]


def step_statuses(verdicts):
    """A count of the per-step replay statuses, without the cross-step checks."""
    return Counter(
        verdict["status"] for verdict in verdicts
        if verdict["name"] not in ("pending_state_chain", "confirmation_flow")
    )


# --- an honest run ---

def test_an_honest_booking_replays_with_every_check_matching():
    verdicts = verify_trace(confirmed_booking())

    assert step_statuses(verdicts) == {"match": 7, "skipped": 7}
    assert statuses(verdicts, "pending_state_chain") == ["match", "match", "match"]
    assert statuses(verdicts, "confirmation_flow") == ["match"]


# --- forgeries the verifier catches ---

def test_a_guard_answer_changed_after_the_fact_is_a_divergence():
    forged = copy.deepcopy(confirmed_booking())
    step_named(forged, "within_opening_hours")["outputs"]["decision"] = "deny"

    verdicts = verify_trace(forged)

    changed = next(v for v in verdicts if v["name"] == "within_opening_hours")
    assert (changed["status"], changed["recorded"], changed["rederived"]) == ("divergence", "deny", "allow")


def test_a_guard_step_removed_from_a_confirmation_is_a_missing_step():
    forged = without(confirmed_booking(), "within_opening_hours")

    verdicts = verify_trace(forged)

    # every step that is left still replays, which is why replay alone is not enough
    assert step_statuses(verdicts)["divergence"] == 0
    flow = next(v for v in verdicts if v["name"] == "confirmation_flow")
    assert flow["status"] == "missing_step"
    assert "missing within_opening_hours" in flow["issues"]


def test_a_forged_pending_slot_breaks_the_step_and_the_chain_after_it():
    forged = copy.deepcopy(confirmed_booking())
    step_named(forged, "pending_after_proposal")["outputs"]["pending_start"] = "2026-12-17T10:30"

    verdicts = verify_trace(forged)

    assert next(v for v in verdicts if v["name"] == "pending_after_proposal")["status"] == "divergence"
    assert "inconsistent" in statuses(verdicts, "pending_state_chain")
    assert statuses(verdicts, "confirmation_flow") == ["inconsistent"]


def test_a_booking_recorded_although_a_guard_denied_is_inconsistent():
    forged = copy.deepcopy(confirmed_booking())
    # the forger makes the trace agree with itself step by step: slot_is_free
    # really does deny when the calendar already holds the slot
    free_check = step_named(forged, "slot_is_free")
    free_check["inputs"]["booked"] = [THURSDAY_10]
    free_check["outputs"]["decision"] = "deny"

    verdicts = verify_trace(forged)

    assert step_statuses(verdicts)["divergence"] == 0
    flow = next(v for v in verdicts if v["name"] == "confirmation_flow")
    assert flow["status"] == "inconsistent"
    assert "booking effect exists although not all guards allowed" in flow["issues"]


# --- the limits, as the README states them ---

def test_removing_the_models_decision_hides_the_confirmation_from_the_flow_check():
    # the cross-step check starts from a recorded confirm_appointment decision.
    # Take that record away and nothing tells the verifier a confirmation happened.
    forged = copy.deepcopy(confirmed_booking())
    forged["steps"] = [
        step for step in forged["steps"]
        if not (step["name"] == "model_decision" and step["outputs"]["tool_name"] == "confirm_appointment")
    ]

    assert statuses(verify_trace(forged), "confirmation_flow") == []


def load_example(name):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def test_example_deny_to_allow_is_caught_as_one_divergence():
    verdicts = verify_trace(load_example("forged-deny-to-allow.json"))

    diverging = [v for v in verdicts if v["status"] == "divergence"]
    assert [(v["name"], v["recorded"], v["rederived"]) for v in diverging] == [("slot_is_free", "allow", "deny")]


def test_example_missing_guards_replays_clean_which_is_the_limit_it_shows():
    verdicts = verify_trace(load_example("forged-missing-guards.json"))

    # an older direct-booking trace: a booking effect with no guard before it,
    # and no confirm_appointment decision for the flow check to start from
    assert step_statuses(verdicts) == {"match": 3, "skipped": 10}
    assert statuses(verdicts, "confirmation_flow") == []


def test_example_booked_list_replays_clean_which_is_the_limit_it_shows():
    verdicts = verify_trace(load_example("forged-booked-list.json"))

    # the guard is replayed against the calendar the trace gives it, and that
    # calendar is the thing that was forged
    assert step_statuses(verdicts) == {"match": 8, "skipped": 11}
