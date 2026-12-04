# Adaptive high-utilization memory prototype

This is the new research leg, separate from PocketForge. It manages only
application-owned payloads using three tiers:

- **hot:** uncompressed RAM for frequently used values;
- **warm:** compressed values retained in controller-owned RAM;
- **cold:** compressed files in a controller-owned directory.

Admission uses live **physical** memory and a fixed reserve. Pagefile space is
recorded as telemetry but is never treated as available RAM. Unknown telemetry,
allocation errors, and disk errors fail closed. The prototype does not trim,
kill, suspend, or alter unrelated Windows processes.

The resident budget is recalculated from the current available physical margin
(`available - reserve`) on every admission/promotion, so pressure can move data
to warm/cold tiers before the safety boundary is crossed.
Controller statistics retain peak logical payload residency for each tier in
addition to current residency.
The controller also exposes a conservative frequency/recency predictor and a
`prefetch()` operation; both remain subject to the same physical-memory
admission and backpressure rules.
Repeated runs use a bounded telemetry sampler to retain minimum available RAM
and peak process working-set observations during each arm.

The first implementation is intentionally conservative and portable so its
policy can be measured with matched baselines before any Windows-specific
optimization is introduced.

`run_repeated.py` records per-arm duration and throughput. `summarize.py`
joins adaptive and fixed-cache rows by repetition and reports paired 95%
confidence intervals. A result cannot pass the research claim gates unless
throughput is present for every matched row and at least 30 repetitions are
matched.

The native Windows preflight exposes `paging_within_limit`, which enforces the
frozen screening rule of median page activity <=100 pages/sec and no sample
above 500 pages/sec; unknown samples fail closed.

Before a native run, execute the bounded workload matrix:

```powershell
python -m research.memory_architecture.run_workload_matrix `
  --root research/results/workload_matrix_cache `
  --output research/results/workload_matrix.json
```

It exercises synthetic cache access, model-weight/KV-like streaming,
incremental file processing, concurrent access, and safe pressure refusal.
This is integration evidence only; the native Windows experiment still
requires matched repetitions and native counters.
