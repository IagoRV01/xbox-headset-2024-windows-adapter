# SPDX-License-Identifier: GPL-2.0-or-later
function Get-XoneSystemTool([ValidateSet('pnputil.exe','expand.exe','WindowsPowerShell/v1.0/powershell.exe')][string]$Name){
    # WOW64 redirects System32 to SysWOW64, which has no pnputil.exe.
    $directory=if([Environment]::Is64BitOperatingSystem -and -not [Environment]::Is64BitProcess){'Sysnative'}else{'System32'}
    $path=Join-Path (Join-Path $env:windir $directory) $Name
    if(-not [IO.File]::Exists($path)){throw ('Required Windows component is missing: '+$Name)}
    return $path
}
function Test-XoneAdapterInstance([string]$InstanceId){
    return $InstanceId -match '^USB\\VID_045E&PID_(02FE|02E6|02F9|091E)\\[A-Z0-9_&-]+\z'
}
function Get-XoneAdapterPackage([string]$InstanceId){
    if(-not (Test-XoneAdapterInstance $InstanceId)){throw 'Unsupported Xbox Wireless Adapter instance.'}
    $model=$InstanceId.Substring(17,4).ToUpperInvariant()
    $base='https://catalog.s.download.windowsupdate.com/'
    switch($model){
        '02FE' {$service='mt7612US';$inf='mt7612us_RL.inf';$catalog='mt7612us.cat';$hash='65736a84ff4036645b8f8ec602bed91ab6353019c9cb3233decab9feec0f6f04';$url=$base+'c/msdownload/update/driver/drvs/2017/07/1cd6a87c-623f-4407-a52d-c31be49e925c_e19f60808bdcbfbd3c3df6be3e71ffc52e43261e.cab';$fwFile='FW_ACC_00U.bin';$fwHash='48084d9fa53b9bb04358f3bb127b7495dc8f7bb0b3ca1437bd24ef2b6eabdf66';$fwUrl=$url}
        '02E6' {$service='mt7612US';$inf='mt7612us.inf';$catalog='mt7612us.cat';$hash='e6388a27a75756920de73af2468e3ad55d7afef59abc3a0b508094e091d19f08';$url=$base+'d/msdownload/update/driver/drvs/2015/12/20810869_8ce2975a7fbaa06bcfb0d8762a6275a1cf7c1dd3.cab';$fwFile='FW_ACC_00U.bin';$fwHash='080ce4091e53a4ef3e5fe29939f51fd91f46d6a88be6d67eb6e99a5723b3a223';$fwUrl=$base+'d/msdownload/update/driver/drvs/2017/03/2ea9591b-f751-442c-80ce-8f4692cdc67b_6b555a3a288153cf04aec6e03cba360afe2fce34.cab'}
        '02F9' {$service='mt7612US_bc';$inf='mt7612us_CL.inf';$catalog='mt7612us_bc.cat';$hash='90dd91fb67460d387407fd8109c0e7d0f18f4b659be0f62db858a1849ead2ee0';$url=$base+'c/msdownload/update/driver/drvs/2017/06/1dbd7cb4-53bc-4857-a5b0-5955c8acaf71_9081931e7d664429a93ffda0db41b7545b7ac257.cab';$fwFile='FW_ACC_CL.bin';$fwHash='0023a7bae02974834500c665a281e25b1ba52c9226c84989f9084fa5ce591d9b';$fwUrl=$url}
        '091E' {$service='mt7612US_bc';$inf='mt7612us_BR.inf';$catalog='mt7612us_bc.cat';$hash='d3d660859611c734d71739590ff4cc5940e061b816a10c5eaa70187645183ccb';$url=$base+'c/msdownload/update/driver/drvs/2018/09/e5339a2a-0cbf-4100-ae09-81dab77d8ab2_56ceef39e5f673aa1ea7dd3c17e71b5bd2add2f7.cab';$fwFile='FW_ACC_BR.bin';$fwHash='e2710daf81e7b36d35985348f68a81d18bc537a2b0c508ffdfde6ac3eae1bad7';$fwUrl=$base+'d/msdownload/update/driver/drvs/2017/08/aeff215c-3bc4-4d36-a3ea-e14bfa8fa9d2_e58550c4f74a27e51e5cb6868b10ff633fa77164.cab'}
        default {throw 'Adapter package metadata is missing.'}
    }
    return [pscustomobject]@{Model=$model;Service=$service;Inf=$inf;Catalog=$catalog;Hash=$hash;Url=$url;Section='MTWLAN.ndi';FirmwareFile=$fwFile;FirmwareHash=$fwHash;FirmwareUrl=$fwUrl;FirmwareLocalName=('xone_dongle_'+$model.ToLowerInvariant()+'.bin')}
}
function Test-XoneStockBinding($State){
    if(-not $State -or -not (Test-XoneAdapterInstance $State.InstanceId)){return $false}
    if($State.BackupInfSHA256 -and [string]$State.BackupInfSHA256 -notmatch '^[a-fA-F0-9]{64}$'){return $false}
    $package=Get-XoneAdapterPackage $State.InstanceId
    return $State.Service -eq $package.Service -and $State.InfName -match '^oem\d+\.inf$' -and $State.Section -eq $package.Section
}
function Get-XoneRecoveryBackupRoot([string]$Root,$State){
    $base=Join-Path $Root 'work/driver-backup'
    if($State.BackupInfSHA256){
        if([string]$State.BackupInfSHA256 -notmatch '^[a-fA-F0-9]{64}$'){throw 'Invalid driver recovery package hash.'}
        return (Join-Path $base ([string]$State.BackupInfSHA256).ToLowerInvariant())
    }
    return $base
}
function Resolve-XoneAdapterInstance([string]$InstanceId=''){
    if($InstanceId){
        if(-not (Test-XoneAdapterInstance $InstanceId)){throw 'Unsupported Xbox Wireless Adapter instance. Supported IDs: 045E:02FE, 02E6, 02F9, 091E.'}
        $device=Get-PnpDevice -InstanceId $InstanceId -PresentOnly -ErrorAction Stop
        if(-not $device){throw 'The selected adapter is not connected.'}
        return $InstanceId
    }
    $taskAdapters=@(Get-PnpDevice -PresentOnly | Where-Object {Test-XoneAdapterInstance $_.InstanceId})
    if(-not $taskAdapters.Count){throw 'No supported Xbox Wireless Adapter was found. Connect an adapter (045E:02FE, 02E6, 02F9 or 091E) and retry.'}
    if($taskAdapters.Count -gt 1){throw 'More than one Xbox Wireless Adapter is connected. Disconnect the extra adapter and retry.'}
    return $taskAdapters[0].InstanceId
}
function Read-XoneDeviceConfig([string]$Path,[switch]$AllowEmpty){
    if(-not [IO.File]::Exists($Path)){throw 'Create config/devices.local.json first; see README.md and config/devices.example.json.'}
    $taskConfig=[IO.File]::ReadAllText($Path) | ConvertFrom-Json
    if($taskConfig.Version -ne 1){throw 'Unsupported device configuration version.'}
    $taskEntries=@($taskConfig.Devices)
    if(($taskEntries.Count -lt 1 -and -not $AllowEmpty) -or $taskEntries.Count -gt 3){throw 'Configure between one and three radio devices.'}
    $taskNames=@{};$taskMacs=@{};$taskProfiles=@{};$taskIndex=0;$taskDevices=@()
    $taskAutomatic=[bool]$taskConfig.AutoDetect
    foreach($taskEntry in $taskEntries){
        $taskName=[string]$taskEntry.Name
        $taskMac=([string]$taskEntry.Mac -replace '[:-]','').ToLowerInvariant()
        $taskProfile=[string]$taskEntry.Profile
        if($taskName -notmatch '^[a-z][a-z0-9-]{0,23}$' -or $taskNames.ContainsKey($taskName)){throw 'Each device needs a unique lowercase name (letters, digits, hyphens).'}
        if($taskMac -notmatch '^[0-9a-f]{12}$' -or ((-not $taskAutomatic -or $taskMac -ne '000000000000') -and ($taskMac -eq '000000000000' -or $taskMacs.ContainsKey($taskMac)))){throw 'Each device needs a unique six-byte radio MAC address.'}
        if($taskProfile -notin @('headset-0b32-usb.json','headset-0b17-usb.json','controller-0b12-usb.json')){throw 'Only the three captured device profiles are supported.'}
        if($taskProfiles.ContainsKey($taskProfile)){throw 'This preview supports one device per profile; duplicate virtual serials are not supported.'}
        $taskProfiles[$taskProfile]=$true
        $taskNames[$taskName]=$true;$taskMacs[$taskMac]=$true
        $taskDevices+=@{Name=$taskName;Mac=$taskMac;ProfileName=$taskProfile;Audio=$taskProfile.StartsWith('headset-');UsbPort=(33240+2*$taskIndex);RadioPort=(33241+2*$taskIndex);StatusName=('usb-gip-'+$taskName+'-radio-status.json')}
        $taskIndex++
    }
    $taskBackend=if($taskConfig.BridgeBackend){[string]$taskConfig.BridgeBackend}else{'python'}
    if($taskBackend -notin @('python','cpp')){throw 'BridgeBackend must be python or cpp.'}
    return [pscustomobject]@{AdapterInstanceId=[string]$taskConfig.AdapterInstanceId;Devices=$taskDevices;BridgeBackend=$taskBackend}
}
