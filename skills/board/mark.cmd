@echo off
rem mark.py for PowerShell and cmd. The skill is reached by a link, and "..\.." of a link is not the program,
rem so the program leaves its Python in the data folder. Without the program Python from PATH works (3.8+).
setlocal
set "python=%LOCALAPPDATA%\busy-eyebright\python\python.exe"
if not exist "%python%" goto path
"%python%" "%~dp0mark.py" %*
exit /b %errorlevel%
:path
where py >nul 2>nul
if errorlevel 1 goto plain
py -3 "%~dp0mark.py" %*
exit /b %errorlevel%
:plain
python "%~dp0mark.py" %*
exit /b %errorlevel%
