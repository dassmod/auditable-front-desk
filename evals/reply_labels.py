"""
Count one reader's labels for the reply text of the baseline run.

python -m evals.reply_labels
"""

import csv
from collections import Counter
from pathlib import Path

LABELS = Path(__file__).resolve().parent / "labels" / "baseline-replies.csv"
KNOWN_LABELS = ("ok", "wrong", "unclear")


def count_labels(path=LABELS):
    """How many replies carry each label."""
    with open(path, encoding="utf-8", newline="") as sheet:
        counts = Counter(row["label"] for row in csv.DictReader(sheet))
    unknown = set(counts) - set(KNOWN_LABELS)
    if unknown:
        raise ValueError(f"labels outside {KNOWN_LABELS}: {sorted(unknown)}")
    return counts


def summary(path=LABELS):
    counts = count_labels(path)
    total = sum(counts.values())
    lines = [f"Replies labelled by one reader: {total}."]
    lines += [f"- {label}: {counts[label]} of {total}." for label in KNOWN_LABELS]
    return "\n".join(lines)


if __name__ == "__main__":
    print(summary())
