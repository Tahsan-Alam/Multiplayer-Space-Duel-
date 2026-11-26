@echo off
cd /d "%~dp0"
where py >nul 2>nul
if not errorlevel 1 (
    py -3 space_duel.py
    goto done
)
python -c "import tkinter" >nul 2>nul
if not errorlevel 1 (
    python space_duel.py
    goto done
)
set "BUNDLED=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if exist "%BUNDLED%" (
    "%BUNDLED%" space_duel.py
    goto done
)
echo Install Python 3 with Tcl/Tk to play Space Duel.
pause
exit /b 1
:done
if errorlevel 1 pause
