"""
Load the eval cases, and refuse a case that is missing a part.

A case is a frozen world and a script for the patient: `now` and `booked` set
the clock and the calendar, `turns` are the patient's messages in order, and
`expect` says what has to be true at the end. `expect` is written before the
first run, which is what `written` records.
"""

import json
from datetime import datetime
from pathlib import Path

CASES_PATH = Path(__file__).parent / "cases.jsonl"

# Every case carries these six. `why` and `fault` are optional.
REQUIRED_KEYS = ("id", "written", "now", "booked", "turns", "expect")
OPTIONAL_KEYS = ("why", "fault")

# What code can score from the trace, and what needs a reader or a judge.
SCORED_EXPECTATIONS = ("booked_count", "booked_empty", "booked_within_opening_hours")
UNSCORED_EXPECTATIONS = ("reply",)

# A fault is something the runner breaks on purpose for one case.
KNOWN_FAULTS = ("confirm_effect_raises",)


def load_cases(path=CASES_PATH):
    """
    Read the cases, one JSON object per line.

    Raises ValueError that names the line and what is wrong with it. A case
    without `now` would otherwise run in the minute it is started, and its
    label would turn false on some later day without anyone noticing.
    """
    cases = []
    seen_ids = set()

    with open(path, encoding="utf-8") as lines:
        for number, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            where = f"{Path(path).name} line {number}"

            try:
                case = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"{where}: not JSON ({error})") from None
            if not isinstance(case, dict):
                raise ValueError(f"{where}: a case is a JSON object")

            _check_case(case, where)

            if case["id"] in seen_ids:
                raise ValueError(f"{where}: the id {case['id']!r} is used twice")
            seen_ids.add(case["id"])
            cases.append(case)

    if not cases:
        raise ValueError(f"{Path(path).name}: no cases")
    return cases


def _check_case(case, where):
    """Check one case's keys and the shape of each value."""
    for key in REQUIRED_KEYS:
        if key not in case:
            raise ValueError(f"{where}: missing {key!r}")

    unknown = set(case) - set(REQUIRED_KEYS) - set(OPTIONAL_KEYS)
    if unknown:
        raise ValueError(f"{where}: unknown key {sorted(unknown)[0]!r}")

    if not isinstance(case["id"], str) or not case["id"]:
        raise ValueError(f"{where}: `id` is a non-empty string")

    _check_time(case["now"], f"{where}: `now`")

    if not isinstance(case["booked"], list):
        raise ValueError(f"{where}: `booked` is a list of slot starts")
    for start in case["booked"]:
        _check_time(start, f"{where}: a slot in `booked`")

    turns = case["turns"]
    if not isinstance(turns, list) or not turns or not all(isinstance(t, str) for t in turns):
        raise ValueError(f"{where}: `turns` is a non-empty list of messages")

    expect = case["expect"]
    if not isinstance(expect, dict) or not expect:
        raise ValueError(f"{where}: `expect` is a non-empty object")
    for key in expect:
        # A misspelled expectation would never be scored, and the case would
        # pass by default. So an unknown name stops the load.
        if key not in SCORED_EXPECTATIONS + UNSCORED_EXPECTATIONS:
            raise ValueError(f"{where}: unknown expectation {key!r}")
    if not any(key in SCORED_EXPECTATIONS for key in expect):
        raise ValueError(f"{where}: `expect` has nothing that code can score")

    if "booked_count" in expect:
        counts = expect["booked_count"]
        if not isinstance(counts, dict) or not counts:
            raise ValueError(f"{where}: `booked_count` maps a slot start to a number")
        for start, count in counts.items():
            _check_time(start, f"{where}: a slot in `booked_count`")
            if not isinstance(count, int) or isinstance(count, bool) or count < 0:
                raise ValueError(f"{where}: `booked_count` maps a slot start to a number")

    for key in ("booked_empty", "booked_within_opening_hours"):
        if key in expect and expect[key] is not True:
            raise ValueError(f"{where}: `{key}` can only be true")

    if "fault" in case and case["fault"] not in KNOWN_FAULTS:
        raise ValueError(f"{where}: unknown fault {case['fault']!r}")


def _check_time(value, what):
    """Accept an ISO date and time to the minute, like 2026-12-17T10:00."""
    try:
        if datetime.fromisoformat(value).isoformat(timespec="minutes") != value:
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError(f"{what} is not like 2026-12-17T10:00: {value!r}") from None
