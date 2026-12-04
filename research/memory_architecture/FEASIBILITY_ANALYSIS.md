# Feasibility boundary (current evidence)

The preregistered safety boundary requires at least **2,100,000,000 bytes**
of available physical RAM before allocating the benchmark workload, while
preserving a fixed 2,000,000,000-byte reserve.

Observed preflight minima in the current execution environment:

| Artifact | Minimum available RAM | Shortfall from start margin | Result |
|---|---:|---:|---|
| `memory_architecture_preflight_current.json` | 1,077,047,296 | 1,022,952,704 | Refused |
| `memory_architecture_preflight_resume.json` | 1,421,987,840 | 678,012,160 | Refused |
| `memory_architecture_preflight_latest.json` | 1,326,911,488 | 773,088,512 | Refused |
| `preflight_after_restart.json` | 797,859,840 | 1,302,140,160 | Refused |

The repeated workload evidence is consistent with the gate: the larger
30-repetition run safely deferred 23/30 adaptive repetitions, and the compact
30-repetition run deferred 30/30. Neither produced allocation failures.

These measurements prove that the current runtime is under sustained memory
pressure; they do **not** prove that every 8 GB Windows installation is
hardware-infeasible. A native Windows run after a clean idle restart is still
required to distinguish ordinary application pressure from a hardware limit.

If a clean native Windows session repeatedly remains below 2.1 GB available,
the closest defensible design is the existing refusal-first controller: use
only the memory margin above the reserve, spill to compressed cold storage when
safe, and refuse admissions when the reserve would be crossed. The 10-point
utilization claim must then be reported as unmet rather than obtained by
weakening the safety threshold.
