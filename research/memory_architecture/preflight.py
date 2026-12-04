"""Fail-fast stable-headroom admission for a complete benchmark window."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Callable

from .adaptive_memory import MemorySnapshot, default_snapshot


PAGING_MEDIAN_LIMIT = 100.0
PAGING_MAX_SAMPLE = 500.0


def paging_within_limit(
    readings: list[float | None],
    *,
    median_limit: float = PAGING_MEDIAN_LIMIT,
    max_sample: float = PAGING_MAX_SAMPLE,
) -> bool:
    """Validate the preregistered five-sample paging-pressure screen."""
    known = [float(value) for value in readings if value is not None]
    if not readings or len(known) != len(readings):
        return False
    ordered = sorted(known)
    middle = len(ordered) // 2
    median = ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2
    return median <= median_limit and max(known) <= max_sample


def stable_headroom(
    *,
    samples: int = 5,
    interval_seconds: float = 1.0,
    reserve_bytes: int = 2_000_000_000,
    required_bytes: int = 2_100_000_000,
    snapshot: Callable[[], MemorySnapshot] = default_snapshot,
) -> dict[str, object]:
    readings: list[int | None] = []
    for index in range(max(1, samples)):
        readings.append(snapshot().available_physical)
        if index + 1 < samples:
            time.sleep(max(0.0, interval_seconds))
    known = [value for value in readings if value is not None]
    threshold = max(reserve_bytes, required_bytes)
    minimum = min(known) if known else None
    passed = bool(known) and len(known) == len(readings) and minimum >= threshold
    return {
        "passed": passed,
        "reserve_bytes": reserve_bytes,
        "required_bytes": required_bytes,
        "readings": readings,
        "min_available_physical": minimum,
        "deficit_bytes": max(0, threshold - minimum) if minimum is not None else None,
        "reason": "stable_headroom" if passed else "insufficient_or_unknown_headroom",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--samples", type=int, default=5)
    parser.add_argument("--interval-seconds", type=float, default=1.0)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = stable_headroom(samples=args.samples, interval_seconds=args.interval_seconds)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
