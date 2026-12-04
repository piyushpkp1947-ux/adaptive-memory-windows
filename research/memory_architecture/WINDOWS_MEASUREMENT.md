# Windows measurement procedure

Run from PowerShell while the machine is idle:

```powershell
Set-Location 'path\to\adaptive-memory-windows'
pwsh -NoProfile -ExecutionPolicy Bypass -File .\research\memory_architecture\windows_memory_probe.ps1 `
  -Samples 30 -SampleSeconds 1 `
  -Output .\research\results\memory_windows_baseline.json
```

The collector is read-only. It records CIM physical/virtual/pagefile values,
derived commit limit and committed bytes,
Windows memory pressure and standby-cache counters, the current process, and the ten largest
process working sets. `Get-Counter` can be unavailable when performance
counters are disabled; in that case the record preserves an explicit error and
the experiment must not silently treat missing counters as zero.

Use the same command before and during every benchmark arm. The predeclared
pressure signal is sustained non-zero `Page Reads/sec`/`Page Writes/sec` along
with falling available physical RAM, not a single page-fault count. Do not use
`SetProcessWorkingSetSize`, `EmptyWorkingSet`, process termination, or pagefile
changes as an optimization in the baseline or adaptive arm.

For the complete gated run, use the orchestration script from the repository
root:

```powershell
pwsh -NoProfile -ExecutionPolicy Bypass -File .\research\memory_architecture\run_windows_experiment.ps1
```

Run this command in a native Windows PowerShell session on the target laptop,
not in Kaggle, WSL, or the restricted Codex runtime. Before starting, close
only ordinary user applications you do not need and wait for the preflight to
report at least 2,100,000,000 bytes of available physical RAM; never terminate
system processes or weaken the reserve to force a run.

It runs the stable-headroom preflight first and refuses before benchmark
allocation when the margin is insufficient. On success it captures native
telemetry before and after, runs all matched arms, and writes `runs.jsonl` and
`summary.json` under the output directory. It also validates the five native
`Pages/sec` samples against the frozen paging screen before and after the run;
missing or excessive samples abort the run.
If the headroom preflight refuses, it also writes `blocked_preflight.json`
with the measured readings and a safe recovery recommendation.

Use [EXPERIMENT_CHECKLIST.md](EXPERIMENT_CHECKLIST.md) to interpret the output
without weakening any preregistered gate.

For a copy-paste handoff with the same safety interpretation, see
[NATIVE_RUN_HANDOFF.md](NATIVE_RUN_HANDOFF.md).
