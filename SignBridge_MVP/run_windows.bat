ғ@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv --system-site-packages .venv 2>NUL || py -3.11 -m venv --system-site-packages .venv 2>NUL || python -m venv --system-site-packages .venv
)

if not exist ".venv\Scripts\python.exe" (
  echo Python ортасын жасау мүмкін болмады. Python 3 орнатылғанын тексеріңіз.
  goto :failed
)

".venv\Scripts\python.exe" -c "import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,12) else 1)"
if errorlevel 1 (
  echo SignBridge Python 3.10-3.12 нұсқаларын қолдайды.
  goto :failed
)
".venv\Scripts\python.exe" signbridge\check_environment.py
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
  if errorlevel 1 goto :failed
)

".venv\Scripts\python.exe" main.py
if errorlevel 1 goto :failed
exit /b 0

:failed
pause
exit /b 1
