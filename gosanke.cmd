@echo off
setlocal EnableExtensions DisableDelayedExpansion
if "%~1"=="" goto desktop
set PYTHONUTF8=1
if exist "%~dp0runtime\python.exe" goto portable
python -B -X utf8 "%~dp0gosanke.py" %*
exit /b %ERRORLEVEL%
:portable
"%~dp0runtime\python.exe" -I -B -X utf8 "%~dp0gosanke.py" %*
exit /b %ERRORLEVEL%
:desktop
"%~dp0Start.cmd"
