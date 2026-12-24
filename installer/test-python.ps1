# Checks that embedded Python runs in isolation and claude-board returns JSON without WSL.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$python = Join-Path $root 'runtime\python\python.exe'
$board = Join-Path $root 'bin\claude-board'
$temp = Join-Path $root ("runtime\Тест Python " + [guid]::NewGuid())
New-Item -ItemType Directory -Path $temp | Out-Null
try {
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = $python
    $info.WorkingDirectory = $temp
    $info.UseShellExecute = $false
    $vars = $info.EnvironmentVariables
    $vars['USERPROFILE'] = $vars['HOME'] = $vars['LOCALAPPDATA'] = $temp
    $vars['PYTHONUTF8'] = '1'
    $vars['PYTHONPATH'] = $vars['PYTHONHOME'] = $temp

    # Shadow wsl.exe with an invalid executable so CreateProcess fails locally.
    [IO.File]::WriteAllText((Join-Path $temp 'wsl.exe'), 'disabled')
    $vars['PATH'] = $temp
    $info.Arguments = '-c "import sys, sqlite3, ssl, http.server, subprocess, json, os; assert sys.flags.isolated and sys.flags.no_site and sys.flags.ignore_environment; assert os.getcwd() not in sys.path; json.loads(subprocess.check_output([sys.executable, sys.argv[1], ''--json''], timeout=30))" "' + $board + '"'
    $run = [Diagnostics.Process]::Start($info)
    $run.WaitForExit()
    if ($run.ExitCode) { throw "Embedded Python test failed ($($run.ExitCode))" }
    'ok'
} finally {
    Remove-Item -LiteralPath $temp -Recurse -Force
}
