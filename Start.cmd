@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
title gosanke
set "ROOT=%~dp0"
set "MODE="
if /i "%~1"=="--check" set "MODE=--check"
if /i "%~1"=="--demo" set "MODE=--demo"
if not exist "%ROOT%tools\start_windows.py" goto incomplete
if not exist "%ROOT%gosanke\__init__.py" goto incomplete
set "PY=%ROOT%runtime\python.exe"
set "OPT="
if not exist "%ROOT%runtime\" goto source
if not exist "%PY%" goto incomplete
if not exist "%ROOT%runtime\python314._pth" goto incomplete
if not exist "%ROOT%runtime\python314.zip" goto incomplete
if not exist "%ROOT%runtime\python314.dll" goto incomplete
goto launch
:source
rem Search PATH explicitly. Do not run a python.exe left in the current directory.
for %%I in (python.exe) do set "PY=%%~$PATH:I"
if not defined PY goto launcher
if /i "%PY:~-22%"=="WindowsApps\python.exe" goto launcher
"%PY%" -I -B -c "import sys; sys.exit(sys.version_info[:2] < (3,12))" >nul 2>nul
if not errorlevel 1 goto launch
:launcher
set "PYLAUNCHER_ALLOW_INSTALL="
set "PYLAUNCHER_ALWAYS_INSTALL="
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"
for %%I in (py.exe) do set "PY=%%~$PATH:I"
if not defined PY goto missing
set "OPT=-3"
"%PY%" -3 -I -B -c "import sys; sys.exit(sys.version_info[:2] < (3,12))" >nul 2>nul
if errorlevel 1 goto missing
:launch
"%PY%" %OPT% -I -B -X utf8 "%ROOT%tools\start_windows.py" %MODE%
set "RESULT=%ERRORLEVEL%"
if "%RESULT%"=="0" exit /b 0
echo.
echo 启动未完成。请查看上面的提示，或打开 README.md。
echo Startup did not finish. See the message above or open README_EN.md.
goto failed
:incomplete
echo 文件不完整。请先将整个 ZIP 解压到新文件夹，再双击 Start.cmd。
echo Extract the entire ZIP to a new folder, then double-click Start.cmd.
goto failed
:missing
echo 未找到 Python 3.12 或更高版本。请使用 Windows x64 便携包，或安装 Python 后重试。
echo Python 3.12 or later is required. Use the portable Windows x64 ZIP or install Python.
echo https://www.python.org/downloads/windows/
:failed
if not defined MODE pause
exit /b 1
