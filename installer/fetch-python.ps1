# Prints the path to embedded Python. Downloads and verifies the pinned version if needed.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$Version = '3.14.11'
$Sha256 = '52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964'
$url = "https://www.python.org/ftp/python/$Version/python-$Version-embed-amd64.zip"
$runtime = Join-Path (Split-Path $PSScriptRoot) 'runtime'
$folder = Join-Path $runtime 'python'
$python = Join-Path $folder 'python.exe'

function Test-Python($dir) {
    $exe = Join-Path $dir 'python.exe'
    if (!(Test-Path -LiteralPath (Join-Path $dir 'python314._pth'))) { return $false }
    try {
        $have = & $exe -c "import sys; print(sys.version.split()[0] if sys.flags.isolated and sys.flags.no_site else '')" 2>$null
        return ($LASTEXITCODE -eq 0 -and $have -eq $Version)
    } catch { return $false }
}

if (Test-Python $folder) { return $python }

$stage = Join-Path $runtime ([guid]::NewGuid().ToString())
$zip = "$stage.zip"
$backup = "$stage.old"
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    New-Item -ItemType Directory -Force $runtime | Out-Null
    Invoke-WebRequest $url -OutFile $zip -UseBasicParsing
    if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne $Sha256) { throw 'Python: wrong checksum' }
    Expand-Archive -LiteralPath $zip -DestinationPath $stage
    # The official ._pth enables isolation and leaves import site commented out.
    if (!(Test-Python $stage)) { throw 'Python: invalid embedded runtime' }
    if (Test-Path -LiteralPath $folder) { [IO.Directory]::Move($folder, $backup) }
    try {
        [IO.Directory]::Move($stage, $folder)
    } catch {
        if (Test-Path -LiteralPath $backup) { [IO.Directory]::Move($backup, $folder) }
        throw
    }
    if (Test-Path -LiteralPath $backup) { Remove-Item -LiteralPath $backup -Recurse -Force }
} finally {
    Remove-Item -LiteralPath $zip, $stage -Recurse -Force -ErrorAction SilentlyContinue
}
$python
