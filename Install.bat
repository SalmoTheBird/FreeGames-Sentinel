@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    where py >nul 2>nul
    if not errorlevel 1 py -3.12 -m venv .venv
    if not exist ".venv\Scripts\python.exe" (
        python -c "import sys; sys.exit(sys.version_info < (3, 12))" >nul 2>nul
        if errorlevel 1 goto python_missing
        python -m venv .venv
        if errorlevel 1 goto failure
    )
)
".venv\Scripts\python.exe" -c "import sys; sys.exit(sys.version_info < (3, 12))"
if errorlevel 1 goto python_missing
".venv\Scripts\python.exe" -m pip --disable-pip-version-check install -r requirements.txt
if errorlevel 1 goto failure
".venv\Scripts\python.exe" -m pip check
if errorlevel 1 goto failure
".venv\Scripts\python.exe" -c "from sentinel.providers import build_providers; from sentinel.discord_bot import SentinelBot; from sentinel.dashboard import create_app"
if errorlevel 1 goto failure
".venv\Scripts\python.exe" main.py init
if errorlevel 1 goto failure
echo Installation abgeschlossen. Weiter mit Setup.bat.
exit /b 0

:python_missing
echo Python 3.12 oder neuer wird benoetigt. Bitte Python installieren und erneut starten.
exit /b 1

:failure
echo Installation fehlgeschlagen. Die Ursache steht oben. Internetzugang und Projektpfad pruefen.
exit /b 1
