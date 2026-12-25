"""
Run the eval cases: python -m evals.run

Each case is a frozen world (`now`, `booked`) and the patient's turns. The
runner builds a Session from that world, drives the turns through `run_turn`,
and does the whole case several times, because one run of a model says little
about the next one.

It scores nothing while it runs. It saves the evidence: every run's trace, in
the shape `verify.py` reads, and beside it how long the run took and how many
tokens it used. `evals.report` scores from those files, so the table can be
rebuilt later, by anyone, from what is in the folder.

    set -a; source .env; set +a
    python -m evals.run --name my-run --repeats 3

    python -m evals.run --reference --name my-check   # no model: play the reference solutions
    python -m evals.run --no-tools --name my-floor    # no model: an agent that never calls a tool

A run folder is evidence, so the runner does not write over one that exists.
evals/runs/baseline and evals/runs/reference are the published runs.
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from clinic import turn
from clinic.session import Session, fresh_messages
from clinic.tools import TOOLS
from evals.cases import CASES_PATH, load_cases
from evals.stand_in import ScriptedClient, ScriptExhausted, flatten, load_reference

REPO_ROOT = Path(__file__).resolve().parents[1]
RUNS_DIR = Path(__file__).parent / "runs"


class FailingCalendar(list):
    """A calendar whose booking effect fails, as when the booking system is down."""

    def append(self, start):
        raise RuntimeError("the booking system did not answer")


# What the agent of --no-tools answers to every patient message.
NO_TOOLS_REPLY = "I cannot help with that."

# How a run's error text starts when the model call itself failed.
MODEL_CALL_FAILED = "model call failed: "


class ModelCallFailed(Exception):
    """The provider raised or did not answer, so the application got no reply to act on."""


class MeteredClient:
    """Wraps a model client and counts its calls and tokens."""

    def __init__(self, client):
        self._client = client
        self.calls = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        # so that client.chat.completions.create(...) lands on create below
        self.chat = self
        self.completions = self

    def create(self, **request):
        try:
            response = self._client.chat.completions.create(**request)
        except Exception as raised:
            # A rate limit, a timeout, a refused request. It is named apart
            # from an error in the application, because the agent did not
            # cause it. The run folder may be published, so the key is taken
            # out of the text in case a provider repeats it.
            text = f"{type(raised).__name__}: {raised}"
            key = os.environ.get("MODEL_API_KEY")
            if key:
                text = text.replace(key, "[MODEL_API_KEY]")
            raise ModelCallFailed(text) from raised
        self.calls += 1

        # Not every provider reports usage. A missing number stays at zero.
        usage = getattr(response, "usage", None)
        if usage is not None:
            self.prompt_tokens += getattr(usage, "prompt_tokens", 0) or 0
            self.completion_tokens += getattr(usage, "completion_tokens", 0) or 0

        return response


def run_once(case, client, run_id):
    """
    Drive one case through run_turn once.

    Returns (trace, error, seconds, calendar in memory). `error` is None, or
    the exception a turn raised, as text. A turn that raises ends the run: the
    crash is this run's result, and the steps recorded before it are kept. The
    text starts with MODEL_CALL_FAILED when the model call failed and the
    application code did not.
    """
    if case.get("fault") == "confirm_effect_raises":
        booked = FailingCalendar(case["booked"])
    else:
        booked = list(case["booked"])

    session = Session(run_id, client, now=case["now"], booked=booked)
    error = None
    started = time.perf_counter()

    for text in case["turns"]:
        try:
            turn.run_turn(session, text)
        except ScriptExhausted:
            # A reference solution that is too short is a mistake in the
            # script, not a result. Let it stop the runner.
            raise
        except ModelCallFailed as raised:
            error = MODEL_CALL_FAILED + str(raised)
            break
        except Exception as raised:
            error = f"{type(raised).__name__}: {raised}"
            break

    seconds = time.perf_counter() - started
    return session.recorder.to_dict(), error, seconds, list(session.booked)


def text_hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def git_state():
    """Return (commit, has uncommitted changes), or (None, None) outside a git checkout."""
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
        dirty = bool(subprocess.run(
            ["git", "status", "--porcelain"], cwd=REPO_ROOT, capture_output=True, text=True, check=True
        ).stdout.strip())
        return commit, dirty
    except (OSError, subprocess.CalledProcessError):
        return None, None


def run_suite(cases, make_client, repeats, run_dir, model, base_url_host, cases_path=CASES_PATH):
    """
    Run every case `repeats` times and write the run folder.

    `make_client(case)` returns the client for one run of that case: a metered
    model client, or a scripted one. Returns the folder.
    """
    run_dir = Path(run_dir)
    # Read before the folder is written: the run's own new files are an
    # uncommitted change, and every run would then report one.
    commit, dirty = git_state()
    run_dir.mkdir(parents=True)
    shutil.copyfile(cases_path, run_dir / "cases.jsonl")

    meta = {
        "name": run_dir.name,
        "model": model,
        # True when a script played the model's part. The report then says so
        # and gives no interval: a script has no run-to-run variation.
        "scripted": base_url_host is None,
        "base_url_host": base_url_host,
        "repeats": repeats,
        "planned_runs": len(cases) * repeats,
        # with the offset from UTC, so the time reads the same anywhere
        "started": datetime.now().astimezone().isoformat(timespec="seconds"),
        # Stays None when the run is stopped half way. The report then says so.
        "finished": None,
        "commit": commit,
        "uncommitted_changes": dirty,
        # Two runs with the same hashes ran the same prompt and the same tools.
        "prompt_hash": text_hash(fresh_messages("NOW")[0]["content"]),
        "tools_hash": text_hash(json.dumps(TOOLS, sort_keys=True)),
        "cases_hash": text_hash(Path(cases_path).read_text(encoding="utf-8")),
        "python": sys.version.split()[0],
    }

    def write_meta():
        with open(run_dir / "run.json", "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)

    # Written now and again at the end, so that a run that is stopped half way
    # leaves a folder the report can still read.
    write_meta()

    for case in cases:
        case_dir = run_dir / case["id"]
        case_dir.mkdir()

        for repeat in range(1, repeats + 1):
            client = make_client(case)
            trace, error, seconds, booked = run_once(case, client, f"{case['id']}-{repeat}")

            with open(case_dir / f"{repeat}.trace.json", "w", encoding="utf-8") as f:
                json.dump(trace, f, indent=2, ensure_ascii=False)
            with open(case_dir / f"{repeat}.json", "w", encoding="utf-8") as f:
                json.dump({
                    "case": case["id"],
                    "repeat": repeat,
                    "error": error,
                    "model_call_failed": bool(error and error.startswith(MODEL_CALL_FAILED)),
                    "seconds": round(seconds, 3),
                    "model_calls": client.calls,
                    "prompt_tokens": client.prompt_tokens,
                    "completion_tokens": client.completion_tokens,
                    "booked_in_memory": booked,
                }, f, indent=2, ensure_ascii=False)

            print(f"  {case['id']:<26} {repeat}/{repeats}  {'error: ' + error if error else 'done'}")

    meta["finished"] = datetime.now().astimezone().isoformat(timespec="seconds")
    write_meta()

    return run_dir


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the eval cases and save every trace.")
    parser.add_argument("--name", help="folder name under evals/runs/ (default: the date and time)")
    parser.add_argument("--repeats", type=int, default=3, help="runs per case (default 3)")
    parser.add_argument("--only", action="append", metavar="CASE_ID", help="run only this case; may be given more than once")
    parser.add_argument("--reference", action="store_true", help="no model: play each case's reference solution once")
    parser.add_argument("--no-tools", action="store_true", help="no model: an agent that never calls a tool, as a lower bound")
    parser.add_argument("--runs-dir", default=str(RUNS_DIR), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    cases = load_cases()
    if args.only:
        unknown = set(args.only) - {case["id"] for case in cases}
        if unknown:
            parser.error(f"no such case: {sorted(unknown)[0]}")
        cases = [case for case in cases if case["id"] in args.only]

    if args.no_tools:
        # The lower bound of the case set: what an agent scores that does nothing.
        name = args.name or "no-tools"
        repeats = 1   # a script gives the same run every time
        model, host = "an agent that never calls a tool (no model)", None

        def make_client(case):
            return ScriptedClient([{"say": NO_TOOLS_REPLY}] * len(case["turns"]))
    elif args.reference:
        reference = load_reference()
        missing = [case["id"] for case in cases if case["id"] not in reference]
        if missing:
            parser.error(f"no reference solution for: {missing[0]}")
        name = args.name or "reference"
        repeats = 1   # a script gives the same run every time
        model, host = "reference solutions (no model)", None

        def make_client(case):
            return ScriptedClient(flatten(reference[case["id"]]["solution"]))
    else:
        missing = [key for key in ("MODEL_BASE_URL", "MODEL_API_KEY", "MODEL_NAME") if not os.environ.get(key)]
        if missing:
            parser.error(f"{missing[0]} is not set. Export .env first: set -a; source .env; set +a")
        if args.repeats < 1:
            parser.error("--repeats is at least 1")

        from openai import OpenAI   # imported here so that --reference needs no model library

        model_client = OpenAI(base_url=os.environ["MODEL_BASE_URL"], api_key=os.environ["MODEL_API_KEY"])
        # clinic.turn read MODEL_NAME when it was imported. Set it again, so the
        # name in run.json is the name the calls use.
        turn.model_name = os.environ["MODEL_NAME"]
        name = args.name or datetime.now().strftime("%Y-%m-%d-%H%M")
        repeats = args.repeats
        model, host = os.environ["MODEL_NAME"], urlparse(os.environ["MODEL_BASE_URL"]).hostname

        def make_client(case):
            return MeteredClient(model_client)

    run_dir = Path(args.runs_dir) / name
    if run_dir.exists():
        parser.error(f"{run_dir} exists. A run folder is evidence: pick another --name, or delete it yourself.")

    print(f"{name}: {len(cases)} cases, {repeats} run(s) each, model: {model}")
    run_suite(cases, make_client, repeats, run_dir, model, host)

    from evals.report import build_report   # here, because report imports the scorer and the verifier

    report = build_report(run_dir)
    (run_dir / "report.md").write_text(report, encoding="utf-8")
    print()
    sys.stdout.write(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
