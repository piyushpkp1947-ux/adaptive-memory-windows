"""Bounded workload generators for the matched memory experiments."""

from __future__ import annotations

import hashlib
import random
from pathlib import Path
from typing import Iterable


def model_weight_chunks(*, chunks: int = 64, chunk_size: int = 256 * 1024, seed: int = 7) -> Iterable[tuple[str, bytes]]:
    """Yield deterministic weight-like chunks without allocating the whole model."""
    rng = random.Random(seed)
    for index in range(chunks):
        block = bytes(rng.randrange(256) for _ in range(chunk_size))
        yield f"weight-{index}", block


def kv_access_trace(*, chunks: int = 64, accesses: int = 256, seed: int = 7) -> list[str]:
    rng = random.Random(seed)
    return [f"weight-{rng.randrange(chunks)}" for _ in range(accesses)]


def file_processing_digest(paths: Iterable[Path]) -> list[str]:
    """Read files incrementally and return deterministic SHA-256 digests."""
    digests = []
    for path in paths:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(256 * 1024), b""):
                digest.update(block)
        digests.append(digest.hexdigest())
    return digests
