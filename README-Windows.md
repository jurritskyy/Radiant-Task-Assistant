# Radiant Task Assistant on Windows

The **Desk Assistant** is the Southwest Florida specific feature. The Autoclicker is a separate configurable tool; the Macro Recorder is its own feature area. RTA is an unofficial helper and is not affiliated with Roblox Corporation; automation may violate the game's rules and risk your account, so supervise it while it runs. Screen reading happens locally on your PC; the only network activity is optional update checks against GitHub releases.

## Requirements

**If you download the app:**

- Windows 10 or 11 (64-bit), with Roblox running in a normal desktop session
- Built-in Windows OCR (`Windows.Media.Ocr`) with an installed OCR-capable language (normally English) for fast screen text recognition. Tesseract OCR is used for focused checks and as the fallback; RTA offers a `winget` install for it when needed (see below).

**If you run from source:**

- Windows 10 or 11 (64-bit)
- Python 3.12 or later and the pinned packages in `requirements.txt` (the Windows requirements include the PyWinRT OCR packages)
- Windows OCR and Tesseract as above (Tesseract is only needed when Windows OCR is unavailable or a focused fallback needs it; RTA offers to install it)

If Windows OCR is unavailable, RTA uses Tesseract for full scans. Tesseract is not required before startup: RTA can scan with Windows OCR alone until a focused response, prompt, or stale-click check first needs Tesseract, then offers to install it. RTA offers to run `winget install --id UB-Mannheim.TesseractOCR --exact` in a visible command window. Review or cancel the install there. If Windows Package Manager is unavailable, RTA opens the [UB Mannheim Windows installer page](https://github.com/UB-Mannheim/tesseract/wiki). You can also run the command manually in PowerShell, then reopen RTA so it finds the new `tesseract.exe`. Install to `C:\Program Files\Tesseract-OCR` or add `tesseract.exe` to `PATH`; RTA checks both the standard location and `PATH`.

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

For most users, download the Windows setup installer from the latest public GitHub Release and run it. The installer places the app under your user profile and adds Start Menu and optional desktop shortcuts. The installer is unsigned, so if Windows SmartScreen blocks it, choose **More info**, then **Run anyway**. If needed, RTA offers a Tesseract install flow when Tesseract is required.

To build locally, run `build_windows.bat`. It creates a portable app folder at `dist\Radiant Task Assistant\Radiant Task Assistant.exe`. The script must run on Windows; a macOS build cannot produce or verify a Windows executable.

## Screen reading and input on Windows

- RTA uses the built-in Windows OCR engine for fast full-frame scans and Tesseract for focused checks and fallback. Windows OCR runs in a worker thread, reads the game area, and maps recognized words back to screenshot pixels.
- Screenshots capture the monitor that contains the Roblox window, so secondary monitors, negative monitor origins, and mixed display scaling keep OCR coordinates aligned.
- Clicks use Windows `SendInput` in absolute virtual-desktop coordinates. RTA moves the pointer, checks it with `GetCursorPos`, pauses briefly, confirms the cursor stayed on the reply, then presses and releases the left mouse button with a short hold. E is sent by scan code.
- Keep Roblox in the foreground while scanning. RTA waits when another app is active and releases E if Roblox loses focus. The anti-idle pointer nudge stays inside the virtual desktop.
- Windows silently blocks synthetic input from a normal app to an app running as administrator (a UIPI elevation mismatch); the cursor can still move while clicks and E are ignored. RTA checks for this before clicking or holding E and offers to restart itself as administrator so both apps run at the same level.
- Switching tabs clears cached scan regions and retry state so scanning starts fresh when you return to the Desk Assistant.

## Shortcuts and input

Windows global shortcut recording uses `pynput`; the app monitors keyboard input while it is open. Keep the app and Roblox in the same interactive desktop session. Windows secure desktops, such as UAC prompts and lock screens, cannot be captured or controlled. The app can check for and download public GitHub releases without sign-in; update checking is optional and does not block startup.

## Safety and use

Start with **Automatic actions** turned off to review detections. Turn it on only when you want the app to click or send keys. Keep Roblox in the foreground while the Desk Assistant is running. It waits instead of acting when another app is active.

**Fintech tip:** prefer desk tasks. After a task completes and its green confirmation clears, sit at a different second-floor desk to get a new task immediately instead of waiting at the same one.

## License

RTA is released under the [MIT License](LICENSE).
