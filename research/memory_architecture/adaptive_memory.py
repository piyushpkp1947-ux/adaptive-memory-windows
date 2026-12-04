"""Safe, application-owned hot/warm/cold memory controller.

The controller is intentionally conservative: it only manages payloads passed
to it by the application. Cold values are compressed and spilled to a
controller-owned directory; admission is refused when the live physical-memory
reserve would be crossed. Pagefile bytes are telemetry, never budget.
"""

from __future__ import annotations

import json
import hashlib
import os
import tempfile
import threading
import time
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping


@dataclass(frozen=True)
class MemorySnapshot:
    timestamp: float
    total_physical: int | None
    available_physical: int | None
    commit_total: int | None
    commit_limit: int | None
    page_faults: int | None


def default_snapshot() -> MemorySnapshot:
    """Read host telemetry without making a memory-management decision."""
    try:
        import psutil

        vm = psutil.virtual_memory()
        try:
            swap = psutil.swap_memory()
        except Exception:
            # Windows performance counters can be disabled; physical telemetry
            # remains useful even when commit counters are unavailable.
            swap = None
        # psutil exposes committed swap usage, but not a portable fault count.
        return MemorySnapshot(
            time.time(), vm.total, vm.available,
            (vm.used + swap.used) if swap else None,
            (vm.total + swap.total) if swap else None,
            None,
        )
    except Exception:
        # Unknown telemetry must fail closed for admission.
        return MemorySnapshot(time.time(), None, None, None, None, None)


@dataclass
class _Entry:
    key: str
    size: int
    hits: int
    last_access: float
    data: bytes | None = None
    packed: bytes | None = None
    path: Path | None = None


def _synchronized(method):
    def wrapped(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)
    return wrapped


class AdaptiveMemoryController:
    """Manage application-owned data across hot RAM, compressed warm, and cold disk."""

    def __init__(
        self,
        *,
        reserve_bytes: int = 2_000_000_000,
        target_fraction: float = 0.80,
        root: str | os.PathLike[str] | None = None,
        snapshot: Callable[[], MemorySnapshot] = default_snapshot,
    ) -> None:
        if reserve_bytes < 0 or not 0.1 <= target_fraction <= 0.95:
            raise ValueError("invalid reserve or target fraction")
        self.reserve_bytes = reserve_bytes
        self.target_fraction = target_fraction
        self.root = Path(root) if root else Path(tempfile.mkdtemp(prefix="adaptive-memory-"))
        self.root.mkdir(parents=True, exist_ok=True)
        self._snapshot = snapshot
        self._lock = threading.RLock()
        self._entries: dict[str, _Entry] = {}
        self._ram_bytes = 0
        self._peak_hot_payload_bytes = 0
        self._peak_warm_payload_bytes = 0
        self._peak_cold_payload_bytes = 0
        self.allocation_failures = 0
        self.refusals = 0
        self.events: list[dict[str, object]] = []

    def _record(self, event: str, **fields: object) -> None:
        self.events.append({"time": time.time(), "event": event, **fields})

    def _update_peaks(self) -> None:
        hot = sum(e.size for e in self._entries.values() if e.data is not None)
        warm = sum(e.size for e in self._entries.values() if e.packed is not None)
        cold = sum(e.size for e in self._entries.values() if e.path is not None)
        self._peak_hot_payload_bytes = max(self._peak_hot_payload_bytes, hot)
        self._peak_warm_payload_bytes = max(self._peak_warm_payload_bytes, warm)
        self._peak_cold_payload_bytes = max(self._peak_cold_payload_bytes, cold)

    def telemetry(self) -> MemorySnapshot:
        return self._snapshot()

    def _budget(self, snapshot: MemorySnapshot) -> int:
        if snapshot.total_physical is None or snapshot.available_physical is None:
            return 0
        # The usable budget is the *current* physical margin, not a static
        # fraction of installed RAM. This prevents a falling-headroom episode
        # from admitting a large cache based on stale total-RAM capacity.
        available_margin = snapshot.available_physical - self.reserve_bytes
        return max(0, min(int(snapshot.total_physical * self.target_fraction), available_margin))

    @_synchronized
    def put(self, key: str, value: bytes, *, hot: bool = False) -> str:
        """Admit a value, returning ``hot`` or ``cold``; refuse safely if needed."""
        if not isinstance(value, bytes):
            raise TypeError("value must be bytes")
        now = time.time()
        old = self._entries.pop(key, None)
        if old and old.data is not None:
            self._ram_bytes -= old.size
        if old and old.packed is not None:
            self._ram_bytes -= len(old.packed)
        if old and old.path:
            old.path.unlink(missing_ok=True)
        snap = self.telemetry()
        budget = self._budget(snap)
        live_ok = snap.available_physical is not None and snap.available_physical >= self.reserve_bytes
        if hot and live_ok and self._ram_bytes + len(value) <= budget:
            self._entries[key] = _Entry(key, len(value), 1, now, data=value)
            self._ram_bytes += len(value)
            self._update_peaks()
            self._record("admit_hot", key=key, bytes=len(value), available=snap.available_physical)
            return "hot"
        if not live_ok:
            self.refusals += 1
            self._record("refuse", key=key, bytes=len(value), available=snap.available_physical)
            return "refused"
        path: Path | None = None
        try:
            packed = zlib.compress(value, level=3)
            if self._ram_bytes + len(packed) <= budget:
                self._entries[key] = _Entry(key, len(value), 1, now, packed=packed)
                self._ram_bytes += len(packed)
                self._update_peaks()
                self._record("admit_warm", key=key, bytes=len(value), packed=len(packed), available=snap.available_physical)
                return "warm"
            # Stable, collision-resistant names keep cold-tier artifacts
            # reproducible across processes (Python's hash() is randomized).
            digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
            path = self.root / f"{digest}.bin"
            path.write_bytes(packed)
            self._entries[key] = _Entry(key, len(value), 1, now, path=path)
            self._update_peaks()
            self._record("admit_cold", key=key, bytes=len(value), packed=len(packed))
            return "cold"
        except (OSError, MemoryError):
            if path is not None:
                path.unlink(missing_ok=True)
            self.allocation_failures += 1
            self._record("allocation_failure", key=key, bytes=len(value))
            return "refused"

    @_synchronized
    def put_many_hot(self, values: Mapping[str, bytes], *, chunk_size: int = 8) -> dict[str, str]:
        """Admit a bounded batch of hot values with periodic fresh telemetry.

        Batch admission is an optimization for application startup. Each
        chunk gets a fresh physical-memory snapshot and the same reserve and
        live-budget checks as :meth:`put`; unknown or unsafe telemetry refuses
        the remaining values. The chunk is deliberately small so an external
        pressure change cannot hide a large allocation behind one stale read.
        """
        if chunk_size < 1:
            raise ValueError("chunk_size must be positive")
        items = list(values.items())
        outcomes: dict[str, str] = {}
        for start in range(0, len(items), chunk_size):
            snap = self.telemetry()
            budget = self._budget(snap)
            live_ok = snap.available_physical is not None and snap.available_physical >= self.reserve_bytes
            for key, value in items[start : start + chunk_size]:
                if not isinstance(value, bytes):
                    raise TypeError("value must be bytes")
                now = time.time()
                old = self._entries.pop(key, None)
                if old and old.data is not None:
                    self._ram_bytes -= old.size
                if old and old.packed is not None:
                    self._ram_bytes -= len(old.packed)
                if old and old.path:
                    old.path.unlink(missing_ok=True)
                if live_ok and self._ram_bytes + len(value) <= budget:
                    self._entries[key] = _Entry(key, len(value), 1, now, data=value)
                    self._ram_bytes += len(value)
                    self._update_peaks()
                    self._record("admit_hot", key=key, bytes=len(value), available=snap.available_physical)
                    outcomes[key] = "hot"
                else:
                    self.refusals += 1
                    self._record("refuse", key=key, bytes=len(value), available=snap.available_physical)
                    outcomes[key] = "refused"
        return outcomes

    def get(self, key: str) -> bytes | None:
        # Hot entries are immutable bytes and are safe to read without taking
        # the controller lock on CPython.  Keep the lock for warm/cold
        # promotion, where the entry and RAM accounting are mutated.  This
        # avoids making every steady-state cache hit pay synchronization cost.
        entry = self._entries.get(key)
        if entry is None:
            return None
        if entry.data is not None:
            entry.hits += 1
            # Recency is intentionally sampled, while hit frequency remains
            # exact.  Predictor quality is preserved without a clock syscall
            # on every hot read.
            if entry.hits & 7 == 0:
                entry.last_access = time.time()
            return entry.data
        with self._lock:
            # Re-read after acquiring the lock in case another thread changed
            # the tier between the optimistic lookup and this slow path.
            entry = self._entries.get(key)
            if entry is None:
                return None
            entry.hits += 1
            entry.last_access = time.time()
            if entry.data is not None:
                return entry.data
            if entry.packed is None and entry.path is None:
                return None
            try:
                value = zlib.decompress(entry.packed if entry.packed is not None else entry.path.read_bytes())
            except (OSError, zlib.error):
                self._record("cold_read_failure", key=key)
                return None
            snap = self.telemetry()
            budget = self._budget(snap)
            if snap.available_physical is not None and snap.available_physical >= self.reserve_bytes and self._ram_bytes + len(value) <= budget:
                entry.data = value
                if entry.packed is not None:
                    self._ram_bytes -= len(entry.packed)
                    entry.packed = None
                self._ram_bytes += len(value)
                if entry.path is not None:
                    entry.path.unlink(missing_ok=True)
                entry.path = None
                self._update_peaks()
                self._record("promote_hot", key=key, bytes=len(value))
            return value

    @_synchronized
    def rebalance(self) -> int:
        """Demote least-recently-used hot values until the live budget is safe."""
        snap = self.telemetry()
        budget = self._budget(snap)
        demoted = 0
        for entry in sorted((e for e in self._entries.values() if e.data is not None), key=lambda e: (e.hits, e.last_access)):
            if self._ram_bytes <= budget and (snap.available_physical is None or snap.available_physical >= self.reserve_bytes):
                break
            assert entry.data is not None
            packed = zlib.compress(entry.data, level=3)
            entry.packed = packed
            entry.data = None
            self._ram_bytes -= entry.size
            self._ram_bytes += len(packed)
            demoted += 1
            self._update_peaks()
            self._record("demote_warm", key=entry.key, bytes=entry.size, packed=len(packed))
        return demoted

    @_synchronized
    def predict_hot_keys(self, limit: int = 4) -> list[str]:
        """Predict likely next keys from observed frequency and recency."""
        if limit < 0:
            raise ValueError("limit must be non-negative")
        entries = sorted(
            self._entries.values(),
            key=lambda entry: (entry.hits, entry.last_access),
            reverse=True,
        )
        return [entry.key for entry in entries[:limit]]

    @_synchronized
    def prefetch(self, keys: list[str]) -> dict[str, str]:
        """Warm predicted keys without bypassing admission or backpressure."""
        outcomes: dict[str, str] = {}
        for key in keys:
            entry = self._entries.get(key)
            if entry is None:
                outcomes[key] = "missing"
                continue
            if entry.data is None:
                snap = self.telemetry()
                budget = self._budget(snap)
                live_ok = snap.available_physical is not None and snap.available_physical >= self.reserve_bytes
                if not live_ok or self._ram_bytes + entry.size > budget:
                    outcomes[key] = "deferred"
                    continue
            was_hot = entry.data is not None
            value = self.get(key)
            if value is None:
                outcomes[key] = "unavailable"
            elif not was_hot and self._entries[key].data is not None:
                outcomes[key] = "promoted"
            else:
                outcomes[key] = "resident"
        return outcomes

    @_synchronized
    def stats(self) -> dict[str, object]:
        snap = self.telemetry()
        return {
            "entries": len(self._entries),
            "hot_entries": sum(e.data is not None for e in self._entries.values()),
            "warm_entries": sum(e.packed is not None for e in self._entries.values()),
            "cold_entries": sum(e.path is not None for e in self._entries.values()),
            # Logical workload bytes resident in RAM (raw or compressed), not
            # compressed storage bytes. This is the productive-utilization
            # numerator used by the matched benchmark.
            "resident_payload_bytes": sum(e.size for e in self._entries.values() if e.data is not None or e.packed is not None),
            "hot_bytes": self._ram_bytes,
            "peak_hot_payload_bytes": self._peak_hot_payload_bytes,
            "peak_warm_payload_bytes": self._peak_warm_payload_bytes,
            "peak_cold_payload_bytes": self._peak_cold_payload_bytes,
            "refusals": self.refusals,
            "allocation_failures": self.allocation_failures,
            "available_physical": snap.available_physical,
            "commit_total": snap.commit_total,
            "commit_limit": snap.commit_limit,
        }

    @_synchronized
    def save_events(self, path: str | os.PathLike[str]) -> None:
        Path(path).write_text("\n".join(json.dumps(e, sort_keys=True) for e in self.events) + "\n", encoding="utf-8")
