# Radiant Task Assistant on Windows

The **Desk Assistant** is the Southwest Florida specific feature. The Autoclicker is a separate configurable tool; the Macro Recorder is its own feature area. RTA is an unofficial helper and is not affiliated with Roblox Corporation; automation may violate the game's rules and risk your account, so supervise it while it runs. Screen reading happens locally on your PC; the only network activity is optional update checks against GitHub releases.

## Requirements

**If you download the app:**

- Windows 10 or 11 (64-bit), with Roblox running in a normal desktop session
- Tesseract OCR for screen text recognition (RTA offers a `winget` install the first time you start scanning; see below)

**If you run from source:**

- Windows 10 or 11 (64-bit)
- Python 3.12 or later and the pinned packages in `requirements.txt`
- Tesseract OCR as above

If Tesseract is missing when you start scanning, RTA offers to run `winget install --id UB-Mannheim.TesseractOCR --exact` in a visible command window. Review or cancel the install there. If Windows Package Manager is unavailable, RTA opens the [UB Mannheim Windows installer page](https://github.com/UB-Mannheim/tesseract/wiki). You can also run the command manually in PowerShell. Install to `C:\Program Files\Tesseract-OCR` or add `tesseract.exe` to `PATH`; RTA checks both the standard location and `PATH`.

## Get the project from GitHub

The repository is public, so no GitHub account access is needed to clone it. Install [Git for Windows](https://git-scm.com/download/win), then open PowerShell and run:

```powershell
git clone https://github.com/jurritskyy/Radiant-Task-Assistant.git
cd Radiant-Task-Assistant
```

The app can check for and download public GitHub releases without a saved GitHub sign-in; if Git Credential Manager is signed in, the app may also use that. It never stores a GitHub token in the app. If Git is missing or the network is unavailable, the check is skipped and the app still starts. Updates install when you choose **Restart to update** or next close the app.

## Run from source

Open PowerShell in this folder and run (use Python 3.12 or later; if you have several Python versions, pass yours explicitly, for example `py -3.12 -m venv .venv`):

```powershell
py -3 -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python roblox_task_assistant_qt.py
```

You can also double-click `Open Radiant Task Assistant.bat` after setup.

## Install or build

For most users, download the Windows setup installer from the latest public GitHub Release and run it. The installer places the app under your user profile and adds Start Menu and optional desktop shortcuts. The installer is unsigned, so if Windows SmartScreen blocks it, choose **More info**, then **Run anyway**. If needed, RTA offers a Tesseract install flow the first time you start scanning.

To build locally, run `build_windows.bat`. It creates a portable app folder at `dist\Radiant Task Assistant\Radiant Task Assistant.exe`. The script must run on Windows; a macOS build cannot produce or verify a Windows executable.

## Shortcuts and input

Windows global shortcut recording uses `pynput`; the app monitors keyboard input while it is open. Keep the app and Roblox in the same interactive desktop session. Windows secure desktops, such as UAC prompts and lock screens, cannot be captured or controlled. The app can check for and download public GitHub releases without sign-in; update checking is optional and does not block startup.

## Safety and use

Start with **Automatic actions** turned off to review detections. Turn it on only when you want the app to click or send keys. Keep Roblox in the foreground while the Desk Assistant is running. It waits instead of acting when another app is active.

**Fintech tip:** prefer desk tasks. After a task completes and its green confirmation clears, sit at a different second-floor desk to get a new task immediately instead of waiting at the same one.

## License

RTA is released under the [MIT License](LICENSE).
