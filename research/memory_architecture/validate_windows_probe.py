"""Validate native Windows probe output against the preregistered page screen."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .preflight import paging_within_limit


def validate(paths: list[Path]) -> dict[str, object]:
    readings: list[float | None] = []
    for path in paths:
        # Windows PowerShell 5.1 writes UTF-8 files with a BOM by default.
        # Accept both BOM-prefixed and BOM-free probe artifacts.
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        records = payload if isinstance(payload, list) else [payload]
        for record in records:
            counters = record.get("counters", {}) if isinstance(record, dict) else {}
            value = None
            for key, candidate in counters.items():
                if str(key).lower().endswith("\\memory\\pages/sec"):
                    value = candidate
                    break
            readings.append(float(value) if value is not None else None)
    return {
        "passed": paging_within_limit(readings),
        "readings": readings,
        "samples": len(readings),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path, nargs="+")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = validate(args.source)
    rendered = json.dumps(result, indent=2)
    if args.output:
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    raise SystemExit(0 if result["passed"] else 2)
