import time

from .telemetry import TelemetrySampler, collect


def test_collect_is_fail_safe() -> None:
    sample = collect(reserve_bytes=10**18)
    assert sample.pressure in {"critical", "high", "normal", "unknown"}
    assert sample.process_pid > 0
    assert sample.memory.total_physical is None or sample.memory.total_physical > 0


def test_sampler_records_bounded_peak_summary() -> None:
    sampler = TelemetrySampler(interval_seconds=0.01, max_samples=2)
    sampler.start()
    time.sleep(0.03)
    sampler.stop()
    summary = sampler.summary()
    assert summary["samples"] >= 1
    assert summary["samples"] <= 2
    assert summary["min_available_physical"] is None or summary["min_available_physical"] > 0


def test_sampler_reports_collection_error() -> None:
    def fail():
        raise RuntimeError("synthetic telemetry failure")

    sampler = TelemetrySampler(interval_seconds=0.01, collect_fn=fail)
    sampler.start()
    sampler.stop()
    assert sampler.summary()["errors"] == 1
