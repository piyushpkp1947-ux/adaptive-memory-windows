from pathlib import Path

from .run_benchmark import run


def test_benchmark_is_reproducible_and_bounded(tmp_path: Path) -> None:
    result = run(output=tmp_path / "run.json", items=4, item_size=1024, seed=1)
    assert result["configuration"]["items"] == 4
    assert result["baseline"]["operations"] == 16
    assert result["adaptive"]["operations"] == 16
    assert result["baseline"]["throughput_ops_per_second"] > 0
    assert result["adaptive"]["throughput_ops_per_second"] > 0
    assert (tmp_path / "run.json").exists()
