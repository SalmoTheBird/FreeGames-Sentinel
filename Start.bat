@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Bitte zuerst Install.bat ausfuehren.
    exit /b 1
)
".venv\Scripts\python.exe" main.py run %*
set "SENTINEL_EXIT=%ERRORLEVEL%"
if not "%SENTINEL_EXIT%"=="0" if not defined SENTINEL_UNATTENDED pause
exit /b %SENTINEL_EXIT%
