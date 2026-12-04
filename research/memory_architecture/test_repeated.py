import json
from pathlib import Path

import pytest

from . import run_repeated
from .run_repeated import run


def test_repeated_runner_flushes_each_arm(tmp_path: Path) -> None:
    output = tmp_path / "runs.jsonl"
    run(output, repetitions=1, items=3, item_size=256)
    rows = [json.loads(line) for line in output.read_text().splitlines()]
    assert [row["arm"] for row in rows] == ["default", "static", "compressed_static", "disk_static", "adaptive"]
    assert all(row["operations"] == 12 for row in rows)
    assert all(0.0 <= row["productive_utilization"] <= 1.0 for row in rows)
    assert all("peak_hot_payload_bytes" in row for row in rows)


def test_repeated_runner_resume_does_not_duplicate_rows(tmp_path: Path) -> None:
    output = tmp_path / "runs.jsonl"
    run(output, repetitions=1, items=3, item_size=256)
    run(output, repetitions=1, items=3, item_size=256, resume=True)
    assert len(output.read_text().splitlines()) == 5


def test_arm_stops_sampler_when_work_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    stopped = False
    original_stop = run_repeated.TelemetrySampler.stop

    def stop(self) -> None:
        nonlocal stopped
        stopped = True
        original_stop(self)

    monkeypatch.setattr(run_repeated.TelemetrySampler, "stop", stop)
    monkeypatch.setattr(run_repeated.hashlib, "sha256", lambda _value: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(RuntimeError, match="boom"):
        run_repeated._run_arm("disk_static", repetition=1, items=2, size=32)
    assert stopped is True
