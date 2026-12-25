"""
The numbers in the README are the numbers the committed runs give.

When the report's wording changes, write the saved reports again:
python -m evals.report evals/runs/reference --write
python -m evals.report evals/runs/baseline --write
"""

import re
from pathlib import Path

from evals.report import build_report
from evals.replays import build_table

REPO_ROOT = Path(__file__).resolve().parents[1]
REFERENCE_RUN = REPO_ROOT / "evals" / "runs" / "reference"
BASELINE_RUN = REPO_ROOT / "evals" / "runs" / "baseline"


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
