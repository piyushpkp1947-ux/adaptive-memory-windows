"""Run the bounded workload matrix used before native Windows experiments.

This is a deterministic integration harness, not a substitute for the native
30-repetition laptop experiment.  It exercises each required workload shape
without allocating a complete model or changing system processes.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .adaptive_memory import AdaptiveMemoryController, MemorySnapshot
from .workloads import file_processing_digest, kv_access_trace, model_weight_chunks


def _controller(root: Path, available: int = 100_000) -> AdaptiveMemoryController:
    snapshot = lambda: MemorySnapshot(0.0, 128_000, available, None, None, None)
    return AdaptiveMemoryController(
        reserve_bytes=2_000,
        target_fraction=0.8,
        root=root,
        snapshot=snapshot,
    )


def run_matrix(root: Path, *, chunks: int = 8, chunk_size: int = 4096) -> dict[str, object]:
    root.mkdir(parents=True, exist_ok=True)
    results: dict[str, dict[str, object]] = {}

    synthetic = _controller(root / "synthetic")
    for index in range(chunks):
        synthetic.put(f"item-{index}", bytes([index % 251]) * chunk_size, hot=True)
    synthetic_hits = sum(synthetic.get(f"item-{index}") is not None for index in range(chunks))
    results["synthetic"] = {"passed": synthetic_hits == chunks, "hits": synthetic_hits, "items": chunks}

    model = _controller(root / "model")
    for key, value in model_weight_chunks(chunks=chunks, chunk_size=chunk_size, seed=7):
        model.put(key, value, hot=True)
    trace = kv_access_trace(chunks=chunks, accesses=chunks * 4, seed=7)
    model_hits = sum(model.get(key) is not None for key in trace)
    results["model_kv"] = {"passed": model_hits == len(trace), "hits": model_hits, "accesses": len(trace)}

    inputs = []
    for index in range(3):
        path = root / f"input-{index}.bin"
        path.write_bytes(bytes([index + 1]) * chunk_size)
        inputs.append(path)
    file_digests = file_processing_digest(inputs)
    file_cache = _controller(root / "files")
    for index, digest in enumerate(file_digests):
        file_cache.put(f"digest-{index}", digest.encode(), hot=True)
    file_hits = sum(file_cache.get(f"digest-{index}") is not None for index in range(len(file_digests)))
    results["file_processing"] = {"passed": file_hits == len(file_digests), "files": len(file_digests), "hits": file_hits}

    concurrent = _controller(root / "concurrent")
    def worker(index: int) -> bool:
        key = f"concurrent-{index}"
        value = bytes([index % 251]) * 128
        concurrent.put(key, value, hot=True)
        return concurrent.get(key) == value
    with ThreadPoolExecutor(max_workers=4) as pool:
        concurrent_results = list(pool.map(worker, range(chunks)))
    results["concurrent"] = {"passed": all(concurrent_results), "workers": len(concurrent_results)}

    pressure = _controller(root / "pressure", available=1_999)
    pressure_value = bytes((index * 37) % 251 for index in range(max(4_096, chunk_size)))
    pressure.put("oversized", pressure_value, hot=True)
    pressure_stats = pressure.stats()
    results["pressure_recovery"] = {
        "passed": pressure_stats["refusals"] > 0,
        "refusals": pressure_stats["refusals"],
        "allocation_failures": pressure_stats["allocation_failures"],
    }
    return {"workloads": results, "passed": all(bool(item["passed"]) for item in results.values())}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run_matrix(args.root)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, sort_keys=True))
    raise SystemExit(0 if result["passed"] else 2)
