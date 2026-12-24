@echo off
rem Runs claude-board, the board of agents, with Python of the installed program or the one from PATH (3.8+).
setlocal
set "python=%~dp0..\..\python\python.exe"
if not exist "%~dp0..\..\service\bin\claude-board" goto path
if not exist "%python%" goto path
"%python%" "%~dp0claude-board" %*
exit /b %errorlevel%
:path
where py >nul 2>nul
if errorlevel 1 goto plain
py -3 "%~dp0claude-board" %*
exit /b %errorlevel%
:plain
python "%~dp0claude-board" %*
exit /b %errorlevel%
