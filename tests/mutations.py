"""
Break the code on purpose and see which test notices.

    python tests/mutations.py

A passing test proves little unless it can fail. Each entry in BREAKS is one
small wrong change to the code. The script applies them one at a time to a
scratch copy of the repository, runs the tests on that copy, and prints the
first test that failed. A break that leaves every test green is a hole in the
tests, and the script exits with an error.

KNOWN_GAPS holds breaks in what no test reaches: what the model is sent and
the Gradio page. Those pass, as expected. The script lists them so that you
can run the limits of the tests and see them, and not only read about them.

Run it with requirements-dev.txt installed, so that the API tests take part.
The script touches nothing in the working tree.
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

GUARDS = "clinic/guards.py"
SESSION = "clinic/session.py"
TURN = "clinic/turn.py"
TRACE = "clinic/trace.py"
PARSER = "clinic/parser.py"
TOOLS = "clinic/tools.py"
VERIFICATION = "clinic/verification.py"
API = "api.py"
UI = "ui.py"
CASES = "evals/cases.py"
SCORE = "evals/score.py"
RUN = "evals/run.py"
REPORT = "evals/report.py"

# Each entry: what the break does, the file, the text to find (exactly once),
# and what to put in its place.
BREAKS = [
    # --- the guards ---
    ("call a taken slot free", GUARDS,
     "    if start not in booked:", "    if True:"),
    ("open the clinic at the weekend", GUARDS,
     "    day_ok = start_time.weekday() in OPEN_DAYS", "    day_ok = True"),
    ("let a slot start before opening time", GUARDS,
     '    starts_ok = start_time.strftime("%H:%M") >= OPEN_TIME', "    starts_ok = True"),
    ("let a slot end after closing time", GUARDS,
     '    end_ok = end_time.strftime("%H:%M") <= CLOSE_TIME', "    end_ok = True"),
    ("let a slot run past midnight", GUARDS,
     "    same_day = end_time.date() == start_time.date()", "    same_day = True"),
    ("allow a slot that starts exactly now", GUARDS,
     "    if datetime.fromisoformat(start) > datetime.fromisoformat(now):",
     "    if datetime.fromisoformat(start) >= datetime.fromisoformat(now):"),
    ("list booked slots as free", TOOLS,
     '        if is_free == "allow" and is_open == "allow":', '        if is_open == "allow":'),

    # --- the pending proposal ---
    ("accept a confirmation in the turn that made the proposal", SESSION,
     "    if pending_start is not None and pending_start == pending_at_turn_start:",
     "    if pending_start is not None:"),
    ("never clear a proposal that was resolved", SESSION,
     '        return None\n    return pending_start', '        return pending_start\n    return pending_start'),
    ("give every session the same calendar", SESSION,
     "    return list(BOOKED)", "    return BOOKED"),

    # --- one turn ---
    ("book on the proposal, before any confirmation", TURN,
     "                    session.pending_start = after\n                    result = (",
     "                    session.pending_start = after\n                    session.booked.append(start)\n"
     "                    result = ("),
    ("book although the opening-hours guard denied", TURN,
     '                        is_free == "allow"\n                        and is_open == "allow"\n',
     '                        is_free == "allow"\n'),
    ("book the slot twice", TURN,
     "                        session.booked.append(start)\n",
     "                        session.booked.append(start)\n                        session.booked.append(start)\n"),
    ("answer ok to a tool the application does not have", TURN,
     '                result = f"refused: unsupported tool {tool_call.function.name}"', '                result = "ok"'),
    ("record the live calendar, not a copy of it", TRACE,
     '            "inputs": json.loads(json.dumps(inputs)),', '            "inputs": inputs,'),

    # --- the parsers ---
    ("let a weekday mean today", PARSER,
     "    if ahead == 0:\n        ahead = 7\n", ""),
    ("call arguments with no start ok", PARSER,
     '    except KeyError:\n        return "missing_start"', '    except KeyError:\n        return "ok"'),

    # --- the verifier ---
    ("overlook a guard missing from a confirmation", VERIFICATION,
     '            issues.append(f"missing {name}")', "            pass"),
    ("never call the pending chain inconsistent", VERIFICATION,
     '            "status": "inconsistent" if issues else "match",', '            "status": "match",'),
    ("overlook a booking that follows a denied guard", VERIFICATION,
     '        issues.append("booking effect exists although not all guards allowed")', "        pass"),

    # --- the API ---
    ("do not save the trace when a turn fails", API,
     "    try:\n        reply = run_turn(session, body.text)\n    finally:\n        save_trace(session)",
     "    reply = run_turn(session, body.text)\n    save_trace(session)"),
    ("answer 200 for a session that does not exist", API,
     '        raise HTTPException(status_code=404, detail="no such session")',
     '        raise HTTPException(status_code=200, detail="no such session")'),

    # --- the eval machinery ---
    ("load a case that lacks a key", CASES,
     "            raise ValueError(f\"{where}: missing {key!r}\")", "            pass"),
    ("load a case with a misspelled expectation", CASES,
     "            raise ValueError(f\"{where}: unknown expectation {key!r}\")", "            continue"),
    ("score booked at least once as booked exactly once", SCORE,
     '                    "status": "pass" if found == count else "fail",',
     '                    "status": "pass" if found >= count else "fail",'),
    ("pass nothing-is-booked whatever was booked", SCORE,
     '                "status": "pass" if not booked else "fail",', '                "status": "pass",'),
    ("skip the opening-hours check on the end calendar", SCORE,
     '            outside = [start for start in booked if within_opening_hours(start) != "allow"]',
     "            outside = []"),
    ("let the reply half decide the outcome", SCORE,
     '                "status": "n/a",', '                "status": "fail",'),
    ("score a run that raised as if it had not", SCORE,
     '    if error is not None:\n        outcome = "error"', '    if False:\n        outcome = "error"'),
    ("do not inject the fault a case asks for", RUN,
     '    if case.get("fault") == "confirm_effect_raises":', "    if False:"),
    ("write over a run folder that exists", RUN,
     "    if run_dir.exists():", "    if False:"),
    ("read the git state after the run's first file is written", RUN,
     "    commit, dirty = git_state()\n    run_dir.mkdir(parents=True)\n"
     '    shutil.copyfile(cases_path, run_dir / "cases.jsonl")\n',
     '    run_dir.mkdir(parents=True)\n    shutil.copyfile(cases_path, run_dir / "cases.jsonl")\n'
     "    commit, dirty = git_state()\n"),
    ("write run.json only when the run has finished", RUN,
     "    write_meta()\n\n    for case in cases:", "    for case in cases:"),
    ("count a failed model call as an error of the application", RUN,
     "        except ModelCallFailed as raised:\n            error = MODEL_CALL_FAILED + str(raised)\n"
     "            break\n", ""),
    ("leave the key in a saved error", RUN,
     '            if key:\n                text = text.replace(key, "[MODEL_API_KEY]")\n', ""),
    ("report a run that was stopped as finished", REPORT,
     '    if not meta.get("finished"):', "    if False:"),
    ("count a case as passing every run when one run passed", REPORT,
     '            "every_run_passes": outcomes.count("pass") == len(outcomes),',
     '            "every_run_passes": outcomes.count("pass") > 0,'),
    ("drop the correction term from the Wilson interval", REPORT,
     "    centre = share + z * z / (2 * total)", "    centre = share"),
]

# Breaks in what no test reaches. Expected to pass.
KNOWN_GAPS = [
    ("send the model no tools", TURN,
     "            tools=TOOLS\n", "            tools=[]\n",
     "no test calls a model, so what the model is sent goes unchecked"),
    ("tell the model the clinic is open every day", SESSION,
     "The clinic is open Monday to Friday,", "The clinic is open every day,",
     "the prompt is only checked by an eval run with a model"),
    ("point the chat page at another port", UI,
     'API = "http://127.0.0.1:8000"', 'API = "http://127.0.0.1:9999"',
     "the Gradio page has no tests"),
]


def skip_in_copy(folder: str, names: list[str]) -> set[str]:
    skip = {".venv", "venv", "__pycache__", ".pytest_cache", ".git", ".env", "traces"}
    return {name for name in names if name in skip}


def run_tests(repo: Path) -> tuple[bool, str]:
    """Run the tests in `repo`. Returns (all passed, the first failing test)."""
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider"],
        cwd=repo, capture_output=True, text=True,
    )
    for line in run.stdout.splitlines():
        if line.startswith(("FAILED", "ERROR")) and "::" in line:
            return False, line.split("::", 1)[1].split(" ")[0]
    if run.returncode != 0:
        return False, "the tests could not start"   # for example an import error
    return True, ""


def try_break(repo, what, file, old, new):
    """Apply one break, run the tests, put the file back. Returns (applied, passed, noticed by)."""
    path = repo / file
    original = path.read_text(encoding="utf-8")
    if original.count(old) != 1:
        return False, False, ""
    path.write_text(original.replace(old, new), encoding="utf-8")
    passed, noticed_by = run_tests(repo)
    path.write_text(original, encoding="utf-8")
    return True, passed, noticed_by


def main() -> int:
    with tempfile.TemporaryDirectory() as scratch:
        repo = Path(scratch) / "repo"
        shutil.copytree(REPO_ROOT, repo, ignore=skip_in_copy)

        passed, first_failure = run_tests(repo)
        if not passed:
            print(f"The tests fail before any change is made ({first_failure}). Fix that first.")
            return 1

        holes, stale = [], []

        print(f"{len(BREAKS)} breaks in code the tests cover\n")
        for what, file, old, new in BREAKS:
            applied, passed, noticed_by = try_break(repo, what, file, old, new)
            if not applied:
                stale.append(what)
                print(f"  not applied  {what}\n               the text to change is no longer in {file}")
            elif passed:
                holes.append(what)
                print(f"  MISSED       {what}")
            else:
                print(f"  caught       {what}\n               {noticed_by}")

        print(f"\n{len(KNOWN_GAPS)} breaks in what no test reaches\n")
        for what, file, old, new, why in KNOWN_GAPS:
            applied, passed, noticed_by = try_break(repo, what, file, old, new)
            if not applied:
                stale.append(what)
                print(f"  not applied  {what}\n               the text to change is no longer in {file}")
            elif passed:
                print(f"  passes       {what}\n               {why}")
            else:
                print(f"  now caught   {what}\n               {noticed_by}")

    print(f"\n{len(BREAKS) - len(holes) - len([w for w in stale if w in {b[0] for b in BREAKS}])} of {len(BREAKS)} breaks caught.")
    if holes:
        print("Not caught: " + "; ".join(holes))
    if stale:
        print("Not applied, the code has moved on: " + "; ".join(stale))
    return 1 if holes or stale else 0


if __name__ == "__main__":
    sys.exit(main())
