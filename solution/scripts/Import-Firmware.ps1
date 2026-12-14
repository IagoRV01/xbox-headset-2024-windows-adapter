# SPDX-License-Identifier: GPL-2.0-or-later
[CmdletBinding()]
param(
    [string]$Path = '',
    [string]$InstanceId = ''
)
$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'Device-Config.ps1')

if (-not $InstanceId) {
    try { $InstanceId = Resolve-XoneAdapterInstance '' } catch {
        # Fallback: look up any previously installed Xbox Wireless Adapter (e.g. 02E6 / 02FE)
        $known = @(Get-PnpDevice | Where-Object { Test-XoneAdapterInstance $_.InstanceId })
        if ($known.Count -ge 1) { $InstanceId = $known[0].InstanceId }
        else { $InstanceId = 'USB\VID_045E&PID_02FE\FALLBACK' }
    }
}

$pkg = Get-XoneAdapterPackage $InstanceId
$taskExpected = $pkg.FirmwareHash
$fwFileName = $pkg.FirmwareFile

if ($Path) {
    $taskCandidates = @(Get-Item -LiteralPath $Path)
} else {
    $taskStore = Join-Path $env:windir 'System32/DriverStore/FileRepository'
    $taskCandidates = @()
    $sysDriverFw = Get-Item -LiteralPath (Join-Path $env:windir ("System32/drivers/" + $fwFileName)) -ErrorAction SilentlyContinue
    if ($sysDriverFw) { $taskCandidates += $sysDriverFw }
    $taskDriverFolders = @(Get-ChildItem -LiteralPath $taskStore -Directory -Filter 'mt7612us*.inf_*' -ErrorAction SilentlyContinue)
    foreach ($folder in $taskDriverFolders) {
        $f = Get-Item -LiteralPath (Join-Path $folder.FullName $fwFileName) -ErrorAction SilentlyContinue
        if ($f) { $taskCandidates += $f }
    }
}

$taskMatch = $null
foreach ($taskCandidate in $taskCandidates) {
    if ((Get-FileHash -LiteralPath $taskCandidate.FullName -Algorithm SHA256).Hash.ToLowerInvariant() -eq $taskExpected) {
        $taskMatch = $taskCandidate
        break
    }
}
if (-not $taskMatch) {
    throw "No matching verified RAM firmware found for adapter model $($pkg.Model) (expected $fwFileName SHA-256 $taskExpected)."
}

$fwDir = Join-Path $taskRoot 'work/firmware'
[void][IO.Directory]::CreateDirectory($fwDir)
$modelDest = Join-Path $fwDir $pkg.FirmwareLocalName
$compatDest = Join-Path $fwDir 'FW_ACC_00U.bin'

foreach ($dest in @($modelDest, $compatDest)) {
    if ([IO.Path]::GetFullPath($taskMatch.FullName) -ne [IO.Path]::GetFullPath($dest)) {
        Copy-Item -LiteralPath $taskMatch.FullName -Destination $dest -Force
    }
    if ((Get-FileHash -LiteralPath $dest -Algorithm SHA256).Hash.ToLowerInvariant() -ne $taskExpected) {
        throw "Copied firmware hash mismatch at $dest."
    }
}
Write-Output "Verified adapter RAM firmware ($($pkg.Model) / $($pkg.FirmwareLocalName), SHA-256 $taskExpected) prepared locally."
