@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Follow the multiplayer host setup in README.md first.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" multiplayer_host.py --public
if errorlevel 1 pause
