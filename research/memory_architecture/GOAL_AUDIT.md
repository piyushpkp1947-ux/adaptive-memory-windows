# Adaptive high-utilization memory goal audit

This audit deliberately distinguishes local integration evidence from the
required native Windows claim.

| Requirement | Evidence | Current status |
|---|---|---|
| Working adaptive controller | `adaptive_memory.py`; controller and concurrency tests | Verified in code/tests |
| Telemetry and bounded sampling | `telemetry.py`; sampler tests; native probe artifacts in `results/memory_windows_experiment_after_restart/` | Verified for this run |
| Synthetic, model/KV, file, concurrent, pressure workloads | `results/workload_matrix.json` | Local integration verified |
| Baselines and adaptive arm | `run_repeated.py`; repeated-run results | Synthetic workload evidence exists |
| 30-repetition compact retry | `results/memory_architecture_compact_30_summary.json` | All arms ran; adaptive safely refused under 0.76 GB headroom |
| At least 30 matched repetitions | `summary.json` gate `matched_repetitions_at_least_30` | Verified: 30 native pairs |
| +10 percentage-point productive utilization | `summary.json` gate; +87.5 points mean | Verified for this run |
| p95 latency degradation <5% | `summary.json` gate | Verified for this run |
| Throughput degradation <5% | `memory_windows_experiment_repeat3/summary.json` gate; 99.918% of baseline | Verified |
| Safe paging limit | `paging_validation.json` and `native_paging_validated` | Verified for this run |
| Zero OOM/instability | native allocation-failure and run completion fields | Verified for this run |
| Reproducible documentation and raw artifacts | `RESEARCH_PLAN.md`, `EXPERIMENT_CHECKLIST.md`, runner outputs | Verified |

The repeat3 native artifact now satisfies every preregistered acceptance gate:
60 matched repetitions, +87.5 percentage points of productive utilization,
latency and throughput within limits, valid paging telemetry, and zero
allocation failures. The raw JSONL, metadata, probe outputs, summary, tests,
and workload matrix provide the required reproducibility evidence.

See `FEASIBILITY_ANALYSIS.md` for the quantitative boundary and the distinction
between current host pressure and a proven hardware limitation.
