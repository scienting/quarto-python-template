"""Typed helpers for loading and summarizing tabular CSV metrics."""

from __future__ import annotations

import csv
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from statistics import mean

REQUIRED_COLUMNS = frozenset({"month", "group", "samples", "score", "latency_ms"})


@dataclass(frozen=True, slots=True)
class MetricRow:
    """One observation from a tabular metrics CSV file."""

    month: str
    group: str
    samples: int
    score: float
    latency_ms: float


@dataclass(frozen=True, slots=True)
class GroupSummary:
    """Aggregated summary statistics for one group."""

    group: str
    count: int
    total_samples: int
    mean_score: float
    mean_latency_ms: float


def load_metrics(path: Path) -> list[MetricRow]:
    """Load and validate metric rows from a UTF-8 CSV file."""
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = set(reader.fieldnames or ())
        missing = sorted(REQUIRED_COLUMNS - fieldnames)
        if missing:
            missing_list = ", ".join(missing)
            raise ValueError(f"{path} is missing required columns: {missing_list}")

        rows = [
            MetricRow(
                month=raw["month"].strip(),
                group=raw["group"].strip(),
                samples=int(raw["samples"]),
                score=float(raw["score"]),
                latency_ms=float(raw["latency_ms"]),
            )
            for raw in reader
        ]

    if not rows:
        raise ValueError(f"{path} contains no data rows")

    return rows


def summarize_by_group(rows: Sequence[MetricRow]) -> list[GroupSummary]:
    """Compute per-group sample totals and mean score/latency metrics."""
    grouped: dict[str, list[MetricRow]] = defaultdict(list)
    for row in rows:
        grouped[row.group].append(row)

    return [
        GroupSummary(
            group=group,
            count=len(group_rows),
            total_samples=sum(row.samples for row in group_rows),
            mean_score=mean(row.score for row in group_rows),
            mean_latency_ms=mean(row.latency_ms for row in group_rows),
        )
        for group, group_rows in sorted(grouped.items())
    ]


def format_summary_table(summaries: Sequence[GroupSummary]) -> str:
    """Format group summaries as an aligned plain-text table."""
    header = (
        f"{'Group':<12} {'Periods':>7} {'Samples':>8} {'Mean score':>11} {'Mean ms':>9}"
    )
    divider = "-" * len(header)
    lines = [header, divider]
    for item in summaries:
        lines.append(
            f"{item.group:<12} {item.count:>7} {item.total_samples:>8} "
            f"{item.mean_score:>11.1f} {item.mean_latency_ms:>9.1f}"
        )
    return "\n".join(lines)
