"""Windows Bluetooth enumeration and actions for the Control Center."""
import base64
import json

_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$radioType = [Windows.Devices.Radios.Radio, Windows.System.Devices, ContentType=WindowsRuntime]
$accessType = [Windows.Devices.Radios.RadioAccessStatus, Windows.System.Devices, ContentType=WindowsRuntime]
$stateType = [Windows.Devices.Radios.RadioState, Windows.System.Devices, ContentType=WindowsRuntime]
$deviceType = [Windows.Devices.Enumeration.DeviceInformation, Windows.Devices.Enumeration, ContentType=WindowsRuntime]
$collectionType = [Windows.Devices.Enumeration.DeviceInformationCollection, Windows.Devices.Enumeration, ContentType=WindowsRuntime]
$kindType = [Windows.Devices.Enumeration.DeviceInformationKind, Windows.Devices.Enumeration, ContentType=WindowsRuntime]
$pairType = [Windows.Devices.Enumeration.DevicePairingResult, Windows.Devices.Enumeration, ContentType=WindowsRuntime]
$unpairType = [Windows.Devices.Enumeration.DeviceUnpairingResult, Windows.Devices.Enumeration, ContentType=WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and
    $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
} | Select-Object -First 1
function AwaitResult($operation, [type]$type, $timeout = 12000) {
    $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation))
    if (-not $task.Wait($timeout)) { throw 'Bluetooth operation timed out' }
    return ,$task.GetAwaiter().GetResult()
}
$request = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('__REQUEST__')) | ConvertFrom-Json
$radios = AwaitResult ($radioType::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[object]].GetGenericTypeDefinition().MakeGenericType($radioType))
$bluetooth = @($radios | Where-Object Kind -eq Bluetooth)
$result = ''
if ($request.action -eq 'radio') {
    $result = [string](AwaitResult ($radioType::RequestAccessAsync()) $accessType)
    if ($result -eq 'Allowed') {
        foreach ($radio in $bluetooth) {
            $result = [string](AwaitResult ($radio.SetStateAsync($stateType::Parse($stateType, $request.value))) $accessType)
            if ($result -ne 'Allowed') { break }
        }
    }
}
$enabled = @($bluetooth | Where-Object State -eq On).Count -gt 0
$devices = @()
if ($enabled -and $request.action -eq 'pair') {
    $device = AwaitResult ($deviceType::CreateFromIdAsync(
        $request.value, [string[]]@(), $kindType::AssociationEndpoint)) $deviceType
    if ($null -ne $device) {
        $pairing = AwaitResult ($device.Pairing.PairAsync()) $pairType 60000
        $result = [string]$pairing.Status
    } else {
        $result = 'NotFound'
    }
}
if ($request.action -eq 'unpair') {
    # Pareados conhecidos chegam pelo endereço (12 dígitos hex); os da busca, pelo id do Windows.
    $device = $null
    if ($request.value -match '^[0-9a-fA-F]{12}$') {
        $btType = [Windows.Devices.Bluetooth.BluetoothDevice, Windows.Devices.Bluetooth, ContentType=WindowsRuntime]
        $bt = AwaitResult ($btType::FromBluetoothAddressAsync([Convert]::ToUInt64($request.value, 16))) $btType 15000
        if ($null -ne $bt) { $device = $bt.DeviceInformation }
    } else {
        $device = AwaitResult ($deviceType::CreateFromIdAsync(
            $request.value, [string[]]@(), $kindType::AssociationEndpoint)) $deviceType
    }
    if ($null -ne $device) {
        $result = [string](AwaitResult ($device.Pairing.UnpairAsync()) $unpairType 20000).Status
    } else {
        $result = 'NotFound'
    }
}
if ($enabled -and $request.action -eq 'list') {
    $selector = 'System.Devices.Aep.ProtocolId:="{e0cbf06c-cd8b-4647-bb8a-263b43f0f974}" OR System.Devices.Aep.ProtocolId:="{bb7bb05e-5972-42b5-94fc-76eaa7084d49}"'
    $properties = [string[]]@('System.Devices.Aep.IsConnected', 'System.Devices.Aep.ContainerId')
    $found = AwaitResult ($deviceType::FindAllAsync($selector, $properties, $kindType::AssociationEndpoint)) $collectionType 40000
    $devices = @(foreach ($device in $found) {
        $connected = [bool]$device.Properties['System.Devices.Aep.IsConnected']
        if ($device.Name -and ($connected -or $device.Pairing.IsPaired -or $device.Pairing.CanPair)) {
            @{
                id = $device.Id
                group = [string]$device.Properties['System.Devices.Aep.ContainerId']
                name = $device.Name
                connected = $connected
                paired = $device.Pairing.IsPaired
            }
        }
    })
}
@{
    enabled = $enabled
    available = $bluetooth.Count -gt 0
    controllable = @($bluetooth | Where-Object State -in On, Off).Count -gt 0
    devices = $devices
    result = $result
} | ConvertTo-Json -Depth 4 -Compress
"""


def bluetooth_command(action, value=""):
    request = json.dumps({"action": action, "value": value}).encode("utf-8")
    script = _SCRIPT.replace("__REQUEST__", base64.b64encode(request).decode("ascii"))
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    return ["-NoProfile", "-Mta", "-EncodedCommand", encoded]
