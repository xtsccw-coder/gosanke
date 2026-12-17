@echo off
setlocal
set PYTHONUTF8=1
python -X utf8 "%~dp0gosanke.py" %*
exit /b %ERRORLEVEL%
