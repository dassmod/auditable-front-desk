"""
Replay every stored trace of a folder and print one table row per folder:

    python -m evals.replays evals/runs/baseline evals/runs/reference examples

A trace is any JSON file under the folder that holds "steps". The row counts
the verdicts of `verify_trace`: one per step, and the cross-step checks. It
needs no model. A clean trace has no `divergence` and no cross-step issue,
and that says nothing about a forgery that replay cannot see.
"""

import json
import sys
from pathlib import Path

from evals.score import replay_summary

HEADER = (
    "| folder | traces | steps | `match` | `divergence` | could not check "
    "| cross-step issues | clean traces |\n"
    "| --- | --- | --- | --- | --- | --- | --- | --- |"
)


def count_folder(folder):
    """Return the totals for every trace under `folder`."""
    totals = {"traces": 0, "steps": 0, "match": 0, "divergence": 0, "cross_step_issues": 0, "clean": 0}
    for path in sorted(Path(folder).rglob("*.json")):
        trace = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(trace, dict) or "steps" not in trace:
            continue   # run.json and the records of time and tokens
        summary = replay_summary(trace)
        totals["traces"] += 1
        totals["steps"] += len(trace["steps"])
        for key in ("match", "divergence", "cross_step_issues"):
            totals[key] += summary[key]
        totals["clean"] += summary["divergence"] == 0 and summary["cross_step_issues"] == 0
    return totals


def build_table(folders):
    """Return the table as Markdown, one row per folder."""
    lines = [HEADER]
    for folder in folders:
        t = count_folder(folder)
        could_not_check = t["steps"] - t["match"] - t["divergence"]
        lines.append(
            f"| {folder} | {t['traces']} | {t['steps']} | {t['match']} | {t['divergence']} "
            f"| {could_not_check} | {t['cross_step_issues']} | {t['clean']} |"
        )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.stdout.write(build_table(sys.argv[1:]))
