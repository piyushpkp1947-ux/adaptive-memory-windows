import json
from pathlib import Path

import pytest

from .summarize import summarize


def test_summary_keeps_failed_gate_explicit(tmp_path: Path) -> None:
    source = tmp_path / "runs.jsonl"
    rows = [
        {"arm": "static", "productive_utilization": 0.1, "p95_seconds": 1.0, "hit_rate": 0.2, "min_available_physical": 3_000, "adaptive_stats": None},
        {"arm": "adaptive", "productive_utilization": 0.3, "p95_seconds": 1.2, "hit_rate": 0.8, "min_available_physical": 3_000, "adaptive_stats": {"allocation_failures": 0, "refusals": 0}},
    ]
    source.write_text("\n".join(json.dumps(row) for row in rows))
    result = summarize(source)
    assert result["gates"]["utilization_gain_at_least_10_points"] is True
    assert result["gates"]["p95_degradation_below_5_percent"] is False
    assert result["claim_status"] == "not_yet_pass"
    assert result["arms"]["static"]["utilization_ci95_normal"]["mean"] == 0.1
    assert result["arms"]["static"]["peak_hot_payload_bytes_max"] is None
    assert result["gates"]["throughput_measurements_available"] is False
    assert result["gates"]["in_run_telemetry_available"] is False
    assert result["gates"]["paired_confidence_intervals_available"] is False


def test_summary_applies_throughput_gate(tmp_path: Path) -> None:
    source = tmp_path / "runs.jsonl"
    rows = [
        {"arm": "static", "productive_utilization": 0.1, "p95_seconds": 1.0, "hit_rate": 0.2, "throughput_ops_per_second": 100.0, "min_available_physical": 3_000, "adaptive_stats": None},
        {"arm": "adaptive", "productive_utilization": 0.3, "p95_seconds": 1.0, "hit_rate": 0.8, "throughput_ops_per_second": 94.0, "min_available_physical": 3_000, "adaptive_stats": {"allocation_failures": 0, "refusals": 0}},
    ]
    source.write_text("\n".join(json.dumps(row) for row in rows))
    result = summarize(source)
    assert result["gates"]["throughput_measurements_available"] is True
    assert result["gates"]["throughput_degradation_below_5_percent"] is False


def test_summary_reports_matched_deltas(tmp_path: Path) -> None:
    source = tmp_path / "runs.jsonl"
    rows = []
    for repetition in (1, 2):
        rows.extend(
            [
                {"arm": "static", "repetition": repetition, "productive_utilization": 0.1, "p95_seconds": 1.0, "hit_rate": 0.2, "throughput_ops_per_second": 100.0, "min_available_physical": 3_000, "adaptive_stats": None},
                {"arm": "adaptive", "repetition": repetition, "productive_utilization": 0.3, "p95_seconds": 1.0, "hit_rate": 0.8, "throughput_ops_per_second": 100.0, "min_available_physical": 3_000, "adaptive_stats": {"allocation_failures": 0, "refusals": 0}},
            ]
        )
    source.write_text("\n".join(json.dumps(row) for row in rows))
    result = summarize(source)
    assert result["paired"]["repetitions"] == 2
    assert result["paired"]["utilization_delta_ci95_normal"]["mean"] == pytest.approx(0.2)
    assert result["gates"]["paired_confidence_intervals_available"] is True
    assert result["gates"]["matched_repetitions_at_least_30"] is False


def test_summary_accepts_native_paging_validation(tmp_path: Path) -> None:
    source = tmp_path / "runs.jsonl"
    rows = [
        {"arm": "static", "productive_utilization": 0.1, "p95_seconds": 1.0, "hit_rate": 0.2, "min_available_physical": 3_000, "adaptive_stats": None},
        {"arm": "adaptive", "productive_utilization": 0.1, "p95_seconds": 1.0, "hit_rate": 0.2, "min_available_physical": 3_000, "adaptive_stats": {"allocation_failures": 0, "refusals": 0}},
    ]
    source.write_text("\n".join(json.dumps(row) for row in rows))
    result = summarize(source, native_paging_validated=True)
    assert result["gates"]["paging_counters_available"] is True
    assert result["native_paging_validated"] is True


def test_summary_reports_deferred_repetitions(tmp_path: Path) -> None:
    source = tmp_path / "runs.jsonl"
    rows = [
        {"arm": "static", "status": "completed", "productive_utilization": 0.1, "p95_seconds": 1.0, "hit_rate": 0.2, "min_available_physical": 3_000, "adaptive_stats": None},
        {"arm": "adaptive", "status": "deferred", "productive_utilization": 0.0, "p95_seconds": 1.0, "hit_rate": 0.0, "min_available_physical": 1_000, "adaptive_stats": {"allocation_failures": 0, "refusals": 1}},
        {"arm": "adaptive", "status": "completed", "productive_utilization": 0.2, "p95_seconds": 1.0, "hit_rate": 0.5, "min_available_physical": 3_000, "adaptive_stats": {"allocation_failures": 0, "refusals": 0}},
    ]
    source.write_text("\n".join(json.dumps(row) for row in rows))
    result = summarize(source)
    assert result["arms"]["adaptive"]["deferred_repetitions"] == 1
    assert result["arms"]["adaptive"]["deferral_rate"] == pytest.approx(0.5)
