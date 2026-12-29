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
python -m PyInstaller --clean --noconfirm --windowed --onedir --name "Radiant Task Assistant" --icon "assets\RadiantTaskAssistant.ico" --add-data "CHANGELOG.md;." --add-data "CHANGELOG-PRE-RELEASE.md;." --add-data "assets\RTA-transparent.png;assets" --add-data "assets\RTA-active.png;assets" --add-data "assets\activation-default.mp3;assets" --collect-data certifi --collect-submodules pynput --collect-submodules playsound3 --hidden-import winrt --hidden-import winrt.windows.foundation --hidden-import winrt.windows.foundation.collections --hidden-import winrt.windows.globalization --hidden-import winrt.windows.graphics.imaging --hidden-import winrt.windows.media.ocr --hidden-import winrt.windows.storage.streams roblox_task_assistant_qt.py || goto :error
echo.
echo Built: dist\Radiant Task Assistant\Radiant Task Assistant.exe
pause
exit /b 0
:error
echo.
echo Build failed. Review the error above.
pause
exit /b 1
