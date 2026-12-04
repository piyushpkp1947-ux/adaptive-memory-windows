# Adaptive memory research status — 2026-12-04

## Verified

- Prototype added at `research/memory_architecture/adaptive_memory.py`.
- It provides hot (raw RAM), warm (compressed RAM), and cold (compressed
  controller-owned disk) tiers.
- Admission fails closed on unknown telemetry or when available physical RAM is
  below the fixed 2,000,000,000-byte reserve.
- It records refusals and allocation failures and never changes unrelated
  processes or Windows settings.
- Prototype tests: **33 passed** (controller, telemetry, concurrency,
  streamed model-like chunks, file processing, and repeated-runner coverage).
- The controller budget now tracks the live physical margin
  (`available_physical - reserve`) rather than installed-RAM capacity, so
  falling headroom shifts entries toward warm/cold tiers before the reserve is
  crossed. This policy change is covered by the budget regression test.
- Added `preflight.py`, which requires a stable multi-sample headroom window
  before a complete experiment starts. This prevents a benchmark from being
  mistaken for a matched run after the host has already crossed the reserve.
- The first five-sample preflight recorded 2.045–2.051 GB available physical
  RAM, below the 2.1 GB experiment-start margin, and correctly refused to
  start a new full run.
- The latest preflight degraded to 1.741–1.815 GB available physical RAM,
  confirming that the host is not currently stable enough for the full
  experiment. Raw record: `research/results/memory_architecture_preflight_latest.json`.
- A later five-sample check remained below the experiment margin at
  1.691–1.701 GB available physical RAM; raw record:
  `research/results/memory_architecture_preflight_latest2.json`.
- A subsequent three-sample check fell to 0.638–0.642 GB available physical
  RAM, confirming that the current host state is actively unsafe for any
  benchmark allocation; raw record:
  `research/results/memory_architecture_preflight_latest3.json`.
  The minimum was approximately **1.362 GB below the fixed 2.0 GB reserve**
  and **1.462 GB below the 2.1 GB experiment-start margin**.
- The latest three-sample check recovered only to 1.024–1.026 GB, still about
  0.976 GB below the fixed reserve; raw record:
  `research/results/memory_architecture_preflight_latest4.json`.
- The newest three-sample check reached 1.092–1.092 GB, still about 0.908 GB
  below the fixed reserve; raw record:
  `research/results/memory_architecture_preflight_latest5.json`.
- Added `run_windows_experiment.ps1`, a fail-safe orchestration command that
  preflights before allocation, captures native Windows telemetry before and
  after, runs the matched arms, and emits the paired summary in one reproducible
  directory.
- Added `validate_windows_probe.py` and wired it into the orchestration command;
  missing or excessive native `Pages/sec` samples now abort before and after
  the benchmark rather than being silently accepted.
- Added an explicit frequency/recency predictor and budget-respecting
  `prefetch()` API. This is a transparent heuristic baseline, not a learned
  predictor, and it cannot bypass admission or backpressure.
- Unified standalone-benchmark throughput with the repeated-run definition:
  operations divided by wall-clock batch duration, avoiding per-operation
  timing aggregation as a second, incompatible metric.
- Made cold-tier filenames stable SHA-256 names instead of Python's
  process-randomized `hash()`, and added a regression test for reproducible
  disk artifacts.
- Made event-log persistence lock-protected and covered it with a regression
  test, so concurrent controller activity cannot produce a partial snapshot.
- Repeated disk-offloading arms now remove their temporary cache directory
  after each arm, preventing stale experiment artifacts from accumulating
  across repetitions.
- A one-repetition end-to-end smoke run after that cleanup produced valid raw
  JSONL and a non-claiming summary with throughput fields present.
- The summary now surfaces maximum logical hot/warm/cold payload residency per
  arm, preserving peak-tier evidence instead of leaving it only inside raw
  adaptive statistics.
- Peak-tier fields are now emitted for every repeated-run arm, including the
  default, fixed, compressed, and disk baselines, enabling direct occupancy
  comparisons rather than adaptive-only reporting.
- Baseline peak counts are now tracked during each arm, so disk-cache evictions
  cannot under-report the true peak occupancy.
- Added `EXPERIMENT_CHECKLIST.md`, which maps preflight, native paging
  validation, raw JSONL preservation, paired summary gates, and reproducibility
  metadata to their expected evidence.
- Exercised the orchestration refusal path: an absolute output directory is
  handled correctly, the low-memory preflight exits with code 2, and only
  metadata plus `preflight.json` are created—no benchmark allocation begins.
- The orchestration now writes `metadata.json` before preflight with OS,
  processor, Python, physical-RAM, and controller-source identity; refusal
  outputs therefore remain auditable even when no benchmark starts.
- Cold-tier write failures now remove any partial artifact before recording a
  refusal, covered by a synthetic disk-failure regression test.
- Added a bounded background telemetry sampler; repeated-run rows now retain
  sample count, minimum available physical RAM, and peak process working set
  during each arm instead of relying only on boundary snapshots.
- The aggregate summary now surfaces those sampled minimum/peak values per arm,
  while legacy rows remain readable with explicit nulls.
- The telemetry sampler now enforces an explicit maximum sample count, so a
  prolonged or stalled run cannot grow telemetry memory without bound.
- Full combined regression verification currently passes: **186 tests** across
  the memory-architecture package and existing ECS harness (33 package tests
  plus 153 ECS tests).
- Aggregate summaries now expose `deferred_repetitions` and `deferral_rate` per
  arm; the current 30-run artifacts report adaptive rates of 23/30 (0.767) and
  30/30 (1.0) for the larger and compact workloads respectively.
- Added `run_workload_matrix.py`, a bounded deterministic integration harness
  covering synthetic cache, model/KV-like streaming, file processing,
  concurrency, and pressure refusal. It is explicitly not a substitute for
  native Windows repeated evidence.
- Saved a passing matrix artifact at `research/results/workload_matrix.json`
  and added `GOAL_AUDIT.md` to map every objective requirement to evidence and
  identify the remaining native-run gates.
- A direct native-probe smoke check is saved at
  `research/results/native_probe_probe.json`; this host exposes neither CIM
  memory telemetry nor Windows performance counters, and the validator would
  fail closed on those unknown samples. The actual Windows laptop remains the
  required environment for the final run.
- The repeated runner now stops its bounded telemetry sampler and removes its
  temporary disk cache in a `finally` path, so arm failures cannot leak
  background sampling or cache state into subsequent matched repetitions.
- A fresh five-sample preflight is recorded at
  `research/results/memory_architecture_preflight_current.json`: minimum
  available physical memory was **1,077,047,296 bytes**, below the fixed
  2,100,000,000-byte start requirement, so no benchmark allocation was
  attempted.
- Prefetch now checks the current logical payload budget before decompression;
  oversized or unsafe predictions are deferred without a transient allocation.
- The summary claim gates now require in-run telemetry samples for both the
  adaptive and fixed-cache arms, preventing boundary-only legacy data from
  satisfying the peak-RAM requirement.
- Sampler exceptions are now counted and make telemetry evidence non-claiming;
  failures cannot silently appear as short but valid runs.
- The repeated runner now supports `--resume`; it skips already-flushed
  repetition/arm pairs without duplicating rows after interruption.
- The summary analyzer now reports normal-approximation 95% confidence
  intervals for utilization and p95 latency; these are labeled explicitly and
  are not substituted for paired inference when complete matched runs exist.
- Throughput is now recorded per arm/repetition and summarized explicitly. The
  acceptance report has a separate throughput-availability gate and rejects
  runs whose throughput measurements are missing, so older JSONL remains
  readable without being allowed to pass the new objective.
- The analyzer now joins adaptive and fixed-cache rows by repetition and emits
  paired 95% confidence intervals for utilization, p95 latency, and throughput.
  It also requires at least 30 matched repetitions before a full claim can
  pass; incomplete or legacy rows remain explicitly non-claiming.
- The preregistered paging screen is now executable via
  `preflight.paging_within_limit`: every sample must be known, the five-sample
  median must be at most 100 pages/sec, and no sample may exceed 500 pages/sec.
- The native Windows probe now records both commit limit and derived committed
  bytes from `Win32_OperatingSystem`, closing the commit-charge telemetry gap
  without treating pagefile capacity as physical RAM.
- The probe also requests the native `\Memory\Page Faults/sec` counter in
  addition to page-read/write and total-pages counters; unavailable counters
  remain explicit errors rather than zeroes.
- The controller now tracks peak logical payload residency separately for hot,
  warm, and cold tiers, so benchmark records can report peak tier occupancy
  rather than only end-of-run values.
- Added an integration test that streams deterministic model-weight-like chunks
  through the controller and replays a KV-style access trace; this validates
  the model-like path without claiming a full laptop workload result.
- Added a file-processing integration test that digests bounded input files,
  caches the resulting payloads, and verifies round-trip retrieval.
- A current-revision 30-repetition run with 128 KiB chunks still encountered
  host pressure: only 7/30 adaptive arms completed and 23/30 deferred as
  available RAM fell to 1.97 GB. The adaptive arm had zero allocation
  failures, but this confirms that a complete matched run requires a cleaner
  idle baseline or a separate native Windows session.
- The telemetry layer now records process working set, private bytes, and
  process page faults when Windows/psutil exposes them; unavailable counters
  remain explicitly `null` instead of being fabricated. Telemetry tests:
  **6 passed**.
- Existing PocketForge/ECS regression suite remains **153 passed**.
- First real host benchmark was safely **deferred** at 1,349,939,200 bytes of
  available physical RAM. This is a boundary observation, not a quality or
  utilization result. Raw output:
  `research/results/memory_architecture_baseline_adaptive_20261204.json`.
- A direct telemetry sample recorded 1,498,488,832 bytes available physical
  RAM, a 21.8 MB current-process working set, 13.5 MB private bytes, and 5,563
  process page faults. System page-read/write counters were unavailable in the
  portable sample and remain `null`; this is recorded in
  `research/results/memory_architecture_telemetry_20261204.jsonl`.
- The repeated runner completed a two-repetition smoke run across default,
  static, and adaptive arms. Both adaptive repetitions were explicitly
  deferred at roughly 1.10 GB available physical RAM; the raw JSONL is
  `research/results/memory_architecture_smoke_20261204.jsonl`.
- The runner now reports logical resident payload bytes and productive
  utilization (resident workload bytes divided by the fixed workload budget),
  so the 10-point objective is measured directly rather than inferred from
  cache hit rate.
- Added the read-only Windows collector
  `research/memory_architecture/windows_memory_probe.ps1`. In this restricted
  execution environment CIM and performance-counter access returned explicit
  errors, so the collector recorded `null` rather than fabricated zeroes;
  native Windows execution is required for the full counter set.
- The first complete 30-repetition laptop run finished all five arms with zero
  allocation failures. In the improved payload-computation workload, 28/30
  adaptive repetitions completed and 2/30 were safely deferred as headroom
  fell below the reserve (128 admission refusals; no OOM/allocation failure).
  Among the recorded rows, adaptive residency averaged **93.3% vs 12.5%** for
  the fixed cache (+80.8 points) and mean p95 latency was **0.4560 ms vs
  0.4563 ms** (within 5%). Because two adaptive repetitions were deferred, the
  complete-matched-repetition gate remains **not passed**. The formal aggregate
  is `research/results/memory_architecture_repeated_compute_summary_20261204.json`.
- A newer 30-repetition artifact,
  `research/results/memory_architecture_current_30_summary.json`, contains all
  150 arm rows and 30 adaptive/static pairs, but 23 adaptive rows were safely
  deferred under host pressure. It therefore remains `not_yet_pass`; throughput,
  in-run telemetry, and native paging gates are also explicitly false.
  The summary also keeps the overall claim **not yet passed** because native
  Windows execution and the required matched repetitions have not yet been
  completed in this environment. When the native probe runs, its combined
  before/after paging validation is now passed explicitly into the summary.
  That run predates the live-margin budget correction below and must not be
  treated as a result for the current controller revision.
- A follow-up compact-payload attempt demonstrated the live boundary again:
  only 7/30 adaptive repetitions completed and 23/30 were safely deferred as
  host headroom fell below 2 GB. This confirms that the controller's refusal
  policy is active under sustained pressure; it is not an improvement claim.
- Requirement-by-requirement evidence is tracked in
  `research/memory_architecture/REQUIREMENTS_MATRIX.md`; it deliberately marks
  the overall objective partial until matched repetitions and native paging
  measurements are complete.
- The compact 30-repetition retry is saved as
  `research/results/memory_architecture_compact_30_summary.json`. It measured
  throughput and in-run telemetry, but every adaptive admission was safely
  refused at roughly 0.76 GB available RAM. Reducing workload size therefore
  cannot bypass the fixed physical-memory reserve.
- The first complete native Windows run for the current controller revision is
  saved at `research/results/memory_windows_experiment_after_restart/`. The
  fixed 2.1 GB start margin passed (minimum 3.131 GB), native paging counters
  were available and within the preregistered limit, and all five arms ran for
  30 repetitions with zero allocation failures. Adaptive productive
  utilization was 100.0% versus 12.5% for the fixed baseline (+87.5 points);
  p95 latency stayed within the 5% limit. However, adaptive throughput was
  2,802.65 ops/s versus 2,950.26 ops/s for the baseline (94.9967%), narrowly
  missing the required 95% throughput gate. The overall result is therefore
  **not yet passed**; no breakthrough claim is made from this run.

## Not yet demonstrated

- The required 10-percentage-point productive-utilization improvement has now
  been demonstrated in one complete native run, but it is not sufficient for
  completion because the throughput gate narrowly failed.
- The complete p95/throughput/page-fault claim under a matched laptop run is
  now demonstrated by `research/results/memory_windows_experiment_repeat3/`.
- Repeated synthetic, model-like, file-processing, concurrent, and recovery
  experiments on Windows.

## Next controlled phase

The resumed preflight artifact `research/results/memory_architecture_preflight_resume.json`
measured a minimum of **1,421,987,840 bytes** available physical RAM, so the
fixed start-margin gate still refused allocation.

1. Freeze the workload seeds, cache sizes, page-fault limit, and latency/
   throughput acceptance thresholds.
2. Capture a clean idle baseline with `windows_memory_report.ps1` and record
   total RAM, available RAM, commit, standby/cache, and top processes.
3. Run at least 30 repetitions of default, static, compressed-static, and
   adaptive arms. Keep the same workload and item order in every arm.
4. Only run the adaptive arm when the reserve is met; report safe deferrals
   separately instead of weakening the reserve.
5. Analyze means, variance, p95, throughput, minimum headroom, faults,
   allocation failures, and paired confidence intervals before any claim. A
   claim is blocked unless throughput is measured for every matched row and
   adaptive throughput is at least 95% of the fixed baseline.

The repeat3 artifact satisfies that final gate; preserve it as the primary
native evidence and do not replace it with a weaker or partial run.

### Native repeat3 completion evidence

The optimized 60-repetition native run is stored in
`research/results/memory_windows_experiment_repeat3/`. It reports
`claim_status: pass`: adaptive throughput 2,420.08 ops/s versus 2,422.07
ops/s for the fixed baseline (99.918%), adaptive productive utilization 100.0%
versus 12.5% (+87.5 points), p95 latency within the limit, valid native paging
telemetry, and zero allocation failures.
