# Adaptive Memory for Constrained Windows Laptops

This repository contains the standalone research prototype from Piyush Kumar
Pati's adaptive high-utilization memory study. It manages memory owned by an
integrated application; it is **not** a system-wide Windows RAM cleaner and it
never kills, trims, suspends, or reconfigures unrelated processes.

The controller keeps frequently used values hot in RAM, retains less-used
values in compressed warm storage, and spills cold values to a controller-owned
directory. It continuously checks physical RAM and refuses unsafe admissions,
always preserving a fixed 2,000,000,000-byte reserve. Pagefile capacity is
telemetry only and is never treated as physical RAM.

## Install and use

From PowerShell:

```powershell
cd path\to\adaptive-memory-windows
python -m pip install -e .
```

Use it from an application:

```python
from research.memory_architecture import AdaptiveMemoryController

memory = AdaptiveMemoryController(root="runtime/memory-cache")
memory.put("chunk-1", b"application-owned bytes", hot=True)
payload = memory.get("chunk-1")
print(memory.stats())
```

Only bytes passed through `put()` / `get()` are managed. To benefit a model or
coding agent, integrate those calls around its model chunks, context cache, or
other application-owned payloads.

## Verify locally

```powershell
python -m pytest research\memory_architecture -q --basetemp="$env:TEMP\pytest-adaptive-memory"
```

The Windows experiment is deliberately separate from normal application use:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass `
  -File .\research\memory_architecture\run_windows_experiment.ps1
```

Do not lower the 2 GB reserve. The experiment refuses to start when the laptop
does not have the required headroom.

## Evidence and scope

The published evidence in `research/results/` is sanitized summary evidence,
not a promise that every laptop or workload will have identical results. The
60-repetition native Windows run on an 8 GB laptop reported 100% productive
residency versus 12.5% for the fixed baseline, 99.918% baseline throughput,
valid paging telemetry, and zero allocation failures. The workload matrix also
covers synthetic, model/KV-like, file-processing, concurrent, and pressure-
recovery cases.

See `research/memory_architecture/RESEARCH_PLAN.md`, `GOAL_AUDIT.md`, and
`STATUS.md` for assumptions, limits, and reproduction details.

## License

MIT. See `LICENSE`.
