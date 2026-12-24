# Started by the program. It waits until exactly that process has left, then runs the checked installer.
$ErrorActionPreference = 'Stop'
$file = $env:APP_UPDATE_FILE
$root = $env:APP_UPDATE_ROOT
$exe = Join-Path $root 'app\BusyEyebright.exe'
$receipt = $env:APP_UPDATE_RECEIPT
$tag = $env:APP_UPDATE_TAG
$demo = $env:APP_UPDATE_DEMO -eq '1'
$lease = $null
$failure = 'Worker'
$committed = $false
$parentExited = $false

function Receipt($state) {
    [IO.File]::WriteAllLines("$receipt.new", [string[]]@($tag, $state, "$PID"))
    Move-Item -LiteralPath "$receipt.new" -Destination $receipt -Force
}

function Launch($path, $arguments) {
    $start = New-Object Diagnostics.ProcessStartInfo
    $start.FileName = $path
    $start.Arguments = $arguments
    $start.WorkingDirectory = $root
    $start.UseShellExecute = $false
    [Diagnostics.Process]::Start($start)
}

try {
    $parent = [Diagnostics.Process]::GetProcessById([int]$env:APP_UPDATE_PARENT)
    if ($parent.MainModule.FileName -ne $env:APP_UPDATE_PARENT_EXE) { throw 'Parent' }
    $null = $parent.Handle
    $failure = 'VerifyBeforeLaunch'
    $lease = [IO.File]::Open($file, 'Open', 'Read', 'Read')
    if ($lease.Length -le 0 -or $lease.Length -gt 1GB) { throw 'Size' }
    $digest = [Security.Cryptography.SHA256]::Create()
    try { $actual = [BitConverter]::ToString($digest.ComputeHash($lease)).Replace('-', '') }
    finally { $digest.Dispose() }
    if ($actual -cne $env:APP_UPDATE_HASH) {
        $lease.Dispose()
        $lease = $null
        Remove-Item -LiteralPath $file
        throw 'Hash'
    }
    [Console]::WriteLine('READY')
    if ([Console]::ReadLine() -cne 'GO') { return }
    $failure = 'Receipt'
    Receipt 'Pending'
    $committed = $true
    [Console]::WriteLine('GO')
    if ([Console]::ReadLine() -cne 'EXIT') {
        Remove-Item -LiteralPath $receipt
        return
    }
    $failure = 'WindowExit'
    if (-not $parent.WaitForExit(90000)) { throw 'Still running' }
    $parentExited = $true
    $failure = 'Launch'
    $arguments = '/SILENT /SUPPRESSMSGBOXES /NORESTART /SP- /RELAUNCH=1 /DIR="' + $root + '"'
    if ($demo) { $arguments += ' /DEMO=1' }
    $setup = Launch $file $arguments
    $failure = 'Install'
    try {
        $setup.WaitForExit()
        if ($setup.ExitCode -eq 7) { $failure = 'OtherCopy' }
        if ($setup.ExitCode -ne 0) { throw 'Setup' }
    }
    finally { $setup.Dispose() }
    $lease.Dispose()
    $lease = $null
    Remove-Item -LiteralPath $file -ErrorAction SilentlyContinue
}
catch {
    if ($committed) {
        Receipt $failure
        if ($parentExited -and (Test-Path -LiteralPath $exe) -and
            -not (Get-Process BusyEyebright -ErrorAction SilentlyContinue | Where-Object Path -eq $exe)) {
            $again = Launch $exe $(if ($demo) { '--demo' } else { '' })
            $again.Dispose()
        }
    }
    try { [Console]::WriteLine($failure) } catch { } # The old window may have closed its pipe.
}
finally {
    if ($lease) { $lease.Dispose() }
    if ($parent) { $parent.Dispose() }
}
