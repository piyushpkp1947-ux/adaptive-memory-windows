[CmdletBinding()]
param(
    [string]$Output = "",
    [int]$SampleSeconds = 1,
    [int]$Samples = 1
)

# Read-only Windows telemetry. This script never changes working sets,
# terminates processes, changes the pagefile, or modifies system settings.
$counterPaths = @(
    '\Memory\Available MBytes',
    '\Memory\% Committed Bytes In Use',
    '\Memory\Page Reads/sec',
    '\Memory\Page Writes/sec',
    '\Memory\Pages/sec',
    '\Memory\Page Faults/sec',
    '\Memory\Standby Cache Normal Priority Bytes',
    '\Memory\Standby Cache Reserve Bytes',
    '\Memory\Standby Cache Core Bytes'
)

function Get-CounterValue([object]$CounterSample) {
    if ($null -eq $CounterSample) { return $null }
    try { return [double]$CounterSample.CookedValue } catch { return $null }
}

function Get-MemoryRecord {
    $os = $null
    $osError = $null
    try { $os = Get-CimInstance -ClassName Win32_OperatingSystem -ErrorAction Stop }
    catch { $osError = $_.Exception.Message }
    $counters = @{}
    try {
        $set = Get-Counter -Counter $counterPaths -ErrorAction Stop
        foreach ($sample in $set.CounterSamples) {
            $counters[$sample.Path] = Get-CounterValue $sample
        }
    } catch {
        $counters['_error'] = $_.Exception.Message
    }

    $self = Get-Process -Id $PID -ErrorAction SilentlyContinue
    $top = Get-Process -ErrorAction SilentlyContinue |
        Sort-Object WorkingSet64 -Descending |
        Select-Object -First 10 ProcessName, Id, WorkingSet64, PrivateMemorySize64

    [ordered]@{
        timestamp = [DateTimeOffset]::UtcNow.ToString('o')
        totalPhysicalBytes = if ($os) { [int64]$os.TotalVisibleMemorySize * 1024 } else { $null }
        freePhysicalBytes = if ($os) { [int64]$os.FreePhysicalMemory * 1024 } else { $null }
        # Win32_OperatingSystem exposes the system commit limit as total
        # virtual memory and the currently uncommitted portion as free virtual
        # memory. Keep both the raw limit and derived committed bytes.
        commitLimitBytes = if ($os) { [int64]$os.TotalVirtualMemorySize * 1024 } else { $null }
        commitBytes = if ($os) { ([int64]$os.TotalVirtualMemorySize - [int64]$os.FreeVirtualMemory) * 1024 } else { $null }
        freeVirtualBytes = if ($os) { [int64]$os.FreeVirtualMemory * 1024 } else { $null }
        freePagefileBytes = if ($os) { [int64]$os.FreeSpaceInPagingFiles * 1024 } else { $null }
        cimError = $osError
        counters = $counters
        currentProcess = if ($self) {
            [ordered]@{ pid = $PID; workingSetBytes = $self.WorkingSet64; privateBytes = $self.PrivateMemorySize64 }
        } else { $null }
        topProcesses = @($top | ForEach-Object {
            [ordered]@{ name = $_.ProcessName; pid = $_.Id; workingSetBytes = $_.WorkingSet64; privateBytes = $_.PrivateMemorySize64 }
        })
    }
}

$records = @()
for ($i = 0; $i -lt [Math]::Max(1, $Samples); $i++) {
    $records += Get-MemoryRecord
    if ($i + 1 -lt $Samples) { Start-Sleep -Seconds ([Math]::Max(1, $SampleSeconds)) }
}

$json = $records | ConvertTo-Json -Depth 6
if ($Output) {
    $parent = Split-Path -Parent $Output
    if ($parent) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
    Set-Content -Path $Output -Value $json -Encoding UTF8
}
$json
