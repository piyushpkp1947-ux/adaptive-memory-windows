[CmdletBinding()]
param(
    [string]$OutputRoot = ".\research\results\memory_windows_experiment",
    [int]$Repetitions = 30,
    [int]$Items = 64,
    [int]$ItemSize = 524288,
    [int]$PreflightSamples = 5
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path ".").Path
$powerShellHost = (Get-Command pwsh -ErrorAction SilentlyContinue).Source
if (-not $powerShellHost) {
    $powerShellHost = (Get-Command powershell.exe -ErrorAction Stop).Source
}
$out = if ([IO.Path]::IsPathRooted($OutputRoot)) {
    [IO.Path]::GetFullPath($OutputRoot)
} else {
    [IO.Path]::GetFullPath((Join-Path $root $OutputRoot))
}
New-Item -ItemType Directory -Force -Path $out | Out-Null

$osInfo = $null
$computerInfo = $null
try { $osInfo = Get-CimInstance Win32_OperatingSystem -ErrorAction Stop } catch {}
try { $computerInfo = Get-CimInstance Win32_ComputerSystem -ErrorAction Stop } catch {}
$metadata = [ordered]@{
    timestamp = [DateTimeOffset]::UtcNow.ToString('o')
    computerName = $env:COMPUTERNAME
    osCaption = if ($osInfo) { $osInfo.Caption } else { $null }
    osVersion = if ($osInfo) { $osInfo.Version } else { $null }
    totalPhysicalBytes = if ($osInfo) { [int64]$osInfo.TotalVisibleMemorySize * 1024 } else { $null }
    processorCount = if ($computerInfo) { $computerInfo.NumberOfLogicalProcessors } else { $null }
    pythonVersion = (& python --version 2>&1 | Out-String).Trim()
    controllerSha256 = (Get-FileHash (Join-Path $root 'research\memory_architecture\adaptive_memory.py') -Algorithm SHA256).Hash
}
$metadata | ConvertTo-Json -Depth 4 | Set-Content -Path (Join-Path $out 'metadata.json') -Encoding UTF8

function Invoke-Python([string[]]$Arguments) {
    & python @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Python command failed with exit code $LASTEXITCODE" }
}

$preflightPath = Join-Path $out "preflight.json"
Invoke-Python @(
    "-m", "research.memory_architecture.preflight",
    "--samples", "$PreflightSamples",
    "--interval-seconds", "1",
    "--output", $preflightPath
)
$preflight = Get-Content -Raw $preflightPath | ConvertFrom-Json
if (-not $preflight.passed) {
    $block = [ordered]@{
        timestamp = [DateTimeOffset]::UtcNow.ToString('o')
        reason = 'stable_physical_memory_margin_not_met'
        preflight = $preflight
        recommendation = 'Close ordinary user applications, wait for idle memory to recover, then rerun. Do not terminate system processes or lower the reserve.'
    }
    $block | ConvertTo-Json -Depth 8 | Set-Content -Path (Join-Path $out 'blocked_preflight.json') -Encoding UTF8
    Write-Output "Experiment refused: stable physical-memory margin was not met. No benchmark was started."
    exit 2
}

$probe = Join-Path $root "research\memory_architecture\windows_memory_probe.ps1"
$probeValidator = @("-m", "research.memory_architecture.validate_windows_probe")
$beforeProbe = Join-Path $out "windows_before.json"
$afterProbe = Join-Path $out "windows_after.json"
$pagingValidation = Join-Path $out "paging_validation.json"
& $powerShellHost -NoProfile -ExecutionPolicy Bypass -File $probe -Samples 5 -SampleSeconds 1 -Output $beforeProbe
if ($LASTEXITCODE -ne 0) { throw "Pre-run Windows telemetry failed" }
Invoke-Python ($probeValidator + $beforeProbe)

$runs = Join-Path $out "runs.jsonl"
Invoke-Python @(
    "-m", "research.memory_architecture.run_repeated",
    "--output", $runs,
    "--repetitions", "$Repetitions",
    "--items", "$Items",
    "--item-size", "$ItemSize"
)

& $powerShellHost -NoProfile -ExecutionPolicy Bypass -File $probe -Samples 5 -SampleSeconds 1 -Output $afterProbe
if ($LASTEXITCODE -ne 0) { throw "Post-run Windows telemetry failed" }
Invoke-Python ($probeValidator + $afterProbe)
Invoke-Python ($probeValidator + @($beforeProbe, $afterProbe, "--output", $pagingValidation))

Invoke-Python @(
    "-m", "research.memory_architecture.summarize",
    $runs,
    "--output", (Join-Path $out "summary.json"),
    "--native-paging-validation", $pagingValidation
)
Write-Output "Experiment complete: $out"
