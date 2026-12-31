# Moves an old board, installs the program, updates it to the next build and removes it, for real.
# Only for a disposable Windows: GitHub Actions, Windows Sandbox, or with -ThisComputerIsDisposable.
# The home, the chats and the data are trial ones, but the task claude-board, port 8770 and the Run key are those of the computer.
# Nothing is stopped except what this script started.
param([string]$SetupPath, [string]$NextSetup, [switch]$ThisComputerIsDisposable)
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -and $env:USERNAME -ne 'WDAGUtilityAccount' -and -not $ThisComputerIsDisposable) {
    throw 'This test really installs the program and removes the old board. It runs only in GitHub Actions or in Windows Sandbox. For another disposable computer: -ThisComputerIsDisposable'
}
$root = Split-Path $PSScriptRoot
if (-not $SetupPath) { $SetupPath = "$root\dist\*-setup.exe" }
if (-not $NextSetup) { $NextSetup = "$root\dist\next\*-setup.exe" }
$setup = (Get-Item $SetupPath).FullName
$next = (Get-Item $NextSetup).FullName
function Get-Version($file) { [IO.Path]::GetFileName($file) -replace '^BusyEyebright-(.+)-win-x64-setup\.exe$', '$1' }
if ((Get-Version $setup) -eq (Get-Version $next)) { throw 'Two different builds are required' }

# Someone lives here: these refusals have no switch.
$runKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
# The comma keeps one answer in its list: Windows PowerShell does not count a single process or task.
function Find-Task { , @(Get-ScheduledTask | Where-Object TaskName -eq 'claude-board') }
function Test-Port($Port) { @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue).Count -gt 0 }
if (Test-Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{6E1D4C52-9A37-4B0F-8D26-73C5E0B1F9A4}_is1') { throw 'The program is installed on this computer. The test would replace it.' }
if (Get-ItemProperty $runKey -Name BusyEyebright -ErrorAction SilentlyContinue) { throw 'Autostart is already taken.' }
if ((Find-Task).Count) { throw 'This computer has its own task claude-board.' }
if (Test-Port 8770) { throw 'Port 8770 is taken, perhaps by a live board.' }

$work = Join-Path ([IO.Path]::GetTempPath()) ('busy-eyebright-' + [guid]::NewGuid().ToString('N'))
$app = Join-Path $work ((-join [char[]](0x41F, 0x440, 0x43E, 0x432, 0x435, 0x440, 0x43A, 0x430)) + ' 1') # A Russian name with a space.
$exe = "$app\app\BusyEyebright.exe"
$snapshot = "$work\running.txt"
$names = 'Busy Eyebright', (-join [char[]](0x41E, 0x447, 0x430, 0x43D, 0x43A, 0x430)) # The language of Windows decides.
$homeFolder = "$work\home"
$menu = "$homeFolder\AppData\Roaming\Microsoft\Windows\Start Menu\Programs" # Windows looks for it from USERPROFILE, and that is the trial one.
$oldData = "$homeFolder\.claude\support-kit"
$data = "$work\data\busy-eyebright"
$links = "$homeFolder\.claude\skills\board", "$homeFolder\.codex\skills\board"
$before = @{}
foreach ($name in 'USERPROFILE', 'HOME', 'LOCALAPPDATA') { $before[$name] = [Environment]::GetEnvironmentVariable($name) }
$window = $worker = $oldBoard = $lock = $helper = $taken = $architect = $older = $dialog = $null
Add-Type 'using System; using System.Runtime.InteropServices; public static class Hang {
    [DllImport("ntdll.dll")] public static extern int NtSuspendProcess(IntPtr process);
    [DllImport("ntdll.dll")] public static extern int NtResumeProcess(IntPtr process); }
public static class Asked {
    delegate bool Each(IntPtr window, IntPtr data);
    [DllImport("user32.dll")] static extern bool EnumWindows(Each each, IntPtr data);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr window);
    [DllImport("user32.dll")] static extern int GetWindowThreadProcessId(IntPtr window, out int process);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr window, System.Text.StringBuilder name, int size);
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr window, int message, IntPtr button, IntPtr data);
    /// The open question of a process, zero when there is none.
    public static IntPtr Find(int process) {
        IntPtr found = IntPtr.Zero;
        EnumWindows((window, data) => {
            int owner; var name = new System.Text.StringBuilder(64);
            GetWindowThreadProcessId(window, out owner);
            if (owner == process && IsWindowVisible(window) && GetClassName(window, name, 64) > 0 && name.ToString() == "#32770") found = window;
            return found == IntPtr.Zero;
        }, IntPtr.Zero);
        return found;
    }
    public static void Press(IntPtr window, int button) { PostMessage(window, 0x466, (IntPtr)button, IntPtr.Zero); } // TDM_CLICK_BUTTON
}'
$ourTask = $false
$utf8 = New-Object Text.UTF8Encoding($false)
# With the UTF-8 code page Windows PowerShell starts the input of every program with a byte order mark.
[Console]::InputEncoding = $utf8

function Check($Condition, $What) { if (-not $Condition) { throw "FAILED: $What" }; Write-Host "ok  $What" }
function Write-Text($Path, $Text) { [void](New-Item (Split-Path $Path) -ItemType Directory -Force); [IO.File]::WriteAllText($Path, $Text, $utf8) }
function Read-Text($Path) { [IO.File]::ReadAllText($Path) }
function Wait-For([scriptblock]$Condition, $Seconds) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while (-not (& $Condition) -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 500 }
    [bool](& $Condition)
}
function Run($File, $Arguments) {
    # Not -Wait: it would also wait for the program that the installer starts.
    $process = Start-Process $File -ArgumentList $Arguments -PassThru
    $null = $process.Handle # Without it the exit code is lost.
    if (-not $process.WaitForExit(300000)) { throw "$File does not finish" }
    $process.ExitCode
}
function Install($File) { Run $File @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-', "/LOG=`"$work\setup.log`"", "/DIR=`"$app`"") }
function Guard($More = @()) {
    Run 'powershell.exe' (@('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$app\installer\processes.ps1`"", '-Root', "`"$app`"", '-Snapshot', "`"$snapshot`"") + $More)
}
# The answer of the board to --adopt, as Setup has written it to its log.
function Read-Move {
    $line = Get-Content "$work\setup.log" -Encoding UTF8 | Where-Object { $_ -match 'adopt: (\{.*\})\s*$' } | Select-Object -Last 1
    if ($line -match 'adopt: (\{.*\})\s*$') { $Matches[1] | ConvertFrom-Json }
}
function Invoke-Python($Code, $File) { $Code | & $python - $File; if ($LASTEXITCODE) { throw 'Python failed' } }
function Read-Trial($File) { Invoke-Python 'import sqlite3, sys; print(sqlite3.connect(sys.argv[1]).execute("SELECT value FROM meta WHERE name=''trial''").fetchone()[0])' $File }
function Test-Link($Link, $Target) {
    $item = Get-Item -LiteralPath $Link -Force -ErrorAction SilentlyContinue
    $item -and $item.LinkType -and [IO.Path]::GetFullPath("$($item.Target)").TrimEnd('\') -eq $Target
}
# The board that belongs to the window: Python from the installed folder.
function Find-Board { , @(Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.ExecutablePath -eq "$app\app\python\python.exe" -and $_.CommandLine -match '--child' }) }
function Wait-Board($What) {
    [void](Wait-For { (Find-Board).Count } 60)
    $boards = Find-Board
    Check ($boards.Count -eq 1) $What
    $boardId = $boards[0].ProcessId
    [void](Wait-For { @(Get-NetTCPConnection -OwningProcess $boardId -State Listen -ErrorAction SilentlyContinue).Count } 60)
    $port = @(Get-NetTCPConnection -OwningProcess $boardId -State Listen)[0].LocalPort
    $script:state = $null
    [void](Wait-For { try { $script:state = Invoke-RestMethod "http://127.0.0.1:$port/api/state" -TimeoutSec 10 } catch { }; $script:state -and $script:state.ready } 120)
    Check ($script:state -and $script:state.ready) 'the board inside answers'
}
function Wait-Window($Process, $What) {
    [void](Wait-For { $Process.Refresh(); $Process.HasExited -or $Process.MainWindowHandle -ne [IntPtr]::Zero } 40)
    Check (-not $Process.HasExited -and $Process.MainWindowHandle -ne [IntPtr]::Zero) $What
}
# By itself the program shows only the flower near the clock, a second start shows the window of the first.
function Show-Window($Process) {
    $again = Start-Process $exe -PassThru
    $null = $again.Handle
    Check ($again.WaitForExit(20000) -and $again.ExitCode -eq 0) 'a second start does not stay'
    Wait-Window $Process 'and shows the window of the first'
}
function Start-Eyebright {
    $process = Start-Process $exe -PassThru
    $null = $process.Handle
    Wait-Board 'the program starts its board'
    Show-Window $process
    $process
}
# As the cross does. A hint near the clock is a window too, so it gets time to go away.
function Hide-Window($Process) {
    Start-Sleep 3
    $Process.Refresh()
    [void]$Process.CloseMainWindow()
    [void](Wait-For { $Process.Refresh(); $Process.HasExited -or $Process.MainWindowHandle -eq [IntPtr]::Zero } 10)
    Check (-not $Process.HasExited -and $Process.MainWindowHandle -eq [IntPtr]::Zero) 'the cross only hides the window'
}
# Nobody touches the program and its window is hidden: less than 1 % of one core. The board is counted apart.
function Measure-Rest($Process) {
    Start-Sleep 20
    $Process.Refresh()
    $first = $Process.TotalProcessorTime.TotalMilliseconds
    $clock = [Diagnostics.Stopwatch]::StartNew()
    Start-Sleep 60
    $Process.Refresh()
    $spent = $Process.TotalProcessorTime.TotalMilliseconds - $first
    $share = 100 * $spent / $clock.Elapsed.TotalMilliseconds
    Write-Host ('at rest for a minute: {0:0} ms of the processor, {1:0.000} % of one core' -f $spent, $share)
    Check ($share -lt 1) 'at rest it takes less than 1 % of one core'
}
# Closing the window only hides it: the program lives near the clock.
function Leave($Process, $What, [switch]$WithoutBoard) {
    $leave = [Threading.EventWaitHandle]::OpenExisting("Local\BusyEyebright.Exit.$($Process.Id)")
    [void]$leave.Set()
    $leave.Dispose()
    Check ($Process.WaitForExit(15000)) $What
    if (-not $WithoutBoard) { Check (Wait-For { -not (Find-Board).Count } 15) 'and takes its board with it' }
}
# The server of an architect as its chat starts it: from its paper, with lines of JSON.
function Start-Architect($Command, $Arguments) {
    $start = New-Object Diagnostics.ProcessStartInfo $Command
    $start.Arguments = ($Arguments | ForEach-Object { "`"$_`"" }) -join ' '
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $start.RedirectStandardInput = $start.RedirectStandardOutput = $true
    $start.StandardOutputEncoding = $utf8
    $start.WorkingDirectory = $work
    [Diagnostics.Process]::Start($start)
}
function Send-Call($Process) { $Process.StandardInput.WriteLine('{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"state","arguments":{}}}'); $Process.StandardInput.Flush() }
function Test-Answer($Process) {
    $line = $Process.StandardOutput.ReadLineAsync()
    if (-not $line.Wait(200000)) { return $false }
    Write-Host "    $($line.Result)"
    $told = ($line.Result | ConvertFrom-Json).result
    -not $told.isError -and ($told.content[0].text | ConvertFrom-Json).goal -eq $leadTitle
}
# Setup as the updates window starts it, with an architect of an older version at work: it asks.
function Start-Update {
    $process = Start-Process $next -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-', '/RELAUNCH=1', "/LOG=`"$work\setup.log`"", "/DIR=`"$app`"" -PassThru
    $null = $process.Handle
    $script:dialog = [IntPtr]::Zero
    [void](Wait-For { Get-Process | Where-Object { $_.ProcessName -like 'BusyEyebright-*setup.tmp' } | ForEach-Object { if ($script:dialog -eq [IntPtr]::Zero) { $script:dialog = [Asked]::Find($_.Id) } }; $script:dialog -ne [IntPtr]::Zero } 60)
    Check ($script:dialog -ne [IntPtr]::Zero) 'an update asks about the architect of an older version'
    $process
}
function Read-Worker { $line = $worker.StandardOutput.ReadLineAsync(); if (-not $line.Wait(60000)) { throw 'The updater did not answer' }; $line.Result }

$python = & "$PSScriptRoot\fetch-python.ps1" | Select-Object -Last 1
[void](New-Item "$homeFolder\.claude\skills", "$homeFolder\.codex\skills", "$work\data" -ItemType Directory -Force)
$env:USERPROFILE = $env:HOME = $homeFolder
$env:LOCALAPPDATA = "$work\data"
try {
    # The old board as install.ps1 left it: data, links, a hook of an even older version, a task and a running program.
    $mark = '{"id":"trial1","at":1790000000,"col":"later","title":"Old mark","project":"garden"}' + "`n"
    $titles = '{"garden":"Trial garden"}'
    Write-Text "$oldData\board.jsonl" $mark
    Write-Text "$oldData\board-projects.json" $titles
    Copy-Item "$root\board\prices.json" "$oldData\prices.json"
    Invoke-Python 'import sqlite3, sys; db = sqlite3.connect(sys.argv[1]); db.execute("CREATE TABLE meta(name TEXT PRIMARY KEY, value TEXT)"); db.execute("INSERT INTO meta VALUES(''trial'', ''7'')"); db.commit()' "$oldData\spending.db"
    Write-Text "$homeFolder\.claude\settings.json" '{"model":"trial","hooks":{"SessionStart":[{"hooks":[{"type":"command","command":"echo hi"},{"type":"command","command":"claude-board --background"}]}]}}'
    Write-Text "$homeFolder\.claude\skills\other\SKILL.md" 'A skill of somebody else'
    foreach ($link in $links) { [void](New-Item -ItemType Junction -Path $link -Target "$root\skills\board") }
    $do = New-ScheduledTaskAction -Execute $python -Argument "`"$root\bin\claude-board`" --watch --port 8770"
    $when = New-ScheduledTaskTrigger -AtLogOn -User ([Security.Principal.WindowsIdentity]::GetCurrent().Name)
    [void](Register-ScheduledTask -TaskName 'claude-board' -Action $do -Trigger $when)
    $ourTask = $true
    $oldBoard = Start-Process $python -ArgumentList "`"$root\bin\claude-board`"", '--watch', '--port', '8770' -WindowStyle Hidden -PassThru
    $null = $oldBoard.Handle
    Check (Wait-For { Test-Port 8770 } 60) 'the old board works'

    # A file that cannot be read: the move fails, and everything old is as it was.
    $lock = [IO.File]::Open("$oldData\board.jsonl", 'Open', 'ReadWrite', 'None')
    Check ((Install $setup) -eq 20) 'a failed move is reported by the exit code'
    $lock.Dispose()
    $lock = $null
    Check ((Get-Content "$work\setup.log" -Encoding UTF8) -match 'adopt: failed') 'and written to the log'
    Check ((Read-Text "$oldData\board.jsonl") -eq $mark -and (Read-Text "$oldData\board-projects.json") -eq $titles) 'the old data is whole'
    Check ((Read-Trial "$oldData\spending.db") -eq '7') 'the old spending is whole'
    Check (-not (Test-Path "$data\board.jsonl")) 'the new folder does not pretend to be ready'
    Check (Test-Path $exe) 'the program itself is installed'

    Check ((Install $setup) -eq 0) 'the second attempt installs silently'
    $move = Read-Move
    Check ($move -and $move.ok) 'and the old board has moved'
    Check ((Read-Text "$data\board.jsonl").Contains('"trial1"')) 'the marks are in the new folder'
    Check ((Read-Text "$data\board-projects.json") -eq $titles) 'and the names of the projects'
    Check ((Read-Trial "$data\spending.db") -eq '7') 'and the spending'
    Check (Test-Path "$data\prices.json") 'and the prices'
    Check ((Read-Text "$oldData\board.jsonl") -eq $mark) 'the old folder stays'
    Check ($move.backup -and (Test-Path -LiteralPath $move.backup)) 'there is a backup'
    Check (Wait-For { -not (Test-Port 8770) } 15) 'the old board is stopped'
    Check ($oldBoard.WaitForExit(20000)) 'and does not come back'
    Check (-not (Find-Task).Count) 'the old task is gone'
    $settings = Read-Text "$homeFolder\.claude\settings.json"
    Check ($settings -notmatch 'claude-board') 'the old hook is gone'
    Check ($settings -match 'echo hi' -and $settings -match '"trial"') 'other hooks and settings stay'
    foreach ($link in $links) { Check (Test-Link $link "$app\app\service\skills\board") "the skill is ours: $($link.Substring($homeFolder.Length))" }
    Check ((Get-ItemProperty $runKey).BusyEyebright -eq "`"$exe`"") 'it starts together with Windows, as the old board did'
    Check ((Get-Item $exe).VersionInfo.ProductVersion.StartsWith((Get-Version $setup))) 'the version is right'
    foreach ($file in 'licenses\Onest-OFL.txt', 'licenses\Python-LICENSE.txt', 'licenses\WebView2-LICENSE.txt', 'service\board\OFL.txt') { Check (Test-Path "$app\app\$file") "there is $file" }

    # A chat leaves a mark through the link.
    & $python "$($links[0])\mark.py" later --title 'New mark' --project garden | Out-Host
    Check ($LASTEXITCODE -eq 0 -and (Read-Text "$data\board.jsonl").Contains('New mark')) 'a chat writes to the new folder'
    Check ((Read-Text "$oldData\board.jsonl") -eq $mark) 'and not to the old one'

    $window = Start-Eyebright
    Hide-Window $window
    Measure-Rest $window

    # The first copy hangs: the second one does not keep silent.
    [void][Hang]::NtSuspendProcess($window.Handle)
    $helper = Start-Process $exe -PassThru
    $null = $helper.Handle
    Wait-Window $helper 'the second copy tells that the first one does not answer'
    Check ((Find-Board).Count -eq 1) 'and does not start a board of its own'
    Leave $helper 'the window of help leaves' -WithoutBoard
    [void][Hang]::NtResumeProcess($window.Handle)
    Show-Window $window
    Leave $window 'and the first one works again'
    Check ((Read-Text "$data\events.jsonl") -match '"operation":"start".*NotResponding') 'the journal knows about it'

    # A thing of another kind has the name the program needs: it cannot start.
    $taken = New-Object Threading.Mutex $false, 'Local\BusyEyebright.Show'
    $broken = Start-Process $exe -PassThru
    $null = $broken.Handle
    $script:found = $null
    [void](Wait-For { $script:found = Get-CimInstance Win32_Process -Filter "Name='BusyEyebright.exe'" | Where-Object { $_.ExecutablePath -eq $exe -and $_.CommandLine -match '--rescue' } | Select-Object -First 1; $script:found } 60)
    Check $found 'after a failure the program opens to help'
    $helper = Get-Process -Id $found.ProcessId
    $null = $helper.Handle
    Wait-Window $helper 'and there is a window of help'
    Check ($broken.WaitForExit(60000)) 'the failed copy is gone'
    $taken.Dispose()
    Leave $helper 'the window of help leaves' -WithoutBoard
    Check ((Read-Text "$data\events.jsonl") -match '"operation":"crash".*WaitHandleCannotBeOpenedException') 'the failure is in the journal'

    # An architect at work. Only its record is made up: the board gives it a paper, and its server is started by that.
    $leadToken = '0123456789abcdef0123456789abcdef'
    $leadTitle = -join [char[]](0x421, 0x430, 0x434)
    $paper = "$data\leads\$($leadToken.Substring(0, 12)).json"
    Write-Text "$data\board-leads.json" (ConvertTo-Json -Depth 5 @(, @{ id = 'trial-lead'; at = 1790000000; token = $leadToken; place = 'Windows'; folder = $work; project = 'garden'; git = $false; lang = 'ru'; title = $leadTitle
        text = 'trial'; chat = @{ agent = 'codex'; account = $null; model = $null; session = 'trial'; asked = 0 }; may = @(); marks = @(); jobs = @(); split = $false; put = @(); over = $null }))
    $window = Start-Eyebright
    Hide-Window $window
    Check (Wait-For { Test-Path $paper } 20) 'the board has written the paper of the architect'
    $server = (Read-Text $paper | ConvertFrom-Json).mcpServers.eyebright
    $script = $server.args[2]
    Check ($server.command.StartsWith("$data\architect\") -and $script.StartsWith("$data\architect\") -and (Test-Path -LiteralPath $server.command) -and (Test-Path -LiteralPath $script)) 'it lives among the data and not in the program'
    $architect = Start-Architect $server.command $server.args
    Send-Call $architect
    Check (Test-Answer $architect) 'its tools work'

    'old' | Set-Content "$app\app\old-module.dll"
    Check ((Install $next) -ne 0) 'a silent update refuses while the program runs'
    Check (-not $window.HasExited -and (Test-Path "$app\app\old-module.dll")) 'and changes nothing'
    Check ((Guard) -eq 64) 'the running program is found'
    $seen = Get-Content $snapshot -Encoding UTF8
    [IO.File]::WriteAllLines($snapshot, [string[]]@('something else'))
    Check ((Guard '-Stop') -eq 64 -and -not $window.HasExited) 'nothing is stopped when the list has changed'
    [IO.File]::WriteAllLines($snapshot, [string[]]@($seen))
    Check ((Guard '-Stop') -eq 0 -and $window.WaitForExit(1000) -and $window.ExitCode -eq 0) 'after consent the program leaves by itself'
    Check (-not (Find-Board).Count) 'and its board too'
    Check (-not $architect.HasExited) 'but not the architect'

    # The way of the button in the updates window, without downloading.
    $window = Start-Eyebright
    $file = "$work\update.exe"
    Copy-Item -LiteralPath $next -Destination $file
    $digest = [Security.Cryptography.SHA256]::Create()
    $id = [BitConverter]::ToString($digest.ComputeHash([Text.Encoding]::UTF8.GetBytes($app.ToUpperInvariant()))).Replace('-', '')
    [void](New-Item "$data\updates" -ItemType Directory -Force)
    $receipt = "$data\updates\result-$id.txt"
    $start = New-Object Diagnostics.ProcessStartInfo "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
    $start.Arguments = "-NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$app\installer\update.ps1`""
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $start.RedirectStandardInput = $start.RedirectStandardOutput = $true
    $values = @{ FILE = $file; HASH = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash; ROOT = $app; PARENT = "$($window.Id)"; PARENT_EXE = $exe
        RECEIPT = $receipt; TAG = "v$(Get-Version $next)"; DEMO = '0'; EXTRA = "/PROGRESS=`"$work\progress.txt`" /LOG=`"$([IO.Path]::ChangeExtension($receipt, '.log'))`"" }
    foreach ($name in $values.Keys) { $start.EnvironmentVariables["APP_UPDATE_$name"] = $values[$name] }
    $worker = [Diagnostics.Process]::Start($start)
    Check ((Read-Worker) -eq 'READY') 'the updater has checked the installer'
    $worker.StandardInput.WriteLine('GO')
    Check ((Read-Worker) -eq 'GO') 'the updater remembers what it is doing'
    $worker.StandardInput.WriteLine('EXIT')
    $worker.StandardInput.Close()
    Start-Sleep 1
    Check (-not $worker.HasExited -and (Test-Path "$app\app\old-module.dll")) 'it waits for the program to leave'
    $oldId = $window.Id
    Leave $window 'the program leaves'
    Send-Call $architect # In the middle of the update: nobody listens now.
    foreach ($i in 1..3000) { # The installer of the update is not seen.
        if ($worker.HasExited) { break }
        if (Get-Process | Where-Object { $_.ProcessName -like 'update*' -and $_.MainWindowHandle -ne [IntPtr]::Zero }) { throw 'FAILED: the installer has a window' }
        Start-Sleep -Milliseconds 100
    }
    Check $worker.HasExited 'the update finishes and its installer is not seen'
    Check ((Get-Content "$work\progress.txt" -Raw) -eq '100') 'the installer has told how much is done'
    [void](Wait-For { $script:new = Get-CimInstance Win32_Process -Filter "Name='BusyEyebright.exe'" | Where-Object { $_.ExecutablePath -eq $exe -and $_.ProcessId -ne $oldId } | Select-Object -First 1; $script:new } 40)
    Check ($new -and $new.CommandLine -match '--updated') 'the new program is started'
    $window = Get-Process -Id $new.ProcessId
    $null = $window.Handle
    Wait-Board 'with its board'
    Check (-not $architect.HasExited) 'the architect works through the update'
    Check (Test-Answer $architect) 'and what it asked in the middle of it is answered'
    Send-Call $architect
    Check (Test-Answer $architect) 'and what it asks after it'
    Show-Window $window
    Check ((Get-Item $exe).VersionInfo.ProductVersion.StartsWith((Get-Version $next))) 'it is the next build'
    Check (Wait-For { -not (Test-Path -LiteralPath $receipt) } 15) 'it has read how the update ended'
    Check (-not (Test-Path "$app\app\old-module.dll")) 'files of the old version are gone'
    $shortcuts = @($names | ForEach-Object { "$menu\$_" } | Where-Object { Test-Path $_ } | Get-ChildItem -Filter *.lnk)
    Check ($shortcuts.Count -eq 1) 'there is one shortcut'
    $marks = Read-Text "$data\board.jsonl"
    Check ($marks.Contains('trial1') -and $marks.Contains('New mark')) 'an update keeps the marks, new ones too'
    Check ((Read-Trial "$data\spending.db") -eq '7') 'and the spending'
    foreach ($link in $links) { Check (Test-Link $link "$app\app\service\skills\board") 'the skill is still linked' }
    Check ((Get-ItemProperty $runKey).BusyEyebright -eq "`"$exe`"") 'the choice about Windows start is kept'
    Leave $window 'it leaves'

    # An older version has begun its architects from its own folder: they are named, and nothing is stopped without a word.
    $older = Start-Architect "$app\app\python\python.exe" @('-X', 'utf8', "$app\app\service\board\architect.py", $paper)
    Check ((Guard) -eq 64) 'an architect of an older version is found'
    Check (@(Get-Content "$snapshot.leads" -Encoding UTF8) -join '|' -eq $leadTitle -and -not (Get-Content "$snapshot.names")) 'by its name, and only it'
    Check ((Install $next) -ne 0 -and -not $older.HasExited) 'a silent installer leaves it alone'
    $setup = Start-Update
    [Asked]::Press($dialog, 2)
    Check ($setup.WaitForExit(60000) -and $setup.ExitCode -ne 0 -and -not $older.HasExited) 'put off: nothing is installed and the architect works'
    $setup = Start-Update
    $older.StandardInput.Close()
    Check ($older.WaitForExit(10000)) 'the architect has finished'
    [Asked]::Press($dialog, 6)
    Check ($setup.WaitForExit(120000) -and $setup.ExitCode -eq 0) 'looked again: the update goes on'
    $script:new = $null
    [void](Wait-For { $script:new = Get-CimInstance Win32_Process -Filter "Name='BusyEyebright.exe'" | Where-Object { $_.ExecutablePath -eq $exe } | Select-Object -First 1; $script:new } 40)
    Check $new 'and opens the program'
    $window = Get-Process -Id $new.ProcessId
    $null = $window.Handle
    Wait-Board 'with its board again'
    Leave $window 'it leaves again'

    Check ((Run "$app\unins000.exe" @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/LOG=`"$work\setup.log`"")) -eq 0) 'uninstalls'
    Check (-not $architect.HasExited) 'the architect is not stopped by that either'
    Check (Wait-For { -not (Test-Path $app) } 20) 'the folder is gone, with everything Python has compiled'
    foreach ($link in $links) { Check (-not (Get-Item -LiteralPath $link -Force -ErrorAction SilentlyContinue)) 'the link to the skill is gone' }
    Check (Test-Path "$homeFolder\.claude\skills\other\SKILL.md") 'the skill of somebody else stays'
    Check (Test-Path "$root\skills\board\SKILL.md") 'and so does the source of the old link'
    Check (-not (Get-ItemProperty $runKey -Name BusyEyebright -ErrorAction SilentlyContinue)) 'Windows does not start it any more'
    Check (-not ($names | Where-Object { Test-Path "$menu\$_" })) 'the shortcuts are gone'
    Check ((Read-Text "$data\board.jsonl").Contains('New mark') -and (Test-Path "$data\spending.db")) 'the data stays'
    Check ((Read-Text "$oldData\board.jsonl") -eq $mark) 'and the old data too'
}
catch {
    # The home is a trial one, there is nothing personal in the logs.
    Get-Content "$work\setup.log" -Tail 60 -Encoding UTF8 -ErrorAction SilentlyContinue | Out-Host
    foreach ($name in 'events.jsonl', 'board.log') { Get-Content "$data\$name" -Tail 20 -Encoding UTF8 -ErrorAction SilentlyContinue | Out-Host }
    throw
}
finally {
    if ($lock) { $lock.Dispose() }
    if ($worker -and -not $worker.HasExited) { try { $worker.StandardInput.Close() } catch { } }
    if ($taken) { $taken.Dispose() }
    foreach ($process in $architect, $older) { if ($process -and -not $process.HasExited) { $process.Kill() } }
    foreach ($process in $window, $helper) { if ($process -and -not $process.HasExited) { $process.Kill() } }
    if ($oldBoard -and -not $oldBoard.HasExited) {
        # The one that watches first, or it would start the board again.
        $children = @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$($oldBoard.Id)")
        $oldBoard.Kill()
        foreach ($child in $children) { Stop-Process -Id $child.ProcessId -Force -ErrorAction SilentlyContinue }
    }
    if ($ourTask) { (Find-Task) | Unregister-ScheduledTask -Confirm:$false }
    foreach ($name in $before.Keys) { [Environment]::SetEnvironmentVariable($name, $before[$name]) }
}
