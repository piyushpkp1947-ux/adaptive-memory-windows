import hashlib
from pathlib import Path

from .adaptive_memory import AdaptiveMemoryController, MemorySnapshot
from .workloads import file_processing_digest, kv_access_trace, model_weight_chunks
from .run_workload_matrix import run_matrix


def test_model_like_workload_is_streamed() -> None:
    chunks = list(model_weight_chunks(chunks=3, chunk_size=32, seed=1))
    assert [name for name, _ in chunks] == ["weight-0", "weight-1", "weight-2"]
    assert all(len(data) == 32 for _, data in chunks)
    assert kv_access_trace(chunks=3, accesses=10, seed=1) == kv_access_trace(chunks=3, accesses=10, seed=1)


def test_file_processing_digest(tmp_path: Path) -> None:
    path = tmp_path / "sample.bin"
    path.write_bytes(b"abc" * 100)
    assert file_processing_digest([path]) == [hashlib.sha256(b"abc" * 100).hexdigest()]


def test_model_chunks_and_kv_trace_integrate_with_controller(tmp_path: Path) -> None:
    snapshot = lambda: MemorySnapshot(0.0, 10_000, 9_000, None, None, None)
    controller = AdaptiveMemoryController(
        reserve_bytes=2_000,
        target_fraction=0.8,
        root=tmp_path,
        snapshot=snapshot,
    )
    for key, value in model_weight_chunks(chunks=4, chunk_size=32, seed=1):
        assert controller.put(key, value, hot=True) in {"hot", "warm"}
    trace = kv_access_trace(chunks=4, accesses=12, seed=1)
    values = [controller.get(key) for key in trace]
    assert all(value is not None and len(value) == 32 for value in values)
    assert controller.stats()["resident_payload_bytes"] == 4 * 32


def test_file_digests_can_be_cached_and_retrieved(tmp_path: Path) -> None:
    paths = []
    for index in range(2):
        path = tmp_path / f"input-{index}.bin"
        path.write_bytes(bytes([index + 1]) * 128)
        paths.append(path)
    digests = file_processing_digest(paths)
    snapshot = lambda: MemorySnapshot(0.0, 10_000, 9_000, None, None, None)
    controller = AdaptiveMemoryController(reserve_bytes=2_000, root=tmp_path / "cache", snapshot=snapshot)
    for index, digest in enumerate(digests):
        assert controller.put(f"digest-{index}", digest.encode(), hot=True) in {"hot", "warm"}
    assert [controller.get(f"digest-{index}").decode() for index in range(2)] == digests


def test_workload_matrix_covers_required_shapes(tmp_path: Path) -> None:
    result = run_matrix(tmp_path / "matrix", chunks=3, chunk_size=64)
    assert result["passed"] is True
    assert set(result["workloads"]) == {
        "synthetic", "model_kv", "file_processing", "concurrent", "pressure_recovery"
    }
