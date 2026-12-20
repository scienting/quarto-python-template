"""Unit tests for site_kit.data and the bundled sample dataset."""

from __future__ import annotations

from pathlib import Path

import pytest

from site_kit import (
    MetricRow,
    format_summary_table,
    load_metrics,
    summarize_by_group,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_CSV = REPO_ROOT / "data" / "sample_metrics.csv"


def test_load_sample_metrics_dataset() -> None:
    rows = load_metrics(SAMPLE_CSV)
    assert len(rows) == 8
    assert {row.group for row in rows} == {"baseline", "optimized"}
    assert all(row.samples > 0 for row in rows)
    assert all(row.score > 0 for row in rows)
    assert all(row.latency_ms > 0 for row in rows)


def test_summarize_by_group_computes_means_and_totals() -> None:
    rows = [
        MetricRow("2026-01", "b", 10, 80.0, 20.0),
        MetricRow("2026-02", "b", 30, 90.0, 40.0),
        MetricRow("2026-01", "a", 50, 70.0, 10.0),
    ]
    summaries = summarize_by_group(rows)
    assert [item.group for item in summaries] == ["a", "b"]

    summary_a, summary_b = summaries
    assert summary_a.count == 1
    assert summary_a.total_samples == 50
    assert summary_a.mean_score == pytest.approx(70.0)
    assert summary_a.mean_latency_ms == pytest.approx(10.0)

    assert summary_b.count == 2
    assert summary_b.total_samples == 40
    assert summary_b.mean_score == pytest.approx(85.0)
    assert summary_b.mean_latency_ms == pytest.approx(30.0)


def test_format_summary_table_contains_expected_values() -> None:
    summaries = summarize_by_group(load_metrics(SAMPLE_CSV))
    table = format_summary_table(summaries)
    assert "Group" in table
    assert "baseline" in table
    assert "optimized" in table
    assert "545" in table


def test_load_metrics_rejects_missing_columns(tmp_path: Path) -> None:
    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_text("month,group\n2026-01,baseline\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing required columns"):
        load_metrics(bad_csv)


def test_load_metrics_rejects_empty_dataset(tmp_path: Path) -> None:
    empty_csv = tmp_path / "empty.csv"
    empty_csv.write_text(
        "month,group,samples,score,latency_ms\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="contains no data rows"):
        load_metrics(empty_csv)
