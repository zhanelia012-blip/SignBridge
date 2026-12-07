@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run run_windows.bat once to install SignBridge, then open this file again.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -B -m signbridge.mail_settings
