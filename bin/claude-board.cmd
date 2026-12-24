@echo off
rem Запускает bin\claude-board (Python). Нужен Python 3.8+.
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 "%~dp0claude-board" %*
) else (
  python "%~dp0claude-board" %*
)
