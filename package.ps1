# Builds dist/BusyEyebright-<version>-build.<number>-win-x64-setup.exe. Number 0 is a trial that is never published.
# -Out puts the result elsewhere: the test of updating needs a second build.
# REPORT_HUB_UPLOAD_TOKEN turns on sending of feedback; without it the program only saves reports.
param([int]$Build = 0, [string]$Out = 'dist', [switch]$Fast)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$full = '{0}-build.{1:0000}' -f (Get-Content VERSION -TotalCount 1).Trim(), $Build
$folder = Join-Path $PSScriptRoot $Out
if (Test-Path $folder) { Remove-Item $folder -Recurse -Force }
$payload = "$folder\BusyEyebright"
[void](New-Item "$payload\installer" -ItemType Directory)
$commit = git rev-parse HEAD
dotnet publish src/BusyEyebright -c Release -r win-x64 --self-contained -o "$payload\app" -nologo -v quiet `
    "-p:InformationalVersion=$full+$commit" -p:IncludeSourceRevisionInInformationalVersion=false -p:PublishReadyToRun=true -p:DebugType=none | Out-Host
if ($LASTEXITCODE) { throw 'publish failed' }
if (-not (Test-Path "$payload\app\licenses\Onest-OFL.txt")) { throw 'The licence of the font is missing' }

# The keeper of terminals goes on while the program is replaced, so it is a program of its own. Its version is its own too: the same keeper is not copied anew.
dotnet publish src/BusyEyebright.Keeper -c Release -r win-x64 -o "$payload\app\keeper" -nologo -v quiet | Out-Host
if ($LASTEXITCODE) { throw 'publish of the keeper failed' }
if ((Get-ChildItem "$payload\app\keeper").Name -join ' ' -ne 'BusyEyebright.Keeper.exe') { throw 'The keeper has to be one file' }

# Beside the program: Python and the board with its skill, laid out as in the repository.
$python = & ./installer/fetch-python.ps1 | Select-Object -Last 1
Copy-Item (Split-Path $python) "$payload\app\python" -Recurse
# New files count too, ignored ones (databases, compiled Python) do not.
$parts = git -c core.quotepath=off ls-files --cached --others --exclude-standard -- bin board skills
if ($LASTEXITCODE -or -not $parts) { throw 'git did not list the board' }
foreach ($part in $parts | Where-Object { Test-Path -LiteralPath $_ }) {
    $to = Join-Path "$payload\app\service" $part
    [void](New-Item (Split-Path $to) -ItemType Directory -Force)
    Copy-Item -LiteralPath $part $to
}
foreach ($file in 'bin\claude-board', 'board\page.html', 'board\markdown.js', 'board\birth.js', 'board\architects.js', 'board\terminal.js', 'board\xterm.js', 'board\xterm.css', 'skills\board\SKILL.md', 'skills\board\mark.py') {
    if (-not (Test-Path "$payload\app\service\$file")) { throw "The board is not whole: $file" }
}
# The page of the board is shown by WebView2; its licence comes with the package.
if (Test-Path "$payload\app\Microsoft.Web.WebView2.Core.dll") {
    $version = [regex]::Match((Get-Content "$payload\app\BusyEyebright.deps.json" -Raw), '"Microsoft\.Web\.WebView2/([\d.]+)"').Groups[1].Value
    $packages = (dotnet nuget locals global-packages --list | Select-Object -Last 1) -replace '^[\w-]+:\s*', ''
    Copy-Item (Join-Path $packages "microsoft.web.webview2\$version\LICENSE.txt") "$payload\app\licenses\WebView2-LICENSE.txt"
}
Copy-Item "$payload\app\python\LICENSE.txt" "$payload\app\licenses\Python-LICENSE.txt"
Get-ChildItem LICENSE -ErrorAction SilentlyContinue | Copy-Item -Destination $payload

if ($env:REPORT_HUB_UPLOAD_TOKEN) {
    $hub = @{ url = 'https://report-hub-178-104-84-123.nip.io/v1/reports'; token = $env:REPORT_HUB_UPLOAD_TOKEN.Trim() } | ConvertTo-Json
    [IO.File]::WriteAllText("$payload\app\report-hub.json", $hub)
}
Copy-Item installer\processes.ps1, busy-garden\installer\update.ps1, installer\adopt.ps1 "$payload\installer"
Copy-Item THIRD-PARTY.md $payload
$compiler = & ./installer/fetch-inno.ps1 | Select-Object -Last 1
$options = @('/Qp', "/DVersion=$full", "/DPayload=$payload", "/O$folder")
if ($Fast) { $options += '/DTrial' }
& $compiler @options installer/busy-eyebright.iss | Out-Host
if ($LASTEXITCODE) { throw 'installer failed' }
Write-Output $full
