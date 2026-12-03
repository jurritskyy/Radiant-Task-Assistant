# Roblox Task Assistant on Windows

The **Desk Assistant** is the Southwest Florida specific feature. The Autoclicker is a separate configurable tool; Key Recorder remains a separate feature area.

## Requirements

- Windows 10 or 11, with Roblox running in a normal desktop session
- Python 3.10 or later
- Tesseract OCR for screen text recognition
- The packages listed in `requirements.txt`

Install Tesseract from the UB Mannheim Windows builds or another trusted Tesseract distribution. Ensure `tesseract.exe` is on `PATH`, or install it in the standard `C:\Program Files\Tesseract-OCR` directory. The app checks that standard location automatically.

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

The app's startup update check reads the saved Git credential through Git Credential Manager to check the private repository. It never stores a GitHub token in the app. If Git is not installed, you are not signed in, or the network is unavailable, the check is skipped and the app still starts. GitHub access is also required to fetch updates; it is separate from running the app after setup.

## Run from source

Open PowerShell in this folder and run:

```powershell
py -3 -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python roblox_task_assistant_qt.py
```

You can also double-click `Open Roblox Task Assistant.bat` after setup.

## Build a Windows app folder

Run `build_windows.bat`. It creates `dist\Roblox Task Assistant\Roblox Task Assistant.exe`; distribute the entire folder, not only the executable. Tesseract must still be installed on each computer. The build script must run on Windows; a macOS build cannot produce or verify a Windows executable.

## Shortcuts and input

Windows global shortcut recording uses `pynput`; the app monitors keyboard input while it is open. Keep the app and Roblox in the same interactive desktop session. Windows secure desktops, such as UAC prompts and lock screens, cannot be captured or controlled. The private GitHub update check uses Git Credential Manager credentials if Git for Windows is installed and signed in; update checking is optional and does not block startup.

## Safety and use

Start with **Automatic actions** turned off to review detections. Turn it on only when you want the app to click or send keys. Keep Roblox in the foreground while the Desk Assistant is running. It waits instead of acting when another app is active.
