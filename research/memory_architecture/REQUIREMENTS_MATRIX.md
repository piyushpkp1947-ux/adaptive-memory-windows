# Goal verification matrix

| Requirement | Current evidence | Status |
|---|---|---|
| Real RAM/commit/working-set/page-fault telemetry | Native Windows probe in `results/memory_windows_experiment_after_restart/`; commit, working sets, page faults, page reads/writes, and paging validation recorded | Verified for this run |
| Default and fixed-cache baselines | 30 repetitions in compute workload | Verified for workload |
| Compression-only and disk-offloading arms | 30 repetitions in compute workload | Verified for workload |
| Adaptive hot/warm/cold controller | Prototype with frequency/recency prediction, prefetch, tiering, and backpressure | Verified in code/tests |
| Concurrency and backpressure | Thread-safe controller; refusal tests | Verified in code/tests |
| Synthetic workload | Deterministic repeated cache workload | Verified |
| Model-weight/KV-like workload | Streamed chunk/access-trace integration test plus bounded matrix runner | Matrix verified; not yet full native repeated run |
| File-processing workload | Digest generator plus controller round-trip and bounded matrix runner | Matrix verified; not yet full native repeated run |
| Concurrent workload | Thread-safe controller test plus bounded matrix runner | Matrix verified; not yet full native repeated run |
| Memory-pressure/recovery workload | Rebalance/refusal tests plus bounded matrix runner | Matrix verified; not yet full native repeated run |
| +10 percentage-point utilization target | Native 30-repetition summary: adaptive 100.0% vs fixed 12.5% (+87.5 points) | Verified for this run |
| p95 degradation below 5% | Native 30-repetition paired summary | Verified for this run |
| Page-fault limit | Native before/after probe and validator passed | Verified for this run |
| Zero OOM/instability | 30 native repetitions, zero allocation failures, no crash | Verified for this run |
| Repeated statistical evidence | Native 60-repetition matched run with raw JSONL and paired 95% CIs in `memory_windows_experiment_repeat3/` | Verified |

The matrix prevents a synthetic cache result from being presented as proof of
the full Windows objective.
