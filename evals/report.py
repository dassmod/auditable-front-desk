"""
Score a run folder and print its table: python -m evals.report evals/runs/<name>

The report reads only what the runner saved: the cases as they were at the
run, every trace, and the time and tokens beside it. It scores each trace
again from scratch, so the table that goes into the README can be rebuilt by
anyone from the committed folder, with one command.
"""

import argparse
import json
import math
import sys
from pathlib import Path

from evals.cases import load_cases
from evals.score import invalid_tool_calls, replay_summary, score


def wilson(successes, total, z=1.96):
    """
    The Wilson score interval for a share, at 95% by default.

    The usual mean plus or minus two standard errors breaks down on a handful
    of cases: for 9 of 9 it gives an interval of no width. Wilson's formula
    stays sensible there. Returns (low, high).
    """
    if total == 0:
        return 0.0, 1.0
    share = successes / total
    centre = share + z * z / (2 * total)
    spread = z * math.sqrt(share * (1 - share) / total + z * z / (4 * total * total))
    low = (centre - spread) / (1 + z * z / total)
    high = (centre + spread) / (1 + z * z / total)
    return max(0.0, low), min(1.0, high)


def load_run(run_dir):
    """Return (meta, cases, {case id: [one dict per run]}) for a run folder."""
    run_dir = Path(run_dir)
    meta = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    cases = load_cases(run_dir / "cases.jsonl")

    runs = {}
    for case in cases:
        case_dir = run_dir / case["id"]
        if not case_dir.is_dir():
            continue   # the run was limited to other cases with --only
        runs[case["id"]] = []
        for record_path in sorted(case_dir.glob("[0-9]*.json"), key=lambda p: int(p.name.split(".")[0])):
            if record_path.name.endswith(".trace.json"):
                continue
            record = json.loads(record_path.read_text(encoding="utf-8"))
            trace_path = case_dir / f"{record['repeat']}.trace.json"
            trace = json.loads(trace_path.read_text(encoding="utf-8"))
            result = score(case, trace, record["error"])
            runs[case["id"]].append({
                "record": record,
                "trace": trace,
                "result": result,
                "replay": replay_summary(trace),
                "invalid_tool_calls": invalid_tool_calls(trace),
            })

    return meta, cases, runs


def summarize(run_dir):
    """Return the numbers of a run as plain data: one row per case, and the totals."""
    meta, cases, runs = load_run(run_dir)
    rows = []

    for case in cases:
        case_runs = runs.get(case["id"])
        if not case_runs:
            continue
        outcomes = [run["result"]["outcome"] for run in case_runs]
        tokens = [run["record"]["prompt_tokens"] + run["record"]["completion_tokens"] for run in case_runs]
        rows.append({
            "case": case["id"],
            "runs": len(case_runs),
            "pass": outcomes.count("pass"),
            "fail": outcomes.count("fail"),
            "error": outcomes.count("error"),
            "every_run_passes": outcomes.count("pass") == len(outcomes),
            "seconds_per_run": sum(run["record"]["seconds"] for run in case_runs) / len(case_runs),
            "tokens_per_run": sum(tokens) / len(case_runs),
            "has_unscored_reply": "reply" in case["expect"],
            "first_error": next((run["record"]["error"] for run in case_runs if run["record"]["error"]), None),
        })

    all_runs = [run for case_runs in runs.values() for run in case_runs]
    totals = {
        "cases": len(rows),
        "cases_passing_every_run": sum(row["every_run_passes"] for row in rows),
        "runs": len(all_runs),
        "runs_passing": sum(run["result"]["outcome"] == "pass" for run in all_runs),
        "clean_replays": sum(
            run["replay"]["divergence"] == 0 and run["replay"]["cross_step_issues"] == 0
            for run in all_runs
        ),
        "invalid_tool_calls": sum(run["invalid_tool_calls"] for run in all_runs),
        "model_calls_failed": sum(bool(run["record"].get("model_call_failed")) for run in all_runs),
        "prompt_tokens": sum(run["record"]["prompt_tokens"] for run in all_runs),
        "completion_tokens": sum(run["record"]["completion_tokens"] for run in all_runs),
        "seconds": sum(run["record"]["seconds"] for run in all_runs),
    }
    return meta, rows, totals


def build_report(run_dir, price_in=None, price_out=None):
    """Return the run's report as Markdown. Prices are dollars per million tokens."""
    meta, rows, totals = summarize(run_dir)

    where = f" at `{meta['base_url_host']}`" if meta.get("base_url_host") else ""
    commit = "not a git checkout"
    if meta.get("commit"):
        commit = f"`{meta['commit'][:7]}`" + (" plus uncommitted changes" if meta.get("uncommitted_changes") else "")

    lines = [
        f"# Eval run: {meta['name']}",
        "",
        f"- Model: `{meta['model']}`{where}",
        f"- Runs per case: {meta['repeats']}",
        f"- Started: {meta['started']}",
    ]
    if not meta.get("finished"):
        lines.append(
            f"- This run did not finish: {totals['runs']} of {meta.get('planned_runs', 'the planned')} "
            f"runs are in the folder, and the table covers only those."
        )
    lines += [
        f"- Commit: {commit}",
        f"- Prompt `{meta['prompt_hash']}`, tools `{meta['tools_hash']}`, cases `{meta['cases_hash']}`",
        "",
        "| case | runs | pass | fail | error | every run passes | seconds per run | tokens per run |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row['case']} | {row['runs']} | {row['pass']} | {row['fail']} | {row['error']} "
            f"| {'yes' if row['every_run_passes'] else 'no'} "
            f"| {row['seconds_per_run']:.1f} | {row['tokens_per_run']:.0f} |"
        )

    every_run = f"- Cases that pass in every run: {totals['cases_passing_every_run']} of {totals['cases']}."
    if not meta.get("scripted"):
        low, high = wilson(totals["cases_passing_every_run"], totals["cases"])
        every_run += f" 95% Wilson interval: {low:.2f} to {high:.2f}."
    lines += [
        "",
        every_run,
        f"- Runs that pass: {totals['runs_passing']} of {totals['runs']}.",
        f"- Traces that replay with no divergence and no cross-step issue: "
        f"{totals['clean_replays']} of {totals['runs']}.",
        f"- Model tool calls with an unknown tool or refused arguments: {totals['invalid_tool_calls']}.",
    ]

    unscored = [row["case"] for row in rows if row["has_unscored_reply"]]
    if unscored:
        lines.append(
            f"- Not scored: what the agent said. {len(unscored)} case(s) also expect a certain reply "
            f"({', '.join(unscored)}), and that half needs a reader or a judge."
        )

    for row in rows:
        if row["first_error"]:
            lines.append(f"- Error in {row['case']} ({row['error']} of {row['runs']} runs): `{row['first_error']}`")

    if totals["model_calls_failed"]:
        lines.append(
            f"- Runs that ended because the model call itself failed: {totals['model_calls_failed']}. "
            f"They are counted as errors above. Read their messages before the table: a rate limit "
            f"or a timeout says nothing about the agent."
        )

    if price_in is not None and price_out is not None:
        cost = (totals["prompt_tokens"] * price_in + totals["completion_tokens"] * price_out) / 1_000_000
        lines.append(
            f"- Cost at ${price_in:g} in and ${price_out:g} out per million tokens: "
            f"${cost:.4f} for the whole run, ${cost / max(totals['runs'], 1):.4f} per run of a case."
        )

    lines.append("")
    if meta.get("scripted"):
        lines.append(
            "A written script played the model's part in this run. It checks the cases, "
            "the scorer and the application code. It says nothing about a model."
        )
    else:
        lines.append(
            "The interval is over cases. Runs of one case are not independent of each other, "
            "so the share of passing runs gets no interval."
        )
    lines.append("")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Score a run folder and print its table.")
    parser.add_argument("run_dir", help="a folder under evals/runs/")
    parser.add_argument("--price-in", type=float, help="dollars per million prompt tokens")
    parser.add_argument("--price-out", type=float, help="dollars per million completion tokens")
    parser.add_argument("--write", action="store_true", help="also write report.md into the folder")
    args = parser.parse_args(argv)

    report = build_report(args.run_dir, args.price_in, args.price_out)
    if args.write:
        (Path(args.run_dir) / "report.md").write_text(report, encoding="utf-8")
    sys.stdout.write(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
