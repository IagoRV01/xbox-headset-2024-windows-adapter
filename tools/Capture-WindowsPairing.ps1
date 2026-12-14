<#
.SYNOPSIS
    Captures Windows USBPcap + XboxGip ETW/WPP security/auth trace during pairing
    attempts of the Xbox Wireless Headset Gen 2 (2024, 045E:0B32) with the official
    Xbox Wireless Adapter (045E:02E6 / 02FE / 02F9 / 091E).
.DESCRIPTION
    Run from an elevated (Administrator) PowerShell prompt with the Xbox Wireless
    Adapter connected under the stock Microsoft driver (mt7612US).
#>
[CmdletBinding()]
param(
    [ValidateRange(15, 180)]
    [int]$Seconds = 45,
    [string]$OutDir = (Join-Path (Split-Path -Parent $PSScriptRoot) 'captures')
)

$ErrorActionPreference = 'Stop'

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    throw 'Run this script in an Administrator PowerShell terminal (required for USBPcap and ETW logman).'
}

$adapters = @(Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -match '^USB\\VID_045E&PID_(02E6|02FE|02F9|091E)\\' })
if (-not $adapters.Count) {
    throw 'No Xbox Wireless Adapter (045E:02E6/02FE/02F9/091E) is currently connected. Plug in the adapter first.'
}
$adapter = $adapters[0]
$service = (Get-PnpDeviceProperty -InstanceId $adapter.InstanceId -KeyName DEVPKEY_Device_Service).Data
Write-Host "Found adapter: $($adapter.FriendlyName) [$($adapter.InstanceId)] (Driver service: $service)" -ForegroundColor Cyan

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$pcapPath = Join-Path $OutDir "windows-xbox-adapter-$stamp.pcap"
$etlPath  = Join-Path $OutDir "windows-xboxgip-auth-$stamp.etl"
$pnpPath  = Join-Path $OutDir "windows-pnp-$stamp.jsonl"
$etwName  = "XboxGipDiag-$stamp"

# 1. Locate USBPcapCMD.exe
$usbPcapExe = 'C:\Program Files\USBPcap\USBPcapCMD.exe'
$hasUsbPcap = Test-Path -LiteralPath $usbPcapExe
$usbPcapProc = $null

if ($hasUsbPcap) {
    $ifacesRaw = & $usbPcapExe --extcap-interfaces 2>&1 | Out-String
    $targetIface = $null
    $targetDev = $null
    foreach ($m in [regex]::Matches($ifacesRaw, '\{value=([^}]+)\}')) {
        $iface = $m.Groups[1].Value
        $cfg = & $usbPcapExe --extcap-interface $iface --extcap-config 2>&1 | Out-String
        if ($cfg -match 'Xbox Wireless Adapter|045E|02E6|02FE') {
            $targetIface = $iface
            foreach ($line in ($cfg -split "`r?`n")) {
                if ($line -match 'Xbox Wireless Adapter' -and $line -match '\{value=(\d+)\}') {
                    $targetDev = $Matches[1]
                    break
                }
            }
            break
        }
    }
    if ($targetIface) {
        $usbArgs = @('-d', $targetIface, '-o', $pcapPath, '-A')
        if ($targetDev) {
            $usbArgs = @('--capture', '--extcap-interface', $targetIface, '--fifo', $pcapPath, '--snaplen', '65535', '--bufferlen', '1048576', '--devices', $targetDev)
        }
        Write-Host "Starting USBPcap on $targetIface -> $pcapPath" -ForegroundColor Green
        $usbPcapProc = Start-Process -FilePath $usbPcapExe -ArgumentList $usbArgs -PassThru -WindowStyle Hidden
    } else {
        Write-Warning 'USBPcap installed, but no root hub listed the Xbox Wireless Adapter. Capturing ETW trace only.'
    }
} else {
    Write-Warning "USBPcap not found at $usbPcapExe. Install Wireshark + USBPcap via: winget install WiresharkFoundation.Wireshark"
    Write-Warning 'Proceeding with Windows XboxGip ETW/WPP authentication trace.'
}

# 2. Start XboxGip WPP Security/Auth ETW trace
Write-Host "Starting XboxGip ETW trace ($etwName) -> $etlPath" -ForegroundColor Green
& logman.exe create trace $etwName -p '{3a81fad7-a142-4b26-be18-074493a433c1}' 0x8000 4 -o $etlPath -f bincirc -max 32 -bs 64 -nb 8 32 -ets | Out-Null

Write-Host "`n>>> NOW PRESS THE PAIRING BUTTON ON THE ADAPTER AND HOLD POWER ON THE 2024 XBOX HEADSET FOR 4 SECONDS! <<<" -ForegroundColor Yellow
Write-Host "Capturing for $Seconds seconds...`n"

try {
    $end = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $end) {
        $snap = @(Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -match 'VID_045E' -or $_.FriendlyName -match 'Xbox' } | Select-Object InstanceId, FriendlyName, Class, Status)
        @{ Timestamp = (Get-Date).ToString('o'); Devices = $snap } | ConvertTo-Json -Compress -Depth 4 | Add-Content -LiteralPath $pnpPath -Encoding UTF8
        Start-Sleep -Seconds 1
    }
} finally {
    & logman.exe stop $etwName -ets | Out-Null
    if ($usbPcapProc -and -not $usbPcapProc.HasExited) {
        Stop-Process -Id $usbPcapProc.Id -Force -ErrorAction SilentlyContinue
    }
}

Write-Host "`nCapture finished:" -ForegroundColor Cyan
Write-Host "  ETW trace : $etlPath"
Write-Host "  PnP log   : $pnpPath"
if (Test-Path -LiteralPath $pcapPath) {
    Write-Host "  USBPcap   : $pcapPath"
    Write-Host "`nRunning automatic GIP analyzer on $pcapPath..." -ForegroundColor Cyan
    python (Join-Path $PSScriptRoot 'analyze_gip_pcap.py') $pcapPath
}
