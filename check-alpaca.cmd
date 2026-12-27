@echo off
setlocal
cd /d "%~dp0"
echo Alpaca Paper API keys only. Do not enter an account password.
echo Checking archived prices only. No trading. Hidden input will look blank.
".venv\Scripts\python.exe" -X utf8 -m risklab.run --check-only
set "status=%errorlevel%"
if not "%status%"=="0" echo Check failed. Never share your keys.
pause
exit /b %status%
