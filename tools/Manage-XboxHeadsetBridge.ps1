<#
.SYNOPSIS
    100% reversible manager for the Xbox Wireless Headset Gen 2 (2024, 045E:0B32)
    compatibility bridge on Windows 11 (supports 045E:02E6, 02FE, 02F9, 091E).
.DESCRIPTION
    NEVER flashes persistent firmware to the headset or adapter.
    Loads verified Microsoft RAM firmware into volatile MT7612U SRAM only,
    exports a full backup of the stock Microsoft driver + registry before binding WinUSB,
    and restores the original Microsoft driver cleanly on -Action Restore.
#>
[CmdletBinding()]
param(
    [ValidateSet('Status', 'Build', 'Setup', 'Start', 'Stop', 'InstallAutoStart', 'UninstallAutoStart', 'Restore')]
    [string]$Action = 'Status',
    [string]$InstanceId = ''
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$solRoot = Join-Path $projectRoot 'solution'
. (Join-Path $solRoot 'scripts\Setup-Helpers.ps1')

$releaseOut = Join-Path $solRoot 'outputs\appliance-release'
$flatOut    = Join-Path $solRoot 'outputs'
$startupShortcut = Join-Path ([Environment]::GetFolderPath('Startup')) 'XboxHeadset2024Bridge.lnk'

function Sync-ReleaseBinaries {
    if (-not (Test-Path -LiteralPath $flatOut)) { New-Item -ItemType Directory -Path $flatOut -Force | Out-Null }
    foreach ($exe in @('xone-probe-cpp.exe', 'xone-background.exe', 'xone-bind.exe', 'runtime-capabilities.json')) {
        $src = Join-Path $releaseOut $exe
        $dst = Join-Path $flatOut $exe
        if ((Test-Path -LiteralPath $src) -and -not (Test-Path -LiteralPath $dst)) {
            Copy-Item -LiteralPath $src -Destination $dst -Force
        }
    }
}

function Test-BinariesReady {
    return (Test-Path (Join-Path $flatOut 'xone-probe-cpp.exe')) -and
           (Test-Path (Join-Path $flatOut 'xone-background.exe')) -and
           (Test-Path (Join-Path $flatOut 'xone-bind.exe'))
}

function Ensure-LocalFirmwareFromWindows {
    param([string]$AdapterId)
    $pkg = Get-XoneAdapterPackage $AdapterId
    if (Test-XoneFirmware $solRoot $AdapterId) { return }
    $fwDir = Join-Path $solRoot 'work\firmware'
    if (-not (Test-Path -LiteralPath $fwDir)) { New-Item -ItemType Directory -Path $fwDir -Force | Out-Null }
    $candidates = @(
        (Join-Path $env:SystemRoot "System32\drivers\$($pkg.FirmwareDriverName)"),
        (Join-Path $env:SystemRoot "System32\drivers\FW_ACC_00U.bin")
    )
    foreach ($cand in $candidates) {
        if (Test-Path -LiteralPath $cand) {
            $hash = (Get-FileHash -LiteralPath $cand -Algorithm SHA256).Hash.ToLowerInvariant()
            if ($hash -eq $pkg.FirmwareHash.ToLowerInvariant()) {
                Copy-Item -LiteralPath $cand -Destination (Join-Path $fwDir $pkg.FirmwareLocalName) -Force
                Copy-Item -LiteralPath $cand -Destination (Join-Path $fwDir $pkg.FirmwareDriverName) -Force
                Write-Host "  Verified local Microsoft RAM firmware copied from $cand ($($pkg.FirmwareLocalName))." -ForegroundColor Green
                return
            }
        }
    }
}

function Disable-IdlePowerForGen1Adapter {
    param([string]$AdapterId)
    if ($AdapterId -notmatch 'PID_02E6') { return }
    $cfgPath = Join-Path $solRoot 'config\devices.local.json'
    if (-not (Test-Path -LiteralPath $cfgPath)) { return }
    $cfg = Get-Content -LiteralPath $cfgPath -Raw | ConvertFrom-Json
    $cfg | Add-Member -NotePropertyName 'IdlePowerEnabled' -NotePropertyValue $false -Force
    $cfg | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $cfgPath -Encoding UTF8
    Write-Host '  Set IdlePowerEnabled=false for 1st-gen adapter (045E:02E6) to prevent USB auto-suspend.' -ForegroundColor Cyan
}

function Install-AutoStartShortcut {
    $hostExe = Join-Path $flatOut 'xone-background.exe'
    if (-not (Test-Path -LiteralPath $hostExe)) {
        throw "Missing $hostExe. Download the Release ZIP or run '-Action Build' first."
    }
    $wsh = New-Object -ComObject WScript.Shell
    $sc = $wsh.CreateShortcut($startupShortcut)
    $sc.TargetPath = $hostExe
    $sc.WorkingDirectory = $solRoot
    $sc.Description = 'Xbox Wireless Headset 2024 Compatibility Bridge'
    $sc.Save()
    Write-Host "Auto-start enabled: $startupShortcut" -ForegroundColor Green
}

function Uninstall-AutoStartShortcut {
    if (Test-Path -LiteralPath $startupShortcut) {
        Remove-Item -LiteralPath $startupShortcut -Force
        Write-Host "Auto-start removed: $startupShortcut" -ForegroundColor Green
    } else {
        Write-Host 'Auto-start shortcut was not installed.' -ForegroundColor Yellow
    }
}

Sync-ReleaseBinaries

function Show-Status {
    Write-Host '=== Xbox Wireless Headset 2024 Bridge Status ===' -ForegroundColor Cyan
    $allAdapters = @(Get-PnpDevice | Where-Object { Test-XoneAdapterInstance $_.InstanceId })
    $present = @($allAdapters | Where-Object { $_.Present })
    if ($present.Count) {
        foreach ($a in $present) {
            $pkg = Get-XoneAdapterPackage $a.InstanceId
            $svc = Get-XoneDeviceService $a.InstanceId
            $fwOk = Test-XoneFirmware $solRoot $a.InstanceId
            Write-Host "  [CONNECTED] $($a.FriendlyName)" -ForegroundColor Green
            Write-Host "    InstanceId : $($a.InstanceId)"
            Write-Host "    Model PID  : $($pkg.Model)"
            Write-Host "    Driver Svc : $svc (Stock: $($pkg.Service))"
            Write-Host "    RAM FW OK  : $fwOk ($($pkg.FirmwareLocalName), SHA256 $($pkg.FirmwareHash.Substring(0,16))...)"
        }
    } else {
        Write-Host '  [NOT CONNECTED] No Xbox Wireless Adapter currently plugged in.' -ForegroundColor Yellow
        if ($allAdapters.Count) {
            Write-Host '  Previously seen adapters (unplugged):'
            foreach ($a in $allAdapters) {
                $pkg = Get-XoneAdapterPackage $a.InstanceId
                $fwOk = Test-XoneFirmware $solRoot $a.InstanceId
                Write-Host "    - $($a.InstanceId) (Model $($pkg.Model), Staged RAM FW OK: $fwOk)"
            }
        }
    }
    $usbip = Get-XoneUsbipStatus
    Write-Host "  USBip-win2 : Ready=$($usbip.Ready) Version=$($usbip.Version) Path=$($usbip.Path)"
    Write-Host "  Binaries   : Ready=$(Test-BinariesReady) ($flatOut)"
    $backupState = Join-Path $solRoot 'work\binding-state.json'
    Write-Host "  StockBackup: Exists=$(Test-Path $backupState) ($backupState)"
    Write-Host "  AutoStart  : Enabled=$(Test-Path $startupShortcut)"
    $running = @(Get-Process -Name 'xone-background', 'xone-probe-cpp' -ErrorAction SilentlyContinue)
    Write-Host "  Running    : $(if ($running.Count) { ($running | ForEach-Object { "$($_.ProcessName) (PID $($_.Id))" }) -join ', ' } else { 'Stopped' })"
}

switch ($Action) {
    'Status' {
        Show-Status
    }
    'Build' {
        Write-Host 'Compiling C++20 Release binaries and running unit tests...' -ForegroundColor Cyan
        Push-Location $solRoot
        try {
            & (Join-Path $solRoot 'scripts\Build-Appliance.cmd') --release
            if ($LASTEXITCODE -ne 0) { throw "Build-Appliance.cmd failed with exit code $LASTEXITCODE" }
        } finally { Pop-Location }
        Sync-ReleaseBinaries
        Write-Host 'Release binaries built and staged cleanly.' -ForegroundColor Green
    }
    'Setup' {
        $isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
        if (-not $isAdmin) { throw 'Setup requires an Administrator PowerShell terminal (for reversible WinUSB binding & signed usbip-win2 setup).' }
        if (-not (Test-BinariesReady)) {
            Write-Host 'Prebuilt binaries not found; compiling from source...' -ForegroundColor Yellow
            Push-Location $solRoot
            try {
                & (Join-Path $solRoot 'scripts\Build-Appliance.cmd') --release
                if ($LASTEXITCODE -ne 0) { throw "Build failed. Either install VS 2022 Build Tools (C++) or download the prebuilt Release ZIP from GitHub." }
            } finally { Pop-Location }
            Sync-ReleaseBinaries
        }
        $id = Resolve-XoneAdapterInstance $InstanceId
        Write-Host "Preparing reversible bridge for adapter $id..." -ForegroundColor Cyan
        Ensure-LocalFirmwareFromWindows -AdapterId $id
        $res = Initialize-XoneApplication -Root $solRoot -InstanceId $id -AllowPendingRestart
        Disable-IdlePowerForGen1Adapter -AdapterId $id
        Write-Host "Setup complete. ReconnectRequired=$($res.ReconnectRequired)" -ForegroundColor Green
        Write-Host "Next: run 2-Iniciar-Puente.cmd (or Manage-XboxHeadsetBridge.ps1 -Action Start)" -ForegroundColor Yellow
    }
    'Start' {
        $id = Resolve-XoneAdapterInstance $InstanceId
        $svc = Get-XoneDeviceService $id
        if ($svc -ne 'WinUSB') {
            throw "Adapter $id is currently bound to '$svc'. Run 1-Instalar-Admin.cmd (or '-Action Setup' as Administrator) first."
        }
        $hostExe = Join-Path $flatOut 'xone-background.exe'
        if (-not (Test-Path -LiteralPath $hostExe)) { throw "Missing $hostExe. Download the Release ZIP or run '-Action Build' first." }
        Start-Process -FilePath $hostExe -WorkingDirectory $solRoot
        Start-Sleep -Seconds 2
        Show-Status
        Write-Host "`nBridge started! Turn on your 2024 Xbox Wireless Headset (for first pairing: press adapter sync button + hold headset power 4s)." -ForegroundColor Green
    }
    'Stop' {
        Stop-XoneBridge $solRoot
        Write-Host 'Bridge stopped cleanly.' -ForegroundColor Green
    }
    'InstallAutoStart' {
        Install-AutoStartShortcut
    }
    'UninstallAutoStart' {
        Uninstall-AutoStartShortcut
    }
    'Restore' {
        $isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
        if (-not $isAdmin) { throw 'Restore requires an Administrator PowerShell terminal.' }
        Uninstall-AutoStartShortcut
        Stop-XoneBridge $solRoot
        $id = Resolve-XoneAdapterInstance $InstanceId
        & (Join-Path $solRoot 'scripts\Switch-WinUSB.ps1') -Mode Restore -InstanceId $id -Root $solRoot
        Write-Host 'Original Microsoft mt7612US + xboxgip driver restored! Unplug and replug the adapter.' -ForegroundColor Green
    }
}
