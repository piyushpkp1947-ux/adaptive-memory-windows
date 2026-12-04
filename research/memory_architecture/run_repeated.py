"""Run the pre-registered matched memory arms repeatedly.

The runner writes one JSON object per arm/repetition so an interrupted run is
still analyzable. It does not lower the reserve when the adaptive arm defers.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import shutil
import tempfile
import time
import zlib
from pathlib import Path

from .adaptive_memory import AdaptiveMemoryController
from .telemetry import TelemetrySampler, collect


def _payloads(items: int, size: int) -> dict[str, bytes]:
    return {str(i): bytes([i % 251]) * size for i in range(items)}


def _run_arm(arm: str, repetition: int, items: int, size: int) -> dict[str, object]:
    values = _payloads(items, size)
    rng = random.Random(1000 + repetition)
    order = [str(rng.randrange(items)) for _ in range(items * 4)]
    before = collect()
    latencies: list[float] = []
    hits = 0
    adaptive = AdaptiveMemoryController() if arm == "adaptive" else None
    static: dict[str, bytes] = {}
    compressed_static: dict[str, bytes] = {}
    disk_root = Path(tempfile.mkdtemp(prefix="memory-arm-")) if arm == "disk_static" else None
    peak_static_entries = 0
    peak_compressed_entries = 0
    peak_disk_entries = 0
    batch_started = time.perf_counter()
    sampler = TelemetrySampler(interval_seconds=0.05)
    sampler.start()
    try:
        if adaptive:
            # Startup admission is chunked so telemetry remains fresh without
            # paying one host probe per item.
            adaptive.put_many_hot(values, chunk_size=8)
        for key in order:
            started = time.perf_counter()
            if arm == "default":
                value = values[key]
            elif adaptive:
                value = adaptive.get(key)
                if value is not None:
                    hits += 1
                else:
                    value = values[key]
            elif arm == "compressed_static":
                if key in compressed_static:
                    value = zlib.decompress(compressed_static[key])
                    hits += 1
                else:
                    if len(compressed_static) >= 8:
                        compressed_static.pop(next(iter(compressed_static)))
                    compressed_static[key] = zlib.compress(values[key], level=3)
                    peak_compressed_entries = max(peak_compressed_entries, len(compressed_static))
                    value = values[key]
            elif arm == "disk_static":
                assert disk_root is not None
                path = disk_root / f"{key}.bin"
                if path.exists():
                    value = zlib.decompress(path.read_bytes())
                    hits += 1
                else:
                    if len(list(disk_root.glob("*.bin"))) >= 8:
                        oldest = next(disk_root.glob("*.bin"))
                        oldest.unlink(missing_ok=True)
                    path.write_bytes(zlib.compress(values[key], level=3))
                    peak_disk_entries = max(peak_disk_entries, len(list(disk_root.glob("*.bin"))))
                    value = values[key]
            else:
                if key in static:
                    hits += 1
                else:
                    if len(static) >= 8:
                        static.pop(next(iter(static)))
                    static[key] = values[key]
                    peak_static_entries = max(peak_static_entries, len(static))
                value = static[key]
            # Fixed useful work in every arm prevents sub-microsecond dictionary
            # timing noise from deciding the latency gate.
            hashlib.sha256(value).digest()
            latencies.append(time.perf_counter() - started)
    finally:
        # Sampling and disk cleanup must happen even if an arm raises, or a
        # failed run could leak a background thread/temp cache into later arms.
        sampler.stop()
        if disk_root is not None:
            shutil.rmtree(disk_root, ignore_errors=True)
    telemetry_summary = sampler.summary()
    after = collect()
    elapsed = time.perf_counter() - batch_started
    ordered = sorted(latencies)
    if adaptive:
        resident_payload = int(adaptive.stats()["resident_payload_bytes"])
    elif arm == "static":
        resident_payload = len(static) * size
    elif arm == "compressed_static":
        resident_payload = len(compressed_static) * size
    else:
        resident_payload = 0
    peak_hot_payload = peak_static_entries * size if arm == "static" else 0
    peak_warm_payload = peak_compressed_entries * size if arm == "compressed_static" else 0
    peak_cold_payload = peak_disk_entries * size if disk_root is not None else 0
    if adaptive:
        adaptive_snapshot = adaptive.stats()
        peak_hot_payload = int(adaptive_snapshot.get("peak_hot_payload_bytes", 0))
        peak_warm_payload = int(adaptive_snapshot.get("peak_warm_payload_bytes", 0))
        peak_cold_payload = int(adaptive_snapshot.get("peak_cold_payload_bytes", 0))
    else:
        adaptive_snapshot = None
    result = {
        "arm": arm,
        "repetition": repetition,
        "operations": len(order),
        "hits": hits,
        "hit_rate": hits / len(order),
        "p95_seconds": ordered[max(0, int(len(ordered) * 0.95) - 1)],
        "duration_seconds": elapsed,
        "throughput_ops_per_second": len(order) / elapsed if elapsed else 0.0,
        "min_available_physical": min(x for x in (before.memory.available_physical, after.memory.available_physical) if x is not None) if before.memory.available_physical is not None and after.memory.available_physical is not None else None,
        "before": before.as_dict(),
        "after": after.as_dict(),
        "telemetry_summary": telemetry_summary,
        "adaptive_stats": adaptive_snapshot,
        "resident_payload_bytes": resident_payload,
        "peak_hot_payload_bytes": peak_hot_payload,
        "peak_warm_payload_bytes": peak_warm_payload,
        "peak_cold_payload_bytes": peak_cold_payload,
        "productive_utilization": resident_payload / (items * size),
        "status": "deferred" if adaptive and adaptive.refusals else "completed",
    }
    return result


def run(output: Path, repetitions: int, items: int, item_size: int, *, resume: bool = False) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    completed: set[tuple[int, str]] = set()
    if resume and output.exists():
        for line in output.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                completed.add((int(row["repetition"]), str(row["arm"])))
    mode = "a" if resume else "w"
    with output.open(mode, encoding="utf-8") as handle:
        for repetition in range(1, repetitions + 1):
            for arm in ("default", "static", "compressed_static", "disk_static", "adaptive"):
                if (repetition, arm) in completed:
                    continue
                row = _run_arm(arm, repetition, items, item_size)
                handle.write(json.dumps(row, sort_keys=True) + "\n")
                handle.flush()
                print(json.dumps(row, sort_keys=True), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repetitions", type=int, default=30)
    parser.add_argument("--items", type=int, default=64)
    parser.add_argument("--item-size", type=int, default=512 * 1024)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    run(args.output, args.repetitions, args.items, args.item_size, resume=args.resume)
