# Radiant Task Assistant on Windows

The **Desk Assistant** is the Southwest Florida specific feature. The Autoclicker is a separate configurable tool; Key Recorder remains a separate feature area.

## Requirements

- Windows 10 or 11, with Roblox running in a normal desktop session
- Python 3.10 or later
- Tesseract OCR for screen text recognition
- The packages listed in `requirements.txt`

If Tesseract is missing when you start scanning, RTA offers to run `winget install --id UB-Mannheim.TesseractOCR --exact` in a visible command window. Review or cancel the install there. If Windows Package Manager is unavailable, RTA opens the [UB Mannheim Windows installer page](https://github.com/UB-Mannheim/tesseract/wiki). You can also run the command manually in PowerShell. Install to `C:\Program Files\Tesseract-OCR` or add `tesseract.exe` to `PATH`; RTA checks both the standard location and `PATH`.

## Get the project from private GitHub

The repository is private, so your GitHub account must have access before cloning. Install [Git for Windows](https://git-scm.com/download/win), then open PowerShell and run:

```powershell
git clone https://github.com/jurritskyy/Roblox-Task-Assistant.git
cd Roblox-Task-Assistant
```

On the first Git operation, Git Credential Manager should open a browser sign-in. Sign in with the GitHub account that has repository access and authorize Git Credential Manager. You can then pull newer source with:

```powershell
git pull
```

The app uses the saved Git Credential Manager sign-in to check for and download private GitHub Releases. It never stores a GitHub token in the app. If Git is missing, you are not signed in, or the network is unavailable, the check is skipped and the app still starts. Updates install when you choose **Restart to update** or next close the app.

## Run from source

Open PowerShell in this folder and run:

```powershell
py -3 -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python roblox_task_assistant_qt.py
```

You can also double-click `Open Roblox Task Assistant.bat` after setup; the launcher keeps its original filename for compatibility.

## Install or build

For most users, download **Radiant Task Assistant Setup.exe** from the latest private GitHub Release and run it. The installer places the app under your user profile and adds Start Menu and optional desktop shortcuts. If needed, RTA offers a Tesseract install flow the first time you start scanning.

To build locally, run `build_windows.bat`. It creates a portable app folder at `dist\Roblox Task Assistant\Roblox Task Assistant.exe` so existing update paths keep working; the app and installer display **Radiant Task Assistant**. The script must run on Windows; a macOS build cannot produce or verify a Windows executable.

## Shortcuts and input

Windows global shortcut recording uses `pynput`; the app monitors keyboard input while it is open. Keep the app and Roblox in the same interactive desktop session. Windows secure desktops, such as UAC prompts and lock screens, cannot be captured or controlled. Git Credential Manager must be signed in to access private release updates; update checking is optional and does not block startup.

## Safety and use

Start with **Automatic actions** turned off to review detections. Turn it on only when you want the app to click or send keys. Keep Roblox in the foreground while the Desk Assistant is running. It waits instead of acting when another app is active.
