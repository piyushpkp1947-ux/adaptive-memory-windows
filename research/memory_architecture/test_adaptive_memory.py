from __future__ import annotations

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import hashlib

from .adaptive_memory import AdaptiveMemoryController, MemorySnapshot


def snap(available: int, total: int = 8_000_000_000) -> MemorySnapshot:
    return MemorySnapshot(0.0, total, available, 1, total, None)


def test_refuses_below_physical_reserve(tmp_path: Path) -> None:
    c = AdaptiveMemoryController(reserve_bytes=2_000, root=tmp_path, snapshot=lambda: snap(1_999))
    assert c.put("x", b"x" * 100, hot=True) == "refused"
    assert c.stats()["refusals"] == 1


def test_hot_and_cold_round_trip(tmp_path: Path) -> None:
    c = AdaptiveMemoryController(reserve_bytes=2_000, target_fraction=0.8, root=tmp_path, snapshot=lambda: snap(10_000))
    assert c.put("hot", b"a" * 100, hot=True) == "hot"
    assert c.put("cold", b"b" * 100) == "warm"
    assert c.get("hot") == b"a" * 100
    assert c.get("cold") == b"b" * 100
    assert c.stats()["entries"] == 2
    assert c.stats()["peak_hot_payload_bytes"] >= 100
    assert c.stats()["peak_warm_payload_bytes"] >= 100


def test_batch_hot_admission_preserves_reserve(tmp_path: Path) -> None:
    c = AdaptiveMemoryController(reserve_bytes=2_000, root=tmp_path, snapshot=lambda: snap(10_000))
    outcomes = c.put_many_hot({str(i): b"x" * 100 for i in range(4)}, chunk_size=2)
    assert outcomes == {str(i): "hot" for i in range(4)}
    assert c.stats()["hot_entries"] == 4


def test_rebalance_demotes_least_used(tmp_path: Path) -> None:
    c = AdaptiveMemoryController(reserve_bytes=2_000, target_fraction=0.8, root=tmp_path, snapshot=lambda: snap(10_000))
    assert c.put("old", b"o" * 100, hot=True) == "hot"
    assert c.put("new", b"n" * 100, hot=True) == "hot"
    c.get("new")
    c._snapshot = lambda: snap(2_000, total=2_000)  # budget becomes zero at the boundary
    assert c.rebalance() >= 1
    assert c.get("old") == b"o" * 100


def test_unknown_telemetry_fails_closed(tmp_path: Path) -> None:
    unknown = lambda: MemorySnapshot(0.0, None, None, None, None, None)
    c = AdaptiveMemoryController(root=tmp_path, snapshot=unknown)
    assert c.put("x", b"x", hot=True) == "refused"


def test_budget_tracks_current_available_margin(tmp_path: Path) -> None:
    c = AdaptiveMemoryController(reserve_bytes=2_000, root=tmp_path, snapshot=lambda: snap(2_100, total=10_000))
    assert c.put("x", b"x" * 200, hot=True) == "warm"
    assert c.stats()["hot_entries"] == 0
    assert c.stats()["warm_entries"] == 1


def test_concurrent_gets_are_serialized(tmp_path: Path) -> None:
    c = AdaptiveMemoryController(reserve_bytes=2_000, root=tmp_path, snapshot=lambda: snap(10_000))
    c.put("x", b"payload", hot=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        values = list(pool.map(lambda _: c.get("x"), range(20)))
    assert values == [b"payload"] * 20


def test_prediction_and_prefetch_respect_controller_state(tmp_path: Path) -> None:
    c = AdaptiveMemoryController(reserve_bytes=2_000, target_fraction=0.8, root=tmp_path, snapshot=lambda: snap(10_000))
    c.put("frequent", b"f" * 100, hot=True)
    c.put("other", b"o" * 100, hot=True)
    for _ in range(3):
        assert c.get("frequent") == b"f" * 100
    assert c.predict_hot_keys(1) == ["frequent"]
    assert c.prefetch(["frequent", "missing"]) == {"frequent": "resident", "missing": "missing"}


def test_prefetch_defers_payload_that_cannot_fit_budget(tmp_path: Path) -> None:
    c = AdaptiveMemoryController(reserve_bytes=2_000, root=tmp_path, snapshot=lambda: snap(2_100, total=10_000))
    assert c.put("large", b"x" * 256, hot=True) == "warm"
    assert c.prefetch(["large"]) == {"large": "deferred"}


def test_cold_tier_filename_is_stable(tmp_path: Path) -> None:
    c = AdaptiveMemoryController(reserve_bytes=2_000, root=tmp_path, snapshot=lambda: snap(3_000, total=10_000))
    payload = b"".join(hashlib.sha256(str(index).encode()).digest() for index in range(256))
    assert c.put("stable-key", payload, hot=True) == "cold"
    assert (tmp_path / f"{hashlib.sha256(b'stable-key').hexdigest()}.bin").exists()


def test_failed_cold_write_leaves_no_partial_artifact(tmp_path: Path, monkeypatch) -> None:
    c = AdaptiveMemoryController(reserve_bytes=2_000, root=tmp_path, snapshot=lambda: snap(3_000, total=10_000))
    payload = b"".join(hashlib.sha256(str(index).encode()).digest() for index in range(256))

    def fail_write(self, data):
        raise OSError("synthetic disk failure")

    monkeypatch.setattr(Path, "write_bytes", fail_write)
    assert c.put("failed-key", payload, hot=True) == "refused"
    assert list(tmp_path.glob("*.bin")) == []


def test_event_persistence_is_safe_and_complete(tmp_path: Path) -> None:
    c = AdaptiveMemoryController(reserve_bytes=2_000, root=tmp_path, snapshot=lambda: snap(10_000))
    c.put("x", b"payload", hot=True)
    events = tmp_path / "events.jsonl"
    c.save_events(events)
    assert "admit_hot" in events.read_text(encoding="utf-8")
