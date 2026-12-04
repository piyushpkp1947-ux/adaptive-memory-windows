# Native Windows experiment checklist

Run from the repository root only after optional applications are closed and the
machine is idle. Do not change the fixed thresholds.

1. Run `run_windows_experiment.ps1`.
   - `metadata.json` must preserve the OS, hardware, Python version, and
     controller source hash for the run.
   - `preflight.json` must report `passed: true`.
   - `windows_before.json` and `windows_after.json` must contain five known
     `\\Memory\\Pages/sec` samples and pass the 100/500 screening rule.
2. Keep `runs.jsonl` unchanged as the raw matched record.
   - It must contain five arms per repetition and at least 30 repetitions.
   - Adaptive refusals, allocation failures, and deferred rows remain visible.
3. Inspect `summary.json`.
   - `claim_status` may be `pass` only when every gate is true.
   - Confirm paired confidence intervals are present and there are at least 30
     matched adaptive/static repetitions.
   - Confirm utilization gain is at least 0.10, p95 degradation is at most 5%,
     throughput degradation is at most 5%, paging counters are available, and
     allocation failures are zero.
4. Preserve the complete output directory and record the Windows version,
   Python version, package versions, and idle-process condition alongside it.

If preflight or paging validation fails, stop. That is a valid safety result,
not permission to lower the reserve or reinterpret missing counters.
