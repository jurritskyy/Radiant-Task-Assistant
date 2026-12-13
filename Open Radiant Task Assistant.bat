@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
  ".venv\Scripts\pythonw.exe" "roblox_task_assistant_qt.py"
  exit /b %errorlevel%
)
echo The project virtual environment is missing.
echo Run: py -3 -m venv .venv ^&^& .venv\Scripts\python -m pip install -r requirements.txt
pause
