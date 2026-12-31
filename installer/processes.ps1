# Finds programs running from the installed folder, and stops them only after the user agreed in the installer.
# Rules learned in Video Descriptor:
# - Only executables inside the folder count. An editor or a browser that opened a file from it is not ours.
# - The browser that started the installer may itself be started by the program, so ancestors are not skipped.
# - What gets stopped is exactly what the user saw: same id, path and start time.
# Exit codes: 0 nothing runs, 64 something runs.
param([Parameter(Mandatory)][string]$Root, [Parameter(Mandatory)][string]$Snapshot, [switch]$Stop)
$ErrorActionPreference = 'Stop'
$prefix = [IO.Path]::GetFullPath($Root).TrimEnd('\') + '\'

function Find-Running {
    foreach ($process in Get-Process) {
        try { $path = $process.Path; $started = $process.StartTime.Ticks } catch { continue } # Belongs to Windows or is gone.
        if (-not $path -or -not $path.StartsWith($prefix, 'OrdinalIgnoreCase')) { continue }
        if ($process.ProcessName -match '^unins\d+$') { continue } # The uninstaller that is asking.
        [pscustomobject]@{ Process = $process; Line = '{0}|{1}|{2}' -f $process.Id, $started, $path }
    }
}

# Architects begun by an older version run their tools from here: board/architect.py <data>\leads\<beginning of the token>.json. They are told by name.
function Find-Lead($Id) {
    $line = "$((Get-CimInstance Win32_Process -Filter "ProcessId=$Id" -ErrorAction SilentlyContinue).CommandLine)"
    if ($line -notmatch '[\\/]architect\.py"?\s+"?([^"]+\.json)"?\s*$') { return }
    $paper = $Matches[1]
    try {
        $token = [IO.Path]::GetFileNameWithoutExtension($paper)
        $leads = [IO.File]::ReadAllText((Join-Path (Split-Path (Split-Path $paper)) 'board-leads.json')) | ConvertFrom-Json
        $title = "$(($leads | Where-Object { "$($_.token)".StartsWith($token) } | Select-Object -First 1).title)" -replace '\s+', ' '
    } catch { $title = '' }
    if ($title) { $title } else { "PID $Id" }
}

$running = @(Find-Running)
if ($Stop) {
    $seen = @(Get-Content -LiteralPath $Snapshot -Encoding UTF8)
    if ($running | Where-Object { $seen -notcontains $_.Line }) { exit 64 } # Something new: ask again.
    # The program listens for this even while it has no window.
    foreach ($item in $running) {
        try { $leave = [Threading.EventWaitHandle]::OpenExisting("Local\BusyEyebright.Exit.$($item.Process.Id)"); [void]$leave.Set(); $leave.Dispose() } catch { }
    }
    $deadline = (Get-Date).AddSeconds(15)
    while (@(Find-Running).Count -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 300 }
    foreach ($item in @(Find-Running | Where-Object { $seen -contains $_.Line })) {
        try { $item.Process.Kill(); [void]$item.Process.WaitForExit(10000) } catch { }
    }
    $running = @(Find-Running)
}
[IO.File]::WriteAllLines($Snapshot, [string[]]@($running | ForEach-Object { $_.Line }))
$names = @()
$leads = @()
foreach ($item in $running) {
    $lead = if ($item.Process.ProcessName -eq 'python') { Find-Lead $item.Process.Id }
    if ($lead) { $leads += $lead } else { $names += "$($item.Process.ProcessName) (PID $($item.Process.Id))" }
}
[IO.File]::WriteAllLines("$Snapshot.names", [string[]]$names)
[IO.File]::WriteAllLines("$Snapshot.leads", [string[]]@($leads | Select-Object -Unique), (New-Object Text.UTF8Encoding($true))) # Setup knows UTF-8 by its mark.
if ($running.Count) { exit 64 }
exit 0
