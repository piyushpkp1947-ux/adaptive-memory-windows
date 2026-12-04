"""Run a safe, matched cache benchmark and save raw observations.

The benchmark is intentionally small (32 MiB of synthetic payloads) and
refuses to run the adaptive arm below the configured physical-memory reserve.
It never changes Windows settings or touches another process.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import time
from pathlib import Path

from .adaptive_memory import AdaptiveMemoryController, default_snapshot


def _workload(n: int, item_size: int, seed: int) -> list[bytes]:
    rng = random.Random(seed)
    values = [bytes([i % 251]) * item_size for i in range(n)]
    return [values[rng.randrange(n)] for _ in range(n * 4)]


def _summary(
    latencies: list[float], hits: int, total: int, stats: dict[str, object], elapsed: float
) -> dict[str, object]:
    ordered = sorted(latencies)
    p95 = ordered[max(0, int(len(ordered) * 0.95) - 1)] if ordered else None
    return {
        "operations": total,
        "hits": hits,
        "hit_rate": hits / total if total else 0.0,
        "throughput_ops_per_second": total / elapsed if elapsed else 0.0,
        "p95_seconds": p95,
        "stats": stats,
    }


def run(*, output: Path, items: int = 64, item_size: int = 512 * 1024, seed: int = 7) -> dict[str, object]:
    initial = default_snapshot()
    payloads = {str(i): bytes([i % 251]) * item_size for i in range(items)}
    accesses = _workload(items, item_size, seed)
    by_value = {v: str(i) for i, v in payloads.items()}

    # Matched static baseline: eight in-memory entries, FIFO replacement.
    baseline_cache: dict[str, bytes] = {}
    baseline_latencies: list[float] = []
    baseline_hits = 0
    baseline_started = time.perf_counter()
    for value in accesses:
        key = by_value[value]
        started = time.perf_counter()
        if key in baseline_cache:
            baseline_hits += 1
        else:
            if len(baseline_cache) >= 8:
                baseline_cache.pop(next(iter(baseline_cache)))
            baseline_cache[key] = value
        baseline_latencies.append(time.perf_counter() - started)
    baseline_elapsed = time.perf_counter() - baseline_started

    controller = AdaptiveMemoryController(snapshot=default_snapshot)
    adaptive_latencies: list[float] = []
    adaptive_hits = 0
    adaptive_started = time.perf_counter()
    for key, value in payloads.items():
        controller.put(key, value, hot=True)
    for value in accesses:
        key = by_value[value]
        started = time.perf_counter()
        if controller.get(key) is not None:
            adaptive_hits += 1
        adaptive_latencies.append(time.perf_counter() - started)
    adaptive_elapsed = time.perf_counter() - adaptive_started

    result = {
        "configuration": {"items": items, "item_size": item_size, "seed": seed, "reserve_bytes": controller.reserve_bytes},
        "initial_snapshot": initial.__dict__,
        "baseline": _summary(baseline_latencies, baseline_hits, len(accesses), {"cache_entries": len(baseline_cache)}, baseline_elapsed),
        "adaptive": _summary(adaptive_latencies, adaptive_hits, len(accesses), controller.stats(), adaptive_elapsed),
        "events": len(controller.events),
        "status": "deferred" if controller.refusals else "completed",
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True), encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(output=args.output), indent=2, sort_keys=True))
