[CmdletBinding()]
param(
    [string]$Output = ".\research\results\headroom_diagnostic.json",
    [int]$Top = 20
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path ".").Path
$outPath = if ([IO.Path]::IsPathRooted($Output)) {
    [IO.Path]::GetFullPath($Output)
} else {
    [IO.Path]::GetFullPath((Join-Path $root $Output))
}
$processes = Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First $Top |
    ForEach-Object {
        $processPath = $null
        try {
            $processPath = $_.Path
        } catch {
            # Access to some protected process paths is denied; keep it unknown.
            $processPath = $null
        }
        [ordered]@{
            name = $_.ProcessName
            pid = $_.Id
            workingSetBytes = [int64]$_.WorkingSet64
            path = $processPath
        }
    }
$result = [ordered]@{
    timestamp = [DateTimeOffset]::UtcNow.ToString('o')
    note = 'Read-only diagnostic. Review ordinary user applications manually; do not terminate system processes.'
    processes = @($processes)
}
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $outPath) | Out-Null
$result | ConvertTo-Json -Depth 6 | Set-Content -Path $outPath -Encoding UTF8
Get-Content -Raw $outPath
