"""Aggregate repeated memory-arm JSONL without changing acceptance thresholds."""

from __future__ import annotations

import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path


def _ci95(values: list[float]) -> dict[str, float | None]:
    mean = statistics.mean(values)
    if len(values) < 2:
        return {"mean": mean, "low": None, "high": None}
    half = 1.96 * statistics.stdev(values) / (len(values) ** 0.5)
    return {"mean": mean, "low": mean - half, "high": mean + half}


def _paired_metrics(
    adaptive_rows: list[dict[str, object]], baseline_rows: list[dict[str, object]]
) -> dict[str, object]:
    """Return per-repetition deltas for the predeclared adaptive/static pair."""
    if not all("repetition" in row for row in (*adaptive_rows, *baseline_rows)):
        return {
            "repetitions": 0,
            "utilization_delta_ci95_normal": None,
            "p95_latency_ms_delta_ci95_normal": None,
            "throughput_delta_ci95_normal": None,
        }
    adaptive_by_rep = {int(row["repetition"]): row for row in adaptive_rows}
    baseline_by_rep = {int(row["repetition"]): row for row in baseline_rows}
    repetitions = sorted(adaptive_by_rep.keys() & baseline_by_rep.keys())
    util = [
        float(adaptive_by_rep[rep]["productive_utilization"])
        - float(baseline_by_rep[rep]["productive_utilization"])
        for rep in repetitions
    ]
    latency_ms = [
        (float(adaptive_by_rep[rep]["p95_seconds"]) - float(baseline_by_rep[rep]["p95_seconds"])) * 1000
        for rep in repetitions
    ]
    throughput = [
        float(adaptive_by_rep[rep]["throughput_ops_per_second"])
        - float(baseline_by_rep[rep]["throughput_ops_per_second"])
        for rep in repetitions
        if adaptive_by_rep[rep].get("throughput_ops_per_second") is not None
        and baseline_by_rep[rep].get("throughput_ops_per_second") is not None
    ]
    return {
        "repetitions": len(repetitions),
        "utilization_delta_ci95_normal": _ci95(util) if util else None,
        "p95_latency_ms_delta_ci95_normal": _ci95(latency_ms) if latency_ms else None,
        "throughput_delta_ci95_normal": _ci95(throughput) if throughput else None,
    }


def summarize(source: Path, native_paging_validated: bool = False) -> dict[str, object]:
    groups: dict[str, list[dict[str, object]]] = defaultdict(list)
    for line in source.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            groups[str(row["arm"])].append(row)

    arms: dict[str, object] = {}
    for arm, rows in groups.items():
        p95 = [float(row["p95_seconds"]) for row in rows]
        util = [float(row["productive_utilization"]) for row in rows]
        throughput_values = [
            float(row["throughput_ops_per_second"])
            for row in rows
            if row.get("throughput_ops_per_second") is not None
        ]
        peak_values = {
            name: [
                int(row.get(name, (row.get("adaptive_stats") or {}).get(name, 0)))
                for row in rows
                if row.get(name) is not None or row.get("adaptive_stats") is not None
            ]
            for name in (
                "peak_hot_payload_bytes",
                "peak_warm_payload_bytes",
                "peak_cold_payload_bytes",
            )
        }
        sampled_min = [
            int(row["telemetry_summary"]["min_available_physical"])
            for row in rows
            if (row.get("telemetry_summary") or {}).get("min_available_physical") is not None
        ]
        sampled_peak_working = [
            int(row["telemetry_summary"]["peak_process_working_set"])
            for row in rows
            if (row.get("telemetry_summary") or {}).get("peak_process_working_set") is not None
        ]
        arms[arm] = {
            "repetitions": len(rows),
            "deferred_repetitions": sum(1 for row in rows if row.get("status") == "deferred"),
            "deferral_rate": sum(1 for row in rows if row.get("status") == "deferred") / len(rows),
            "utilization_mean": statistics.mean(util),
            "utilization_min": min(util),
            "utilization_stdev": statistics.stdev(util) if len(util) > 1 else 0.0,
            "utilization_ci95_normal": _ci95(util),
            "p95_latency_ms_mean": statistics.mean(p95) * 1000,
            "p95_latency_ms_max": max(p95) * 1000,
            "p95_latency_ms_stdev": statistics.stdev(p95) * 1000 if len(p95) > 1 else 0.0,
            "p95_latency_ms_ci95_normal": {key: (value * 1000 if value is not None else None) for key, value in _ci95(p95).items()},
            "hit_rate_mean": statistics.mean(float(row["hit_rate"]) for row in rows),
            # Older result files predate throughput instrumentation. Preserve
            # their analyzability, but expose the missing metric explicitly so
            # they cannot satisfy the throughput acceptance gate.
            "throughput_ops_per_second_mean": statistics.mean(throughput_values) if throughput_values else None,
            "throughput_measurements": len(throughput_values),
            "peak_hot_payload_bytes_max": max(peak_values["peak_hot_payload_bytes"], default=None),
            "peak_warm_payload_bytes_max": max(peak_values["peak_warm_payload_bytes"], default=None),
            "peak_cold_payload_bytes_max": max(peak_values["peak_cold_payload_bytes"], default=None),
            "sampled_min_available_physical_bytes": min(sampled_min, default=None),
            "sampled_peak_process_working_set_bytes": max(sampled_peak_working, default=None),
            "min_physical_headroom_bytes": min(
                int(row["min_available_physical"])
                for row in rows if row["min_available_physical"] is not None
            ),
            "allocation_failures": sum(int((row.get("adaptive_stats") or {}).get("allocation_failures", 0)) for row in rows),
            "refusals": sum(int((row.get("adaptive_stats") or {}).get("refusals", 0)) for row in rows),
        }

    adaptive = arms.get("adaptive")
    static_candidates = [arms[name] for name in ("default", "static", "compressed_static", "disk_static") if name in arms]
    best_static = min(static_candidates, key=lambda row: row["p95_latency_ms_mean"]) if static_candidates else None
    # The fixed-cache arm is the predeclared productive baseline. The no-cache
    # default is retained for context but must not make the utilization gain
    # look artificially larger by contributing zero productive bytes.
    baseline_reference = arms.get("static") or best_static
    paired = _paired_metrics(groups.get("adaptive", []), groups.get("static", [])) if adaptive and "static" in arms else {
        "repetitions": 0,
        "utilization_delta_ci95_normal": None,
        "p95_latency_ms_delta_ci95_normal": None,
        "throughput_delta_ci95_normal": None,
    }
    counters_available = native_paging_validated or any(
        row.get("before", {}).get("page_reads_per_second") is not None
        or row.get("after", {}).get("page_reads_per_second") is not None
        for row in groups.get("adaptive", [])
    )
    throughput_available = bool(
        adaptive
        and baseline_reference
        and adaptive["throughput_measurements"] == adaptive["repetitions"]
        and baseline_reference["throughput_measurements"] == baseline_reference["repetitions"]
    )
    telemetry_available = bool(
        adaptive
        and baseline_reference
        and all((row.get("telemetry_summary") or {}).get("samples", 0) > 0 for row in groups.get("adaptive", []))
        and all((row.get("telemetry_summary") or {}).get("samples", 0) > 0 for row in groups.get("static", []))
        and all((row.get("telemetry_summary") or {}).get("errors", 0) == 0 for row in groups.get("adaptive", []))
        and all((row.get("telemetry_summary") or {}).get("errors", 0) == 0 for row in groups.get("static", []))
    )
    gates = {
        "utilization_gain_at_least_10_points": False,
        "p95_degradation_below_5_percent": False,
        "throughput_degradation_below_5_percent": False,
        "zero_allocation_failures": True,
        "complete_adaptive_repetitions": False,
        "paging_counters_available": counters_available,
        "throughput_measurements_available": throughput_available,
        "in_run_telemetry_available": telemetry_available,
        "paired_confidence_intervals_available": paired["repetitions"] >= 2,
        "matched_repetitions_at_least_30": paired["repetitions"] >= 30,
    }
    if adaptive and baseline_reference:
        gates["utilization_gain_at_least_10_points"] = adaptive["utilization_mean"] - baseline_reference["utilization_mean"] >= 0.10
        gates["p95_degradation_below_5_percent"] = adaptive["p95_latency_ms_mean"] <= baseline_reference["p95_latency_ms_mean"] * 1.05
        if throughput_available:
            gates["throughput_degradation_below_5_percent"] = adaptive["throughput_ops_per_second_mean"] >= baseline_reference["throughput_ops_per_second_mean"] * 0.95
        gates["zero_allocation_failures"] = adaptive["allocation_failures"] == 0
        gates["complete_adaptive_repetitions"] = adaptive["refusals"] == 0
    return {
        "arms": arms,
        "baseline_reference": baseline_reference,
        "best_static_by_p95": best_static,
        "paired": paired,
        "native_paging_validated": native_paging_validated,
        "gates": gates,
        "claim_status": "pass" if all(gates.values()) else "not_yet_pass",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--native-paging-validation", type=Path)
    args = parser.parse_args()
    native_paging_validated = False
    if args.native_paging_validation:
        payload = json.loads(args.native_paging_validation.read_text(encoding="utf-8"))
        native_paging_validated = bool(payload.get("passed", False))
    result = summarize(args.source, native_paging_validated=native_paging_validated)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps(result, indent=2, sort_keys=True))
