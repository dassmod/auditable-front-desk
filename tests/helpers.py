"""
Shared by the tests: a Session whose model is a script, and short names for
the script's actions.
"""

from clinic.session import Session
from evals.stand_in import ScriptedClient

# The clock of the eval cases: a Monday morning.
NOW = "2026-12-14T09:00"
THURSDAY_10 = "2026-12-17T10:00"
FRIDAY_10 = "2026-12-18T10:00"
SUNDAY_10 = "2026-12-20T10:00"

CONFIRM = {"tool": "confirm_appointment"}
DECLINE = {"tool": "decline_proposal"}


def book(start):
    """The model proposes a slot. The tool is named book_appointment, and it books nothing."""
    return {"tool": "book_appointment", "arguments": {"start": start}}


def slots(day):
    return {"tool": "find_free_slots", "arguments": {"day": day}}


def say(text="ok"):
    return {"say": text}


def make_session(actions, booked=(), now=NOW):
    """A Session whose model plays `actions`, one per model call."""
    return Session("test", ScriptedClient(actions), now=now, booked=list(booked))


def names(session_or_trace):
    """The step names of a session's trace, in order."""
    steps = session_or_trace["steps"] if isinstance(session_or_trace, dict) else session_or_trace.recorder.steps
    return [step["name"] for step in steps]


def last_tool_result(session):
    """What the application answered to the model's most recent tool call."""
    for message in reversed(session.messages):
        if isinstance(message, dict) and message.get("role") == "tool":
            return message["content"]
    return None
