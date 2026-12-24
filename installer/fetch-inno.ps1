# Prints the path of the Inno Setup compiler. Downloads the pinned version when there is none; ISCC=path skips that.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
if ($env:ISCC) { return $env:ISCC }
$folder = Join-Path (Split-Path $PSScriptRoot) 'runtime\inno'
$compiler = Join-Path $folder 'ISCC.exe'
if (-not (Test-Path $compiler)) {
    New-Item -ItemType Directory -Force $folder | Out-Null
    $setup = "$folder-setup.exe"
    Invoke-WebRequest 'https://github.com/jrsoftware/issrc/releases/download/is-6_7_3/innosetup-6.7.3.exe' -OutFile $setup -UseBasicParsing
    if ((Get-FileHash $setup -Algorithm SHA256).Hash -ne '9c73c3bae7ed48d44112a0f48e66742c00090bdb5bef71d9d3c056c66e97b732') { throw 'Inno Setup: wrong checksum' }
    $run = Start-Process $setup -PassThru -Wait -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-', '/CURRENTUSER', '/NOICONS', '/TASKS=""', "/DIR=`"$folder`""
    if ($run.ExitCode) { throw "Inno Setup: exit code $($run.ExitCode)" }
}
$compiler
