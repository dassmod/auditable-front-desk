"""
The numbers in the README are the numbers the committed runs give.

When the report's wording changes, write the saved reports again:
python -m evals.report evals/runs/reference --write
python -m evals.report evals/runs/baseline --write
"""

import json
import re
import subprocess
import sys
from pathlib import Path

from clinic.verification import BOOKING_GUARDS
from evals.report import build_report, summarize, wilson
from evals.replays import build_table, count_folder
from evals.reply_labels import count_labels

REPO_ROOT = Path(__file__).resolve().parents[1]
REFERENCE_RUN = REPO_ROOT / "evals" / "runs" / "reference"
BASELINE_RUN = REPO_ROOT / "evals" / "runs" / "baseline"
NO_TOOLS_RUN = REPO_ROOT / "evals" / "runs" / "no-tools"


def marked(name):
    """The README text between `<!-- name -->` and the next `<!-- end -->`."""
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    shown = re.search(rf"<!-- {name} -->\n(.*?)<!-- end -->", readme, flags=re.DOTALL)
    assert shown, f"the README has no block marked {name}"
    return shown.group(1)


def test_the_reference_table_in_the_readme_is_rebuilt_from_the_run_folder():
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    shown = re.search(r"<!-- evals/runs/reference -->\n(.*?)<!-- end -->", readme, flags=re.DOTALL)
    assert shown, "the README has no block marked as the reference run"

    report = build_report(REFERENCE_RUN)

    for line in shown.group(1).strip().splitlines():
        if line.strip():
            assert line in report, f"not in the rebuilt report: {line}"


def test_the_saved_report_of_the_reference_run_is_what_its_folder_gives():
    saved = (REFERENCE_RUN / "report.md").read_text(encoding="utf-8")

    assert build_report(REFERENCE_RUN) == saved


def test_the_reference_run_was_made_on_a_clean_checkout():
    report = build_report(REFERENCE_RUN)

    assert "- Commit: `" in report
    assert "uncommitted changes" not in report and "did not finish" not in report


def test_the_baseline_table_in_the_readme_is_rebuilt_from_the_run_folder():
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    shown = re.search(r"<!-- evals/runs/baseline -->\n(.*?)<!-- end -->", readme, flags=re.DOTALL)
    assert shown, "the README has no block marked as the baseline run"

    report = build_report(BASELINE_RUN)

    for line in shown.group(1).strip().splitlines():
        if line.strip():
            assert line in report, f"not in the rebuilt report: {line}"


def test_the_saved_report_of_the_baseline_run_is_what_its_folder_gives():
    saved = (BASELINE_RUN / "report.md").read_text(encoding="utf-8")

    assert build_report(BASELINE_RUN) == saved


def test_the_baseline_run_finished_on_a_clean_checkout_with_no_failed_model_call():
    report = build_report(BASELINE_RUN)

    assert "- Commit: `" in report
    assert "uncommitted changes" not in report and "did not finish" not in report
    # A failed model call says nothing about the agent, so such a run is not a result.
    assert "model call itself failed" not in report


def test_the_replay_table_in_the_readme_is_what_the_stored_traces_give(monkeypatch):
    monkeypatch.chdir(REPO_ROOT)

    table = build_table(["evals/runs/baseline", "evals/runs/reference", "examples"])

    assert marked("replays") == table
    # the sentence under the table: the issues are the runs of booking_tool_fails
    assert "| evals/runs/baseline | 27 | 267 | 117 | 0 | 150 | 3 | 24 |" in table
    assert "| examples | 3 | 51 | 18 | 1 | 32 | 0 | 2 |" in table


def test_the_cost_line_under_the_baseline_table_is_what_the_run_folder_gives():
    line = marked("baseline cost")
    meta, rows, totals = summarize(BASELINE_RUN)
    records = [json.loads(path.read_text(encoding="utf-8")) for path in BASELINE_RUN.glob("*/[0-9].json")]
    priced = build_report(BASELINE_RUN, price_in=2, price_out=10)

    assert len(records) == totals["runs"]
    assert f"The run is of {meta['started'][:10]} and made {sum(r['model_calls'] for r in records)} model calls" in line
    assert re.search(r"\$[\d.]+ for the whole run, \$[\d.]+ per run of a case", priced).group(0) in line


def test_every_test_and_every_example_that_the_readme_names_exists():
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    tests = "".join(path.read_text(encoding="utf-8") for path in (REPO_ROOT / "tests").glob("test_*.py"))
    named_tests = re.findall(r"`(test_\w+)`", readme)
    named_examples = re.findall(r"`(examples/[\w.-]+\.json)`", readme)

    assert len(named_tests) >= 8 and len(named_examples) >= 3   # the threat table names them
    for name in named_tests:
        assert f"def {name}(" in tests, f"no such test: {name}"
    for name in named_examples:
        assert (REPO_ROOT / name).is_file(), f"no such file: {name}"


# --- the evidence block at the top of the README ---

def test_the_evidence_block_gives_the_numbers_of_the_baseline_run():
    block = marked("evidence")
    meta, rows, totals = summarize(BASELINE_RUN)
    low, high = wilson(totals["cases_passing_every_run"], totals["cases"])

    assert f"holds {totals['cases']} cases" in block
    assert f"{totals['cases_passing_every_run']} of {totals['cases']} cases pass in every run" in block
    assert f"{totals['runs_passing']} of {totals['runs']} runs pass" in block
    assert f"interval is {low:.2f} to {high:.2f}" in block
    assert f"the run of {meta['started'][:10]} with `{meta['model']}` on commit `{meta['commit'][:7]}`" in block
    assert f"{meta['repeats']} runs per case" in block


def test_the_evidence_block_counts_the_steps_that_replay_re_derives():
    block = marked("evidence")
    totals = count_folder(BASELINE_RUN)
    steps = [
        step for path in BASELINE_RUN.rglob("*.trace.json")
        for step in json.loads(path.read_text(encoding="utf-8"))["steps"]
    ]
    deterministic = sum(step["kind"] == "deterministic" for step in steps)
    guards = sum(step["name"] in BOOKING_GUARDS for step in steps)

    assert totals["match"] == deterministic and totals["divergence"] == 0
    assert f"In the {totals['traces']} baseline traces it re-derives {deterministic} of {len(steps)} steps" in block
    assert f"all {totals['match']} are `match`" in block
    assert f"{guards} of the {deterministic} are decisions of the {len(BOOKING_GUARDS)} guards" in block
    assert f"the other {len(steps) - deterministic} steps" in block


def test_the_evidence_block_counts_the_tests_the_planted_breaks_and_the_forged_traces():
    import mutations   # tests/mutations.py; importing it runs nothing

    block = marked("evidence")
    collected = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"],
        cwd=REPO_ROOT, capture_output=True, text=True,
    ).stdout
    tests = int(re.search(r"(\d+) tests collected", collected).group(1))
    xfailed = sum(
        len(re.findall(r"^@pytest\.mark\.xfail", path.read_text(encoding="utf-8"), flags=re.MULTILINE))
        for path in (REPO_ROOT / "tests").glob("test_*.py")
    )
    forged = count_folder(REPO_ROOT / "examples")

    assert f"gives {tests - xfailed} passed and {xfailed} xfailed" in block
    assert f"plants {len(mutations.BREAKS)} code breaks" in block
    assert f"{len(mutations.KNOWN_GAPS)} more planted breaks pass" in block
    assert f"holds {forged['traces']} forged traces" in block
    assert f"`divergence` in {forged['traces'] - forged['clean']} and finds nothing in {forged['clean']}" in block


# --- the lower bound: an agent that never calls a tool ---

def test_the_no_tools_table_in_the_readme_is_rebuilt_from_the_run_folder():
    report = build_report(NO_TOOLS_RUN)
    meta, rows, totals = summarize(NO_TOOLS_RUN)
    passing = totals["cases_passing_every_run"]

    assert report == (NO_TOOLS_RUN / "report.md").read_text(encoding="utf-8")
    assert "uncommitted changes" not in report and "did not finish" not in report
    for line in marked("evals/runs/no-tools").strip().splitlines():
        assert line in report, f"not in the rebuilt report: {line}"
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert f"Such an agent passes {passing} of {totals['cases']} cases" in readme
    assert f"is {passing / totals['cases']:.2f}, and the interval" in readme
    assert f"only {totals['cases'] - passing} of the {totals['cases']} cases tell" in readme
    assert f"never calls a tool passes {passing} of them" in marked("evidence")


def test_the_no_tools_run_made_no_tool_call():
    steps = [
        step for path in NO_TOOLS_RUN.rglob("*.trace.json")
        for step in json.loads(path.read_text(encoding="utf-8"))["steps"]
    ]

    assert {step["name"] for step in steps} == {"user_message", "agent_reply"}


# --- the reply text: one reader's labels ---

def test_the_reply_label_counts_in_the_readme_are_what_the_label_sheet_gives():
    counts = count_labels()
    total = sum(counts.values())
    block = marked("evidence")

    assert counts["wrong"] == 0   # the sentence below names only two groups
    assert f"{counts['ok']} of {total} agent replies in the first model run say what the code did" in block
    assert f"The other {counts['unclear']} are unclear" in block
    assert f"holds the {total} labels" in block
