# Установка в Windows из исходников: команда busy-eyebright (второе имя claude-board), навык board, запуск доски при входе в Windows.
# Всё работает прямо из этой папки, поэтому после git pull новая версия подхватывается сама.
$ErrorActionPreference = 'Stop'
$bin = Join-Path $PSScriptRoot 'bin'
$parts = @([Environment]::GetEnvironmentVariable('Path', 'User') -split ';' | Where-Object { $_ })
if ($parts -notcontains $bin) {
    [Environment]::SetEnvironmentVariable('Path', (($parts + $bin) -join ';'), 'User')
    Write-Host "добавлено в PATH: $bin (откройте новый терминал)"
}
$source = Join-Path $PSScriptRoot 'skills\board'
foreach ($agent in '.claude', '.codex') {
    $root = Join-Path $HOME "$agent\skills"
    New-Item -ItemType Directory -Force -Path $root | Out-Null
    $link = Join-Path $root 'board'
    $old = Get-Item -LiteralPath $link -Force -ErrorAction SilentlyContinue
    if ($old -and -not $old.LinkType) { Write-Host "занято, не трогаю: $link"; continue }
    if ($old) {
        if ("$($old.Target)" -eq $source) { continue }
        [IO.Directory]::Delete($link) # Только сама ссылка.
    }
    New-Item -ItemType Junction -Path $link -Target $source | Out-Null
    Write-Host "навык board -> $root"
}
# Задание Планировщика и уборка прежнего хука. Другие настройки и хуки не трогаются.
& (Join-Path $bin 'busy-eyebright.cmd') --autostart
if ($LASTEXITCODE) { exit $LASTEXITCODE }
