# Starts or stops the installed engine's Windows service and waits for it (test branch only).
# Usage: service.ps1 start|stop   ($env:OIE_SERVICE and $env:OIE_HOME come from the install step)
param([Parameter(Mandatory = $true)][ValidateSet('start', 'stop')][string]$Action)
$ErrorActionPreference = 'Stop'
$started = Get-Date

function Get-EngineProcesses {
    Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($env:OIE_HOME + '\', [StringComparison]::OrdinalIgnoreCase) }
}

function Test-Port {
    $client = New-Object System.Net.Sockets.TcpClient
    try { $client.Connect('127.0.0.1', 8443); return $true } catch { return $false } finally { $client.Dispose() }
}

if ($Action -eq 'start') {
    Start-Service -Name $env:OIE_SERVICE
    (Get-Service -Name $env:OIE_SERVICE).WaitForStatus('Running', '00:03:00')
    "service: $((Get-Service -Name $env:OIE_SERVICE).Status)"
    Get-EngineProcesses | ForEach-Object { "process $($_.ProcessId): $($_.ExecutablePath)" }
    for ($i = 0; $i -lt 300 -and -not (Test-Port); $i++) { Start-Sleep -Seconds 2 }
    if (-not (Test-Port)) { throw 'the engine did not open port 8443' }
    "started: port 8443 open after $([int]((Get-Date) - $started).TotalSeconds) s"
} else {
    Stop-Service -Name $env:OIE_SERVICE -Force
    (Get-Service -Name $env:OIE_SERVICE).WaitForStatus('Stopped', '00:05:00')
    "service: $((Get-Service -Name $env:OIE_SERVICE).Status) after $([int]((Get-Date) - $started).TotalSeconds) s"
    for ($i = 0; $i -lt 300 -and (Get-EngineProcesses); $i++) { Start-Sleep -Seconds 1 }
    $left = @(Get-EngineProcesses)
    if ($left.Count -gt 0) { $left | ForEach-Object { "still running $($_.ProcessId): $($_.ExecutablePath)" }; throw 'engine processes are still running' }
    "stopped: no process from $env:OIE_HOME after $([int]((Get-Date) - $started).TotalSeconds) s"
}
