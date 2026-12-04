"""Windows-oriented telemetry with conservative cross-platform fallbacks."""

from __future__ import annotations

import os
import threading
import time
from dataclasses import asdict, dataclass
from typing import Any

from .adaptive_memory import MemorySnapshot, default_snapshot


@dataclass(frozen=True)
class SystemTelemetry:
    timestamp: float
    memory: MemorySnapshot
    process_pid: int
    process_working_set: int | None
    process_private_bytes: int | None
    process_page_faults: int | None
    page_reads_per_second: float | None
    page_writes_per_second: float | None
    pressure: str

    def as_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["memory"] = asdict(self.memory)
        return result


def collect(*, reserve_bytes: int = 2_000_000_000, process_pid: int | None = None) -> SystemTelemetry:
    """Collect one safe sample; unavailable counters remain ``None``."""
    memory = default_snapshot()
    pid = process_pid or os.getpid()
    working_set = private = faults = None
    try:
        import psutil

        info = psutil.Process(pid).memory_info()
        working_set = getattr(info, "wset", getattr(info, "rss", None))
        private = getattr(info, "private", None)
        faults = getattr(info, "num_page_faults", None)
    except Exception:
        pass
    if memory.available_physical is None:
        pressure = "unknown"
    elif memory.available_physical < reserve_bytes:
        pressure = "critical"
    elif memory.available_physical < reserve_bytes * 1.25:
        pressure = "high"
    else:
        pressure = "normal"
    return SystemTelemetry(
        time.time(), memory, pid, working_set, private, faults,
        None, None, pressure,
    )


def write_sample(path: str, *, reserve_bytes: int = 2_000_000_000) -> SystemTelemetry:
    import json
    sample = collect(reserve_bytes=reserve_bytes)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(sample.as_dict(), sort_keys=True) + "\n")
    return sample


class TelemetrySampler:
    """Bounded background sampler for peak/headroom evidence during a run."""

    def __init__(self, *, interval_seconds: float = 0.1, max_samples: int = 10_000, collect_fn=collect) -> None:
        if max_samples < 1:
            raise ValueError("max_samples must be positive")
        self.interval_seconds = max(0.01, interval_seconds)
        self.max_samples = max_samples
        self._collect_fn = collect_fn
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.samples: list[SystemTelemetry] = []
        self.errors = 0

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="memory-telemetry", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set() and len(self.samples) < self.max_samples:
            try:
                self.samples.append(self._collect_fn())
            except Exception:
                self.errors += 1
                self._stop.set()
            self._stop.wait(self.interval_seconds)

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=max(1.0, self.interval_seconds * 10))

    def summary(self) -> dict[str, object]:
        available = [sample.memory.available_physical for sample in self.samples if sample.memory.available_physical is not None]
        working = [sample.process_working_set for sample in self.samples if sample.process_working_set is not None]
        return {
            "samples": len(self.samples),
            "errors": self.errors,
            "min_available_physical": min(available) if available else None,
            "peak_process_working_set": max(working) if working else None,
        }
