@echo off
setlocal
cd /d "%~dp0"
".venv\Scripts\python.exe" -X utf8 -m fundamentals.serve --open
if errorlevel 1 pause
