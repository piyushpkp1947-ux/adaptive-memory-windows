# Adaptive high-utilization memory architecture

## Falsifiable claim

On the actual 8 GB Windows laptop, an application-owned adaptive controller
should increase productive cache residency by at least 10 percentage points
over a matched fixed-cache baseline while keeping p95 latency and throughput
degradation below 5%, page-fault activity within a predeclared limit, and
allocation failures/OOMs at zero.

"Productive utilization" means bytes of workload data resident in the
controller's hot or warm tiers, divided by the predeclared application budget.
It does not count pagefile bytes, unrelated process memory, or speculative
allocations.

## Architecture under test

1. Telemetry samples available physical RAM, total RAM, commit usage/limit,
   page-fault counters when available, allocation failures, latency, and
   throughput.
2. Admission reserves physical RAM and refuses unknown or unsafe requests.
3. Hot values remain uncompressed in application RAM; warm values are
   compressed in application RAM; cold values are compressed in a
   controller-owned directory.
4. Access frequency and recency drive promotion; low-value hot entries are
   demoted before the physical reserve is crossed.
5. Backpressure is explicit: the controller refuses rather than allocating
   into paging pressure. It never kills, trims, suspends, or reconfigures
   unrelated Windows processes.

## Matched experimental arms

- Windows/default: workload with no controller-owned cache.
- Static baseline: fixed eight-entry uncompressed cache.
- Static compressed: fixed cache with compression and no adaptive resizing.
- Disk-offloading-only: fixed eight-entry compressed disk cache.
- Adaptive: this controller with the same workload, item order, seed, and
  safety reserve.

Each arm must repeat at least 30 times on the laptop after a clean idle
baseline. Record raw JSONL, mean, standard deviation, p95 latency, throughput,
peak hot/warm bytes, minimum physical headroom, page faults, refusals, and
allocation failures. The threshold and page-fault limit must be frozen before
looking at the adaptive result.

For the first controlled run, the predeclared paging-pressure limit is a
five-sample (one-second interval) median of at most **100 pages/sec**, with no
individual sample above **500 pages/sec**. These are screening limits, not a
claim that Windows has a universal safe value; they must be held fixed for the
matched run and reported as unverified if the native counters are unavailable.

## Current evidence

The first safe run is intentionally a boundary observation: the host had about
1.33 GB available physical RAM, below the fixed 2.0 GB reserve, so all adaptive
admissions were refused and no claim of utilization improvement is made. The
prototype tests pass locally. A real utilization result requires a clean idle
window (or a clearly documented conclusion that the target cannot be reached
under current hardware conditions).
