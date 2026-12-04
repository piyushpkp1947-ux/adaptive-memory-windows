# Native Windows run handoff

Run these commands from **native Windows PowerShell** in the repository root.
Do not use Kaggle, WSL, or the restricted Codex runtime for this step.

```powershell
Set-Location 'path\to\adaptive-memory-windows'
pwsh -NoProfile -ExecutionPolicy Bypass -File .\research\memory_architecture\run_windows_experiment.ps1 `
  -OutputRoot .\research\results\memory_windows_experiment
```

The script is fail-closed:

1. It writes hardware/software metadata.
2. It samples stable physical headroom and refuses before allocation unless
   the fixed 2,000,000,000-byte reserve and 2,100,000,000-byte start margin
   are satisfied.
3. It captures native Windows telemetry before and after the run.
4. It validates `\\Memory\\Pages/sec` against the frozen median/max limits.
5. It runs the five matched arms for 30 repetitions.
6. It writes `runs.jsonl`, `paging_validation.json`, and `summary.json`.

Interpretation:

- Continue only if `preflight.json` reports `passed: true`.
- If it reports `passed: false`, inspect `blocked_preflight.json`; it records
  the measured readings and the safe recovery recommendation.
- To identify ordinary applications contributing to the deficit, run the
  read-only diagnostic:

  ```powershell
  pwsh -NoProfile -ExecutionPolicy Bypass `
    -File .\research\memory_architecture\diagnose_headroom.ps1
  ```
- A paging or headroom refusal is a valid safety result; do not lower the
  reserve or terminate system processes to force completion.
- The research claim is valid only if `summary.json` reports `claim_status:
  pass` and every gate is true.
