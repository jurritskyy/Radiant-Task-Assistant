@echo off
rem Double-click launcher for Radiant Task Assistant (Windows).
rem
rem Installs whatever the scanner needs when it is missing - Python 3.12+,
rem the pinned packages, and Tesseract OCR - then starts the app.
rem Pass --check to run the setup without launching the app, or --reinstall
rem to rebuild the environment from scratch.
setlocal EnableDelayedExpansion
cd /d "%~dp0"

set "LAUNCH=1"
set "REINSTALL=0"
for %%A in (%*) do (
  if /i "%%~A"=="--check" set "LAUNCH=0"
  if /i "%%~A"=="--reinstall" set "REINSTALL=1"
)

echo Radiant Task Assistant - checking what the scanner needs
echo Project folder: %CD%
echo.

rem --- 1. A supported Python -------------------------------------------------
echo [1/5] Looking for Python 3.12 or later
set "PYTHON="
where py >nul 2>&1 && (
  py -3 -c "import sys; raise SystemExit(0 if sys.version_info[:2] >= (3, 12) else 1)" >nul 2>&1 && set "PYTHON=py -3"
)
if not defined PYTHON (
  where python >nul 2>&1 && (
    python -c "import sys; raise SystemExit(0 if sys.version_info[:2] >= (3, 12) else 1)" >nul 2>&1 && set "PYTHON=python"
  )
)
if not defined PYTHON (
  echo No Python 3.12 or later was found.
  echo Opening the download page; install it, then run this file again.
  start "" "https://www.python.org/downloads/windows/"
  echo.
  echo ERROR: Python 3.12 or later is required.
  pause
  exit /b 1
)
for /f "delims=" %%V in ('%PYTHON% --version 2^>^&1') do echo Using %%V ^(%PYTHON%^)
echo.

rem --- 2. The virtual environment -------------------------------------------
echo [2/5] Preparing the Python environment (.venv)
if "%REINSTALL%"=="1" if exist ".venv" (
  echo Removing the existing environment as requested.
  rmdir /s /q ".venv"
)
if not exist ".venv\Scripts\python.exe" (
  echo Creating .venv
  %PYTHON% -m venv .venv
  if errorlevel 1 (
    echo.
    echo ERROR: Could not create the virtual environment.
    pause
    exit /b 1
  )
)
echo Environment ready
echo.

rem --- 3. The pinned packages -----------------------------------------------
echo [3/5] Installing the packages in requirements.txt
set "STAMP=.venv\.requirements-installed"
set "NEEDS_INSTALL=1"
if exist "%STAMP%" (
  for %%R in (requirements.txt) do (
    for %%S in ("%STAMP%") do (
      if not %%~tR GTR %%~tS set "NEEDS_INSTALL=0"
    )
  )
)
if "%NEEDS_INSTALL%"=="1" (
  ".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt --quiet
  if errorlevel 1 (
    echo.
    echo ERROR: Could not install requirements.txt - check the network connection.
    pause
    exit /b 1
  )
  echo. > "%STAMP%"
  echo Packages installed
) else (
  echo Packages already up to date ^(delete %STAMP% to force^)
)
echo.

rem --- 4. Tesseract OCR -----------------------------------------------------
echo [4/5] Checking for Tesseract OCR
set "TESSERACT_OK=0"
where tesseract >nul 2>&1 && set "TESSERACT_OK=1"
if exist "C:\Program Files\Tesseract-OCR\tesseract.exe" set "TESSERACT_OK=1"
if exist "C:\Program Files (x86)\Tesseract-OCR\tesseract.exe" set "TESSERACT_OK=1"
if "%TESSERACT_OK%"=="1" (
  echo Tesseract ready
) else (
  where winget >nul 2>&1
  if errorlevel 1 (
    echo Tesseract is missing and Windows Package Manager was not found.
    echo Opening the installer page; RTA also offers this when a scan needs it.
    start "" "https://github.com/UB-Mannheim/tesseract/wiki"
  ) else (
    echo Installing Tesseract with winget...
    winget install --id UB-Mannheim.TesseractOCR --exact --accept-package-agreements --accept-source-agreements
    if errorlevel 1 (
      echo Tesseract install did not finish; RTA offers it again when a scan needs it.
    ) else (
      echo Tesseract installed
    )
  )
)
echo.

rem --- 5. Start -------------------------------------------------------------
echo [5/5] Starting Radiant Task Assistant
if "%LAUNCH%"=="0" (
  echo.
  echo Setup check finished. Start the app by double-clicking this file.
  pause
  exit /b 0
)

start "" ".venv\Scripts\pythonw.exe" "roblox_task_assistant_qt.py"
exit /b 0
