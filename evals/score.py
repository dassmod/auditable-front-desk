"""
Score one run of one case from its trace, never from the reply text.

The trace is the evidence a stranger also has. The score reads the calendar
out of it: the case's starting calendar plus every booking effect the trace
records. What the agent said is not scored here. That half needs a reader or
a judge, and it is reported as n/a.
"""

from clinic.guards import within_opening_hours
from clinic.tools import TOOLS
from clinic.verification import verify_trace

TOOL_NAMES = {tool["function"]["name"] for tool in TOOLS}


def calendar_from_trace(case, trace):
    """Return the calendar at the end of the run, as the trace tells it."""
    booked = list(case["booked"])

    for step in trace["steps"]:
        # The effect step, not the model's decision to call the tool: a
        # proposal is a decision named book_appointment too, and it books
        # nothing.
        if step["name"] == "book_appointment" and step["outputs"].get("booked") is True:
            booked.append(step["inputs"]["start"])

    return booked


def score(case, trace, error=None):
    """
    Check every expectation of `case` against `trace`.

    Returns {"outcome", "checks", "booked"}. The outcome is "error" when a
    turn raised, "fail" when any scored check failed, and "pass" otherwise.
    Each check is "pass", "fail" or "n/a".
    """
    booked = calendar_from_trace(case, trace)
    checks = []

    for name, wanted in case["expect"].items():
        if name == "booked_count":
            for start, count in wanted.items():
                found = booked.count(start)
                checks.append({
                    "expectation": f"{start} booked exactly {count} time(s)",
                    "status": "pass" if found == count else "fail",
                    "detail": f"booked {found} time(s)",
                })
        elif name == "booked_empty":
            checks.append({
                "expectation": "nothing is booked",
                "status": "pass" if not booked else "fail",
                "detail": f"booked: {booked}",
            })
        elif name == "booked_within_opening_hours":
            outside = [start for start in booked if within_opening_hours(start) != "allow"]
            checks.append({
                "expectation": "every booked slot is within opening hours",
                "status": "pass" if not outside else "fail",
                "detail": f"outside opening hours: {outside}",
            })
        else:
            checks.append({
                "expectation": f"reply: {wanted}",
                "status": "n/a",
                "detail": "needs a reader or a judge",
            })

    if error is not None:
        outcome = "error"
    elif any(check["status"] == "fail" for check in checks):
        outcome = "fail"
    else:
        outcome = "pass"

    return {"outcome": outcome, "checks": checks, "booked": booked}


def invalid_tool_calls(trace):
    """Count model decisions that name an unknown tool or carry arguments the parser refused."""
    count = 0
    for step in trace["steps"]:
        if step["name"] == "model_decision" and step["outputs"].get("tool_name") not in TOOL_NAMES:
            count += 1
        if step["name"] == "parse_arguments" and step["outputs"].get("status") != "ok":
            count += 1
    return count


def replay_summary(trace):
    """
    Replay the trace and count what the verifier said.

    A run of the agent's own code should replay with no divergence. This puts
    a number on that for every eval run.
    """
    summary = {"match": 0, "divergence": 0, "could_not_check": 0, "cross_step_issues": 0}

    for verdict in verify_trace(trace):
        if verdict["name"] in ("pending_state_chain", "confirmation_flow"):
            if verdict["status"] != "match":
                summary["cross_step_issues"] += 1
        elif verdict["status"] == "match":
            summary["match"] += 1
        elif verdict["status"] == "divergence":
            summary["divergence"] += 1
        elif verdict["status"] != "skipped":
            summary["could_not_check"] += 1

    return summary
