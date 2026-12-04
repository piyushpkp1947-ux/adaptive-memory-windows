from pathlib import Path

from .adaptive_memory import MemorySnapshot
from .preflight import paging_within_limit, stable_headroom
from .validate_windows_probe import validate


def test_preflight_rejects_unknown() -> None:
    unknown = lambda: MemorySnapshot(0.0, None, None, None, None, None)
    result = stable_headroom(samples=2, interval_seconds=0, snapshot=unknown)
    assert result["passed"] is False


def test_preflight_requires_stable_margin() -> None:
    values = iter([3_000, 2_900, 2_800])
    snapshot = lambda: MemorySnapshot(0.0, 8_000, next(values), None, None, None)
    result = stable_headroom(samples=3, interval_seconds=0, reserve_bytes=2_500, required_bytes=2_500, snapshot=snapshot)
    assert result["passed"] is True
    assert result["deficit_bytes"] == 0


def test_paging_screen_uses_frozen_median_and_max_limits() -> None:
    assert paging_within_limit([40, 80, 100, 60, 90]) is True
    assert paging_within_limit([101, 102, 103, 104, 105]) is False
    assert paging_within_limit([40, 80, 90, 60, 501]) is False
    assert paging_within_limit([40, None, 90, 60, 80]) is False


def test_windows_probe_validator_handles_native_counter_paths(tmp_path: Path) -> None:
    path = tmp_path / "probe.json"
    path.write_text(
        '[{"counters": {"\\\\Memory\\\\Pages/sec": 40}}, '
        '{"counters": {"\\\\Memory\\\\Pages/sec": 80}}, '
        '{"counters": {"\\\\Memory\\\\Pages/sec": 100}}, '
        '{"counters": {"\\\\Memory\\\\Pages/sec": 60}}, '
        '{"counters": {"\\\\Memory\\\\Pages/sec": 90}}]'
    )
    result = validate([path])
    assert result["passed"] is True
    assert result["readings"] == [40.0, 80.0, 100.0, 60.0, 90.0]


def test_windows_probe_validator_combines_before_after_files(tmp_path: Path) -> None:
    before = tmp_path / "before.json"
    after = tmp_path / "after.json"
    before.write_text('{"counters": {"\\\\Memory\\\\Pages/sec": 20}}')
    after.write_text('[{"counters": {"\\\\Memory\\\\Pages/sec": 30}}, '
                     '{"counters": {"\\\\Memory\\\\Pages/sec": 40}}]')
    result = validate([before, after])
    assert result["passed"] is True
    assert result["samples"] == 3
    assert result["readings"] == [20.0, 30.0, 40.0]
