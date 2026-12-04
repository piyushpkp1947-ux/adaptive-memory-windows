# Primary-source notes: adaptive memory on an 8 GB Windows laptop

Research date: 2026-12-04. Sources below are first-party Microsoft, Python, or psutil documentation. The design conclusions are engineering inferences from those sources, not claims that a particular implementation has been benchmarked.

## 1. What to measure on Windows

* `Win32_OperatingSystem.FreePhysicalMemory` and `TotalVisibleMemorySize` are read-only values in **KB**. FreePhysicalMemory is physical memory currently unused and available; TotalVisibleMemorySize is the physical memory reported as available to the OS and is not necessarily the machine's true installed amount. `FreeVirtualMemory`, `TotalVirtualMemorySize`, and `FreeSpaceInPagingFiles` are separate virtual-memory/page-file values. [Microsoft: Win32_OperatingSystem](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-operatingsystem)
* Microsoft documents retrieving those fields with `Get-CimInstance -Class Win32_OperatingSystem`; the documented example formats `TotalVirtualMemorySize`, `TotalVisibleMemorySize`, `FreePhysicalMemory`, `FreeVirtualMemory`, and `FreeSpaceInPagingFiles`. [Microsoft: Getting WMI objects with Get-CimInstance](https://learn.microsoft.com/en-us/powershell/scripting/samples/getting-wmi-objects--get-ciminstance-)
* Windows performance counters expose system and process memory data, but Microsoft explicitly says counters are intended for administrative/diagnostic collection and are not appropriate for high-frequency collection (> once per second). For a memory governor, sample slowly (for example 1–5 seconds) or use direct APIs for tighter loops. [Microsoft: About Performance Counters](https://learn.microsoft.com/en-us/windows/win32/perfctrs/about-performance-counters)
* Useful counters for an adaptive governor include `\Memory\Available MBytes`, `\Memory\% Committed Bytes In Use`, `\Memory\Page Reads/sec`, `\Memory\Page Writes/sec`, `\Memory\Pages/sec`, and `\Process(*)\Working Set`. Microsoft describes Working Set as process RAM (not page-file) usage and recommends relating it to Available MBytes. [Microsoft: Troubleshoot performance problems in Windows](https://learn.microsoft.com/en-us/troubleshoot/windows-server/performance/troubleshoot-performance-problems-in-windows)
* `Get-Counter` can enumerate the Memory counter set (`(Get-Counter -ListSet Memory).Paths`) and read the paths. [Microsoft: Get-Counter](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.diagnostics/get-counter?view=powershell-5.1)

**Design implication.** Keep two kinds of signals: an absolute available-memory/commit budget and a pressure signal based on page-in/page-out activity. Do not treat a single free-memory sample or a high aggregate page-fault count as proof of thrashing.

## 2. Working sets, trimming, and page faults

* A process working set is the pageable virtual-memory pages currently resident in physical RAM; pages not in the working set can fault when referenced. A hard fault requires reading from backing storage (page file or memory-mapped file); a soft fault can be resolved without backing-store I/O. [Microsoft: Working Set](https://learn.microsoft.com/en-us/windows/win32/memory/working-set)
* The memory manager can trim pages itself to create available memory, and a process can reduce/empty its working set with `SetProcessWorkingSetSize`, `SetProcessWorkingSetSizeEx`, or `EmptyWorkingSet`. [Microsoft: Working Set](https://learn.microsoft.com/en-us/windows/win32/memory/working-set)
* Passing `-1` for both minimum and maximum to `SetProcessWorkingSetSize` removes as many pages as possible from that process's working set; this is an explicit trim request, not a durable cap. The API documentation warns that changing working-set sizes does not guarantee reservation/residency and that requesting too much can degrade system-wide performance. [Microsoft: SetProcessWorkingSetSize](https://learn.microsoft.com/en-us/windows/win32/api/memoryapi/nf-memoryapi-setprocessworkingsetsize)
* `EmptyWorkingSet`/the equivalent trim is documented as primarily useful for testing and tuning. [Microsoft: Working Set Information](https://learn.microsoft.com/en-us/windows/win32/psapi/working-set-information)
* Windows documents `\Memory\Page/sec`, `Page Reads/sec`, and `Page Inputs/sec` as hard-page-fault-related counters. Hard faults can come from DLL/EXE image files, memory-mapped files, or a page file; therefore they are not automatically evidence of low RAM. The same guidance says sustained disk paging should be correlated with disk performance and that the page size is generally 4 KB on x86/x64. [Microsoft: Page-file sizing and hard page faults](https://learn.microsoft.com/en-GB/troubleshoot/windows-client/performance/how-to-determine-the-appropriate-page-file-size-for-64-bit-versions-of-windows)
* Microsoft separately notes that `Pages/sec` includes pages retrieved from disk or written to disk to free working-set space, and that a low but non-zero page-fault rate can be normal. [Microsoft: Monitor memory usage](https://learn.microsoft.com/sql/relational-databases/performance-monitor/monitor-memory-usage)

**Design implication.** Make trimming a hysteretic, cooldown-protected response to sustained pressure, not a periodic “optimize” action. Trim cold application-owned caches first (drop references or close mappings); reserve OS working-set trimming for controlled experiments or an emergency response, and measure the resulting hard page-ins because trimming can simply move cost to future faults.

## 3. Memory mapping and compression primitives in Python

* Python `mmap` maps a file (or file descriptor) into memory; the mapped object supports `close`, slicing, and access modes. `flush()` writes changes in the in-memory copy back to disk; without it Python does not guarantee that changes are written before destruction. On Windows, a flush range must use offsets aligned to `ALLOCATIONGRANULARITY`. [Python: mmap — Memory-mapped file support](https://docs.python.org/3/library/mmap.html)
* Python's `mmap.madvise()` exists only on systems with the `madvise()` system call, and the available `MADV_*` constants vary by platform. Do not design a Windows policy around Linux-only `MADV_DONTNEED`/`MADV_RANDOM` behavior; the portable Windows primitive is mapping/unmapping and explicit file I/O. [Python: mmap](https://docs.python.org/3/library/mmap.html)
* `zlib.compressobj()` is explicitly intended for streams that do not fit in memory at once. Compression level is 0–9; `memLevel` 1–9 controls internal memory (higher is faster and usually smaller but uses more memory). `decompressobj()` likewise supports streaming, and `decompress(data, max_length)` bounds each returned output chunk while retaining `unconsumed_tail` for continuation. [Python: zlib](https://docs.python.org/3/library/zlib.html)
* `zlib`'s `wbits` controls the history-window size (9–15, i.e. 512–32768 bytes); larger windows can improve compression at the expense of memory. [Python: zlib](https://docs.python.org/3/library/zlib.html)

**Design implication.** Use append-only, chunked records (for example, 64–256 KiB compressed chunks) rather than compressing a whole database or whole conversation. Bound decompression output and avoid retaining both a large compressed buffer and its full uncompressed equivalent. Treat compression CPU and temporary output buffers as part of the memory budget.

## 4. What psutil can and cannot tell us

* psutil's portable process fields are `rss` and `vms`, expressed in bytes. On Windows, `rss` aliases `wset` (working set) and `vms` aliases `pagefile`; psutil documents Windows-specific fields including `num_page_faults`, `peak_wset`, `wset`, `pagefile`, `private`, and pool counters. [psutil: memory_info](https://psutil.readthedocs.io/en/stable/index.html#psutil.Process.memory_info)
* Consequently, `rss` on Windows is not a universal “all memory owned by the process” number, and `vms`/pagefile is not resident RAM. A governor should label these explicitly and combine them with system `Available MBytes`, commit, and page I/O counters.

## 5. Recommended minimal policy for an 8 GB machine (inference)

1. Sample `Win32_OperatingSystem`/`Get-Counter` at a low rate; normalize CIM KB to bytes and counter units carefully.
2. Maintain a soft resident-memory target for the app, but leave headroom for Windows, the shell/browser, and transient decompression. Use hysteresis (enter pressure below a lower threshold; leave only above a higher threshold) and a cooldown.
3. On pressure, evict in this order: expired working-memory items → least-recently-used semantic/episodic cache entries → close/unmap cold segments → compress cold records to disk. Only then consider an explicit working-set trim, and record the before/after working set plus subsequent hard page-ins.
4. Use page-read/page-write activity and disk latency as the thrash indicator. A high soft-fault rate alone is not enough; sustained hard page-ins/page-outs are the costly signal.
5. Verify with a workload trace: resident set, commit/pagefile, available MB, page reads/writes, cache hit rate, recall latency, compression CPU time, and disk bytes. The sources define what the counters mean; they do not establish a safe threshold for this product, so thresholds must be benchmarked on the target laptop.

## Source list (primary)

* Microsoft Learn — [Win32_OperatingSystem](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-operatingsystem)
* Microsoft Learn — [Getting WMI objects with Get-CimInstance](https://learn.microsoft.com/en-us/powershell/scripting/samples/getting-wmi-objects--get-ciminstance-)
* Microsoft Learn — [About Performance Counters](https://learn.microsoft.com/en-us/windows/win32/perfctrs/about-performance-counters)
* Microsoft Learn — [Get-Counter](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.diagnostics/get-counter?view=powershell-5.1)
* Microsoft Learn — [Working Set](https://learn.microsoft.com/en-us/windows/win32/memory/working-set)
* Microsoft Learn — [SetProcessWorkingSetSize](https://learn.microsoft.com/en-us/windows/win32/api/memoryapi/nf-memoryapi-setprocessworkingsetsize)
* Microsoft Learn — [Working Set Information](https://learn.microsoft.com/en-us/windows/win32/psapi/working-set-information)
* Microsoft Learn — [Page-file sizing and hard page faults](https://learn.microsoft.com/en-GB/troubleshoot/windows-client/performance/how-to-determine-the-appropriate-page-file-size-for-64-bit-versions-of-windows)
* Python documentation — [mmap](https://docs.python.org/3/library/mmap.html)
* Python documentation — [zlib](https://docs.python.org/3/library/zlib.html)
* psutil documentation — [Process.memory_info](https://psutil.readthedocs.io/en/stable/index.html#psutil.Process.memory_info)
