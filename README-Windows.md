# Radiant Task Assistant on Windows

**Radiant Task Assistant (RTA)** is a desktop helper for supported job tasks and labelled E prompts in the Roblox game **Southwest Florida**. It includes separate **Autoclicker** and **Macro Recorder** tools on their own tabs. RTA is an unofficial helper and is not affiliated with Roblox Corporation; automation may violate the game's rules and risk your account, so supervise it while it runs. Screen reading happens locally on your PC; the only network activity is optional update checks against GitHub releases.

## Requirements

**If you download the app:**

- Windows 10 or 11 (64-bit), with Roblox running in a normal desktop session
- Built-in Windows OCR (`Windows.Media.Ocr`) with an installed OCR-capable language (normally English) for screen text recognition. Focused checks use a larger, more detailed OCR crop; Tesseract OCR is a throttled fallback. RTA offers a `winget` install for Tesseract when needed (see below).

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

Double-click `Open Radiant Task Assistant.bat`. It checks and installs everything the scanner needs before starting:

1. Python 3.12 or newer (`py -3` or `python`; it opens the download page if none is found),
2. the `.venv` environment, created on first run,
3. the pinned packages from `requirements.txt`, installed only when that file changes,
4. Tesseract OCR through `winget` when it is missing (or opens the UB Mannheim installer page if `winget` is unavailable),
5. then the app itself.

The window stays open on errors so the message can be read. From a Command Prompt you can also pass `--check` to install everything without starting the app, or `--reinstall` to rebuild `.venv` from scratch.

To do it by hand instead (use Python 3.12 or later; if you have several Python versions, pass yours explicitly, for example `py -3.12 -m venv .venv`):

```powershell
py -3 -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python roblox_task_assistant_qt.py
```

## Install or build

For most users, download the Windows setup installer from the latest public GitHub Release and run it. The installer places the app under your user profile and adds Start Menu and optional desktop shortcuts. The installer is unsigned, so if Windows SmartScreen blocks it, choose **More info**, then **Run anyway**. If needed, RTA offers a Tesseract install flow when Tesseract is required.

To build locally, run `build_windows.bat`. It creates a portable app folder at `dist\Radiant Task Assistant\Radiant Task Assistant.exe`. The script must run on Windows; a macOS build cannot produce or verify a Windows executable.

## Screen reading and input on Windows

### Job Assistant

- **Task detection:** Built-in Windows OCR performs fast full-frame scans of the play area below the HUD and re-reads focused task-card and reply crops with a larger, more detailed image. Tesseract is a throttled fallback. RTA remembers where it found a prompt so later scans are faster, and rescans the full play area when a cached crop misses. AFK mode checks cached monitor and phone crops first.
- **Desk requests:** PC restarts, payment and checkout checks, chargebacks, merchant onboarding reminders, and receipt resends are handled at the desk. RTA selects a clearly positive reply, makes one quick scan for the task's E prompt, then sends the expected E hold even if the changing label is unreadable. At the desk it still requires a supported **Answer Call** or **Answer Email** prompt before opening the next request.
- **E prompts:** Prompt labels change with the task, so RTA reads the current label instead of expecting one fixed phrase. It holds E for three seconds, rechecks the prompt, and retries up to three times while it remains unchanged. E releases immediately if scanning stops, **Automatic actions** is turned off, or Roblox loses focus.
- **Walking tasks:** For printing, copies, reports, shredding, and server or UPS errands, RTA clicks only a clearly recognized dismissal or non-walking alternative. It never accepts the errand or sends E. If no safe response is readable, it leaves the task untouched.
- **Shortcut copy:** For the highlighted-text copy question, RTA selects **Ctrl+C** and stops without pressing E.
- **Faster task loop:** Prefer desk tasks. After a task completes and its green confirmation clears, sit at a different second-floor desk to get a new task immediately instead of waiting at the same one.
- **Unclear tasks:** If the task or reply cannot be read clearly, RTA waits and leaves it untouched rather than guessing.

### Autoclicker

- Choose a fixed interval (starting at 1 minute) or random range, pick the left, right, or middle mouse button, and use a set click count or repeat-until-stopped.
- Clicks pause without counting while RTA is in front and resume when you switch to another app.
- With **Automatic actions** off, it runs in monitor-only mode without sending clicks.

### Macro Recorder

- Records keyboard presses and releases with timing, plus optional mouse movement, clicks, drags, and vertical wheel scrolling.
- Plays back after a three-second countdown with adjustable speed and optional looping. Playback pauses if RTA comes to the front, releases held inputs, excludes paused time from the timeline, and resumes when you switch away.
- Saves and loads JSON macros in `Documents\Radiant Task Assistant\Macros` by default. Starting a recording or playback stops task scanning and the autoclicker first. See the in-app guide for focus behavior, permissions, and limits.

### Windows input details

- RTA captures the monitor containing the Roblox window, so secondary monitors, negative monitor origins, and mixed display scaling keep OCR coordinates aligned.
- Clicks use Windows `SendInput` in absolute virtual-desktop coordinates: RTA moves the pointer, confirms it with `GetCursorPos`, hovers briefly, confirms the cursor stayed on the reply, then clicks. E is sent by scan code and released if Roblox loses focus.
- Windows silently blocks synthetic input from a normal app to an elevated app (UIPI). Before clicking or holding E, RTA detects the elevation mismatch and offers to restart itself as administrator so both apps run at the same privilege level.
- Keep Roblox and RTA in the same interactive desktop session. Windows secure desktops such as UAC prompts and lock screens cannot be captured or controlled.
- Global shortcut recording uses `pynput`. Switching tabs clears cached scan regions and retry state so scanning starts fresh when you return to the Job Assistant.
- The scanner relies on the built-in Windows OCR language pack (normally English). If Windows OCR is unavailable, RTA falls back to Tesseract.
- Click the **↺** header timer to reset the active tab's clock (or focus it and press Enter or Space). Starting or stopping the autoclicker resets its clock too.

## Interface

- Choose **Theme** in the tab bar to switch between the seven app themes; your choice is saved for the next launch.
- The Activity Log keeps the whole session; choose **Load earlier** to bring back older entries.

## Safety and use

Start with **Automatic actions** turned off to review detections. Turn it on only when you want the app to click or send keys. Keep Roblox in the foreground while the Job Assistant is running; it waits instead of acting when another app is active.

**Fintech tip:** prefer desk tasks. After a task completes and its green confirmation clears, sit at a different second-floor desk to get a new task immediately instead of waiting at the same one.

## License

RTA is released under the [MIT License](LICENSE).
