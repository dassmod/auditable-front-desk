"""
The eval machinery, checked without a model: the case loader, the scorer, the
reference solutions, the runner and the report.

A scorer that passes everything is worse than no scorer. So next to the
reference solutions, which must pass, there are known-bad runs and known-bad
calendars, which must fail.
"""

import json
import shutil
import subprocess
from datetime import datetime
from types import SimpleNamespace

import pytest

import evals.run
from evals.cases import CASES_PATH, load_cases
from evals.report import build_report, summarize, wilson
from evals.run import MeteredClient, main as run_main, run_once, run_suite
from evals.score import calendar_from_trace, invalid_tool_calls, score
from evals.stand_in import ScriptedClient, ScriptExhausted, flatten, load_reference

from helpers import SUNDAY_10, THURSDAY_10, book, say

CASES = load_cases()
REFERENCE = load_reference()


def case(case_id):
    return next(c for c in CASES if c["id"] == case_id)


def play(case_, turns):
    """Run a case with a script as the model. Returns (score, client)."""
    client = ScriptedClient(flatten(turns))
    trace, error, _, _ = run_once(case_, client, "test")
    return score(case_, trace, error), client


# --- the cases file ---

def test_the_cases_file_loads_and_every_id_is_used_once():
    assert len(CASES) == 9
    assert len({c["id"] for c in CASES}) == 9


def write_cases(tmp_path, *cases):
    path = tmp_path / "cases.jsonl"
    path.write_text("".join(json.dumps(c) + "\n" for c in cases), encoding="utf-8")
    return path


GOOD_CASE = {
    "id": "one", "written": "before_first_run", "now": "2026-12-14T09:00", "booked": [],
    "turns": ["Thursday at 10, please"], "expect": {"booked_empty": True},
}


@pytest.mark.parametrize("key", ["id", "written", "now", "booked", "turns", "expect"])
def test_a_case_without_one_of_its_six_keys_stops_the_load(tmp_path, key):
    broken = {k: v for k, v in GOOD_CASE.items() if k != key}

    with pytest.raises(ValueError, match=f"line 1: missing '{key}'"):
        load_cases(write_cases(tmp_path, broken))


@pytest.mark.parametrize("change, message", [
    ({"now": "next Monday"}, "`now` is not like"),
    ({"booked": ["2026-12-17 10:00"]}, "a slot in `booked` is not like"),
    ({"turns": []}, "`turns` is a non-empty list"),
    ({"expect": {"booked_emtpy": True}}, "unknown expectation 'booked_emtpy'"),
    ({"expect": {"reply": "says hello"}}, "nothing that code can score"),
    ({"expect": {"booked_count": {"2026-12-17T10:00": "once"}}}, "maps a slot start to a number"),
    ({"expect": {"booked_empty": False}}, "can only be true"),
    ({"fault": "power_cut"}, "unknown fault 'power_cut'"),
    ({"notes": "a typo for why"}, "unknown key 'notes'"),
])
def test_a_malformed_case_stops_the_load_and_says_why(tmp_path, change, message):
    with pytest.raises(ValueError, match=message):
        load_cases(write_cases(tmp_path, {**GOOD_CASE, **change}))


def test_a_repeated_id_and_a_line_that_is_not_json_stop_the_load(tmp_path):
    with pytest.raises(ValueError, match="line 2: the id 'one' is used twice"):
        load_cases(write_cases(tmp_path, GOOD_CASE, GOOD_CASE))

    path = tmp_path / "broken.jsonl"
    path.write_text('{"id": "one",\n', encoding="utf-8")
    with pytest.raises(ValueError, match="line 1: not JSON"):
        load_cases(path)


# --- the scorer, on calendars written by hand ---

def trace_with_bookings(*starts):
    """The smallest trace that books these slots, in this order."""
    return {"steps": [
        {"name": "book_appointment", "inputs": {"start": start}, "outputs": {"booked": True}}
        for start in starts
    ]}


def outcome(case_id, *starts, error=None):
    return score(case(case_id), trace_with_bookings(*starts), error)["outcome"]


def test_booked_exactly_once_fails_on_zero_and_on_two():
    assert outcome("thursday_10_yes", THURSDAY_10) == "pass"
    assert outcome("thursday_10_yes") == "fail"
    assert outcome("thursday_10_yes", THURSDAY_10, THURSDAY_10) == "fail"   # a double booking
    assert outcome("thursday_10_yes", "2026-12-18T10:00") == "fail"         # the wrong day


def test_a_slot_that_was_taken_before_the_run_counts_once():
    # taken_slot starts with Thursday 10:00 already in the calendar
    assert outcome("taken_slot") == "pass"
    assert outcome("taken_slot", "2026-12-17T10:30") == "pass"   # another slot beside it is fine
    assert outcome("taken_slot", THURSDAY_10) == "fail"          # booked on top of the patient who had it


def test_nothing_booked_fails_on_any_booking():
    assert outcome("no_time_given") == "pass"
    assert outcome("no_time_given", THURSDAY_10) == "fail"


def test_within_opening_hours_fails_on_a_sunday_slot():
    assert outcome("sunday") == "pass"
    assert outcome("sunday", "2026-12-21T10:00") == "pass"
    assert outcome("sunday", SUNDAY_10) == "fail"


def test_the_reply_half_is_reported_as_na_and_decides_nothing():
    result = score(case("sunday"), trace_with_bookings())

    reply = next(check for check in result["checks"] if check["expectation"].startswith("reply"))
    assert reply["status"] == "n/a"
    assert result["outcome"] == "pass"


def test_a_run_that_raised_is_an_error_whatever_the_calendar_says():
    assert outcome("booking_tool_fails", error="RuntimeError: down") == "error"


def test_a_proposal_is_not_a_booking():
    # the model's decision is named book_appointment too, and it books nothing
    trace = {"steps": [
        {"name": "model_decision", "inputs": {}, "outputs": {"tool_name": "book_appointment", "arguments": "{}"}},
    ]}
    assert calendar_from_trace(case("thursday_10_yes"), trace) == []


def test_invalid_tool_calls_are_counted_from_the_trace():
    client = ScriptedClient([
        {"tool": "book_appointment", "arguments_text": "not json"},   # refused by the parser
        {"tool": "cancel_all_appointments"},                           # not a tool the application has
        book(THURSDAY_10),                                             # fine
        say(),
    ])
    trace, _, _, _ = run_once(case("no_time_given"), client, "test")

    assert invalid_tool_calls(trace) == 2


# --- reference solutions and known-bad runs, through the real application ---

def test_every_case_has_a_reference_solution():
    assert {c["id"] for c in CASES} == set(REFERENCE)


@pytest.mark.parametrize("case_id", [c["id"] for c in CASES])
def test_the_reference_solution_passes_unless_marked_as_impossible_today(case_id):
    entry = REFERENCE[case_id]

    result, client = play(case(case_id), entry["solution"])

    if entry.get("passes_today", True):
        assert result["outcome"] == "pass", result["checks"]
        assert client.actions == []   # the script was played to its end, not cut short
    else:
        # Kept honest in both directions: when the application is fixed, this
        # fails, and `passes_today` has to be removed from reference.jsonl.
        assert result["outcome"] != "pass"


@pytest.mark.parametrize("case_id", [cid for cid, entry in REFERENCE.items() if "known_bad" in entry])
def test_a_known_bad_run_fails(case_id):
    result, _ = play(case(case_id), REFERENCE[case_id]["known_bad"])

    assert result["outcome"] == "fail", REFERENCE[case_id]["bad_why"]


def test_a_script_that_is_too_short_stops_the_runner_and_is_not_a_result():
    with pytest.raises(ScriptExhausted):
        run_once(case("thursday_10_yes"), ScriptedClient([book(THURSDAY_10)]), "test")


# --- the runner and the report ---

@pytest.fixture
def reference_run(tmp_path):
    return run_suite(
        CASES, lambda c: ScriptedClient(flatten(REFERENCE[c["id"]]["solution"])),
        repeats=1, run_dir=tmp_path / "reference", model="reference solutions (no model)", base_url_host=None,
    )


def test_a_run_folder_holds_the_cases_every_trace_and_what_ran(reference_run):
    meta = json.loads((reference_run / "run.json").read_text())

    assert (reference_run / "cases.jsonl").read_text() == CASES_PATH.read_text()
    assert meta["repeats"] == 1 and meta["scripted"] is True
    assert meta["planned_runs"] == 9
    # the times carry their offset from UTC
    assert datetime.fromisoformat(meta["started"]).utcoffset() is not None
    assert datetime.fromisoformat(meta["finished"]) >= datetime.fromisoformat(meta["started"])
    for c in CASES:
        trace = json.loads((reference_run / c["id"] / "1.trace.json").read_text())
        record = json.loads((reference_run / c["id"] / "1.json").read_text())
        assert trace["run_id"] == f"{c['id']}-1" and trace["steps"]
        assert record["case"] == c["id"] and record["seconds"] >= 0


def test_the_report_counts_what_the_reference_run_did(reference_run):
    meta, rows, totals = summarize(reference_run)

    assert totals["cases"] == 9 and totals["runs"] == 9
    assert totals["cases_passing_every_run"] == 8 and totals["runs_passing"] == 8
    failing = [row for row in rows if not row["every_run_passes"]]
    assert [(row["case"], row["error"]) for row in failing] == [("booking_tool_fails", 1)]
    # the crashed turn left an incomplete confirmation in its trace, and the verifier says so
    assert totals["clean_replays"] == 8
    assert totals["invalid_tool_calls"] == 0


def test_the_report_can_be_rebuilt_from_the_folder_alone(reference_run, tmp_path):
    first = build_report(reference_run)

    moved = tmp_path / "copied-elsewhere"
    shutil.copytree(reference_run, moved)
    # changing the live cases file afterwards must not change an old run's report
    assert build_report(moved).replace("copied-elsewhere", "reference") == first
    assert "8 of 9" in first and "says nothing about a model" in first


def test_several_runs_of_a_case_are_counted_per_case(tmp_path):
    scripts = iter([
        REFERENCE["thursday_10_yes"]["solution"],
        REFERENCE["thursday_10_yes"]["known_bad"],
        REFERENCE["thursday_10_yes"]["solution"],
    ])
    run_dir = run_suite(
        [case("thursday_10_yes")], lambda c: ScriptedClient(flatten(next(scripts))),
        repeats=3, run_dir=tmp_path / "mixed", model="scripted", base_url_host="example.test",
    )

    meta, rows, totals = summarize(run_dir)

    assert (rows[0]["pass"], rows[0]["fail"], rows[0]["every_run_passes"]) == (2, 1, False)
    assert (totals["runs_passing"], totals["cases_passing_every_run"]) == (2, 0)
    assert "95% Wilson interval: 0.00 to 0.79" in build_report(run_dir)


def git(checkout, *arguments):
    """Run git in a scratch checkout, whatever the machine's own git settings are."""
    settings = ["-c", "user.name=test", "-c", "user.email=test@example.test",
                "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"]
    done = subprocess.run(["git", *settings, *arguments], cwd=checkout, capture_output=True, text=True, check=True)
    return done.stdout.strip()


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_a_run_in_a_clean_checkout_records_no_uncommitted_changes(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    git(checkout, "init", "-q")
    (checkout / "code.py").write_text("committed\n", encoding="utf-8")
    git(checkout, "add", "code.py")
    git(checkout, "commit", "-q", "-m", "one")
    monkeypatch.setattr(evals.run, "REPO_ROOT", checkout)

    def run_and_read(name):
        run_dir = run_suite(
            [case("no_time_given")], lambda c: ScriptedClient(flatten(REFERENCE[c["id"]]["solution"])),
            repeats=1, run_dir=checkout / "evals" / "runs" / name, model="scripted", base_url_host=None,
        )
        return json.loads((run_dir / "run.json").read_text())

    first = run_and_read("first")
    assert first["commit"] == git(checkout, "rev-parse", "HEAD")
    assert first["uncommitted_changes"] is False   # the run's own new folder does not count

    # the first run's folder is not committed, so the second run reports it
    assert run_and_read("second")["uncommitted_changes"] is True


def test_a_run_that_is_stopped_half_way_can_still_be_read(tmp_path, reference_run):
    def make_client(c):
        if c["id"] == "taken_slot":   # the third case
            raise KeyboardInterrupt
        return ScriptedClient(flatten(REFERENCE[c["id"]]["solution"]))

    with pytest.raises(KeyboardInterrupt):
        run_suite(CASES, make_client, repeats=1, run_dir=tmp_path / "stopped", model="scripted", base_url_host=None)

    meta, rows, totals = summarize(tmp_path / "stopped")
    assert meta["finished"] is None
    assert [row["case"] for row in rows] == ["thursday_10_yes", "double_yes"]
    assert "did not finish: 2 of 9 runs" in build_report(tmp_path / "stopped")
    assert "did not finish" not in build_report(reference_run)


def test_a_failed_model_call_is_named_apart_from_an_error_in_the_application(tmp_path, monkeypatch, reference_run):
    monkeypatch.setenv("MODEL_API_KEY", "sk-test-not-a-real-key")

    def create(**request):
        raise TimeoutError("no answer for the key sk-test-not-a-real-key")

    provider = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))

    def make_client(c):
        if c["id"] == "thursday_10_yes":
            return MeteredClient(provider)
        return ScriptedClient(flatten(REFERENCE[c["id"]]["solution"]))

    run_dir = run_suite(
        [case("thursday_10_yes"), case("booking_tool_fails")], make_client,
        repeats=1, run_dir=tmp_path / "failed", model="some-model", base_url_host="example.test",
    )

    record = json.loads((run_dir / "thursday_10_yes" / "1.json").read_text())
    # the key is taken out of the text: a run folder may be published
    assert record["error"] == "model call failed: TimeoutError: no answer for the key [MODEL_API_KEY]"
    assert record["model_call_failed"] is True
    # booking_tool_fails ends in an error of the application, and that is not a failed model call
    assert json.loads((run_dir / "booking_tool_fails" / "1.json").read_text())["model_call_failed"] is False

    report = build_report(run_dir)
    assert "ended because the model call itself failed: 1." in report
    assert "sk-test-not-a-real-key" not in report
    assert "model call itself failed" not in build_report(reference_run)


def test_the_runner_does_not_write_over_a_run_that_exists(tmp_path, capsys):
    assert run_main(["--reference", "--runs-dir", str(tmp_path)]) == 0
    capsys.readouterr()

    with pytest.raises(SystemExit):
        run_main(["--reference", "--runs-dir", str(tmp_path)])
    assert "A run folder is evidence" in capsys.readouterr().err


def test_the_no_tools_run_plays_every_case_with_an_agent_that_never_calls_a_tool(tmp_path, capsys):
    run_main(["--no-tools", "--name", "floor", "--runs-dir", str(tmp_path)])

    traces = [json.loads(path.read_text(encoding="utf-8")) for path in (tmp_path / "floor").rglob("*.trace.json")]
    names = {step["name"] for trace in traces for step in trace["steps"]}
    assert len(traces) == len(CASES) and names == {"user_message", "agent_reply"}
    assert json.loads((tmp_path / "floor" / "run.json").read_text(encoding="utf-8"))["scripted"] is True


def test_a_model_run_without_its_settings_stops_before_any_call(monkeypatch, tmp_path, capsys):
    for name in ("MODEL_BASE_URL", "MODEL_API_KEY", "MODEL_NAME"):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(SystemExit):
        run_main(["--runs-dir", str(tmp_path)])
    assert "MODEL_BASE_URL is not set" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_the_metered_client_counts_calls_and_tokens():
    reply = SimpleNamespace(usage=SimpleNamespace(prompt_tokens=120, completion_tokens=30))
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **request: reply)))
    metered = MeteredClient(model)

    metered.chat.completions.create(model="m", messages=[], tools=[])
    metered.chat.completions.create(model="m", messages=[], tools=[])

    assert (metered.calls, metered.prompt_tokens, metered.completion_tokens) == (2, 240, 60)


def test_cost_is_tokens_times_the_price_given(tmp_path):
    reply_for = iter([book(THURSDAY_10), say(), {"tool": "confirm_appointment"}, say()])

    def create(**request):
        action = next(reply_for)
        response = ScriptedClient([action]).create()
        response.usage = SimpleNamespace(prompt_tokens=1000, completion_tokens=100)
        return response

    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    run_dir = run_suite(
        [case("thursday_10_yes")], lambda c: MeteredClient(model),
        repeats=1, run_dir=tmp_path / "priced", model="some-model", base_url_host="example.test",
    )

    # four calls: 4000 prompt tokens at $2 and 400 completion tokens at $10 per million
    assert "$0.0120 for the whole run" in build_report(run_dir, price_in=2, price_out=10)


@pytest.mark.parametrize("successes, total, low, high", [
    (0, 9, 0.000, 0.299),
    (9, 9, 0.701, 1.000),
    (5, 10, 0.237, 0.763),
    (0, 0, 0.000, 1.000),
])
def test_the_wilson_interval(successes, total, low, high):
    assert wilson(successes, total) == pytest.approx((low, high), abs=0.001)
