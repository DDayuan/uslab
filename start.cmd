@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Python environment missing. See README.md.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -X utf8 tools\start.py
if errorlevel 1 pause
