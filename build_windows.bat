@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv || goto :error
)
call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip || goto :error
python -m pip install -r requirements.txt || goto :error
python assets\make_windows_icon.py || goto :error
python -m PyInstaller --clean --noconfirm --windowed --onedir --name "Roblox Task Assistant" --icon "assets\RobloxTaskAssistant.ico" --add-data "CHANGELOG.md;." --add-data "assets\RTA-transparent.png;assets" --add-data "assets\activation-default.mp3;assets" --collect-submodules pynput --collect-submodules playsound3 roblox_task_assistant_qt.py || goto :error
echo.
echo Built: Radiant Task Assistant (legacy-compatible build folder and executable name)
pause
exit /b 0
:error
echo.
echo Build failed. Review the error above.
pause
exit /b 1
