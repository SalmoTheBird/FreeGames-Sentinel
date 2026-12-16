@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Bitte zuerst Install.bat ausfuehren.
    exit /b 1
)
".venv\Scripts\python.exe" main.py setup
if errorlevel 1 exit /b 1
if not defined SENTINEL_UNATTENDED pause
