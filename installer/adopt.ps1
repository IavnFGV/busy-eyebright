# Runs a command of the installed board for the installer: adopt moves the old board here, release says goodbye.
# The board answers with one line of JSON. The installer reads plain lines, so this file writes them (UTF-8 with BOM):
#   1. done or failed   2. the words of the board, may be empty   3. everything it said, for the log
# Exit codes: 0 done, 1 failed. Nothing is deleted here in any case.
param([Parameter(Mandatory)][string]$Program, [Parameter(Mandatory)][string]$Data, [Parameter(Mandatory)][string]$Answer,
    [ValidateSet('adopt', 'release')][string]$Do = 'adopt', [ValidateSet('ru', 'en')][string]$Lang = 'ru', [int]$Wait = 300)
$ErrorActionPreference = 'Stop'
$done = $false
$reason = ''
$said = ''
$process = $null
try {
    $utf8 = New-Object Text.UTF8Encoding($false)
    $start = New-Object Diagnostics.ProcessStartInfo (Join-Path $Program 'python\python.exe')
    # The embedded Python ignores PYTHONUTF8, only the option works.
    $start.Arguments = '-B -X utf8 "{0}" --{1} --lang {3} --data "{2}"' -f (Join-Path $Program 'service\bin\claude-board'), $Do, $Data.TrimEnd('\'), $Lang
    $start.WorkingDirectory = $Program
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $start.RedirectStandardInput = $start.RedirectStandardOutput = $start.RedirectStandardError = $true
    $start.StandardOutputEncoding = $start.StandardErrorEncoding = $utf8
    # From PowerShell 7 this variable would hide the built-in commands from the PowerShell that the board starts.
    $start.EnvironmentVariables.Remove('PSModulePath')
    $process = [Diagnostics.Process]::Start($start)
    $process.StandardInput.Close()
    $output = $process.StandardOutput.ReadToEndAsync() # Both at once, or a full pipe stops the board.
    $errors = $process.StandardError.ReadToEndAsync()
    if (-not $process.WaitForExit($Wait * 1000)) {
        $process.Kill()
        $said = "no answer in $Wait seconds"
    }
    else {
        # A program that the board has started may still hold the pipe.
        if ($output.Wait(5000)) { $said = $output.Result }
        $line = $said -split '\r?\n' | Where-Object { $_.Trim().StartsWith('{') } | Select-Object -Last 1
        $reply = $null
        if ($line) { try { $reply = $line | ConvertFrom-Json } catch { } }
        if ($reply -and $reply.problem) { $reason = "$($reply.problem)" -replace '\s+', ' ' }
        $done = $process.ExitCode -eq 0 -and $(if ($reply) { $reply.ok -eq $true } else { $Do -eq 'release' })
        $said += "`nexit code $($process.ExitCode)"
        if (-not $done -and $errors.Wait(5000)) { $said += "`n" + $errors.Result }
    }
}
catch { $said += "`n" + $_.Exception.Message }
finally { if ($process) { $process.Dispose() } }
$lines = @($(if ($done) { 'done' } else { 'failed' }), $reason) + @($said -split '\r?\n' | Where-Object { $_.Trim() })
[IO.File]::WriteAllLines($Answer, [string[]]$lines, (New-Object Text.UTF8Encoding($true)))
if ($done) { exit 0 }
exit 1
