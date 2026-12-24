"""
The numbers in the README are the numbers the committed run gives.

When the report's wording changes, write the saved report again:
python -m evals.report evals/runs/reference --write
"""

import re
from pathlib import Path

from evals.report import build_report

REPO_ROOT = Path(__file__).resolve().parents[1]
REFERENCE_RUN = REPO_ROOT / "evals" / "runs" / "reference"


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
