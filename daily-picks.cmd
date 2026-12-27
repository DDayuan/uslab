@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -X utf8 -m alpha.daily --open
if errorlevel 1 (
  echo Update failed. Do not use a previous report as today's signal.
  pause
  exit /b 1
)
