# Radiant Task Assistant

**Radiant Task Assistant (RTA)** is a desktop helper for the E prompts and supported desk tasks in the Roblox game **Southwest Florida**. It also includes separate **Autoclicker** and **Macro Recorder** tools on their own tabs. RTA is an unofficial helper and is not affiliated with Roblox Corporation; automation may violate the game's rules and risk your account. Screen reading happens locally on your Mac; the only network activity is optional update checks against GitHub releases.

## Requirements

**If you download the app:**

- macOS 15 or later on Apple silicon (M1 or newer Macs). The packaged build does not support Intel Macs.
- Tesseract OCR for screen text recognition (`brew install tesseract`; RTA detects common Homebrew paths even when launched from Finder, and offers this install the first time you start scanning). The packaged app includes the Apple Vision helper, so no Swift tools are needed.
- macOS Screen Recording and Accessibility permissions (Input Monitoring too if you want the global activation shortcut; the Macro Recorder needs Input Monitoring for keyboard capture and Accessibility for mouse capture and playback)

**If you run from source:**

- macOS 15 or later on Apple silicon
- Python 3.12 or later and the pinned packages in `requirements.txt`
- Tesseract OCR as above
- Swift command line tools for the native Apple Vision fast OCR backend (optional; Tesseract remains the fallback, and RTA compiles the helper in the background when `swiftc` is available)

## First-time setup

For Windows setup and build steps, see [README-Windows.md](README-Windows.md). The steps below describe macOS.

Make sure your `python3` is version 3.12 or later (`python3 --version`); if your default `python3` is older, use your newer interpreter (for example `python3.12` or `python3.14`) in place of `python3` below.

From the project folder:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
python3 -m pip install -r requirements.txt
```

If Tesseract is missing when you start scanning, RTA offers to open Terminal and run the Homebrew install command. Review the command there and leave Terminal open until it finishes. You can also install it manually:

```bash
brew install tesseract
```

In **System Settings > Privacy & Security**, allow Screen Recording and Accessibility for the app that runs the assistant. For the packaged app, enable **Radiant Task Assistant**; when running from source, enable your terminal app (usually Terminal). Allow Input Monitoring too if you want to use the global activation shortcut. Quit and reopen the same app after changing permissions. If you granted access before moving the packaged app into Applications, remove the old permission entry and add the copy in Applications.

### Permissions after updates

Release builds use a persistent self-signed identity (`RTA Self-Signed App`), so macOS keeps Screen Recording, Accessibility, and Input Monitoring grants across normal updates. RTA also checks the downloaded app's designated requirement before installing and refuses an automatic update if the signing identity changed.

If a permission toggle looks enabled but RTA still reports no access, macOS is matching a record from an older build. Open **Updates > Permissions** and choose **Repair and Relaunch**. That clears only RTA's stale records; enable the permissions once more, and later updates keep them.

Run the copy in **Applications**. Older builds in `dist/` share the same bundle identifier, so launching them can create a second, stale permission entry.

## Launch

Double-click `Open Radiant Task Assistant.command` in Finder. It checks and installs everything the scanner needs before starting:

1. a Python 3.12 or newer interpreter (it opens the download page if none is found),
2. the `.venv` environment, created on first run,
3. the pinned packages from `requirements.txt`, installed only when that file changes,
4. Tesseract OCR, installed with Homebrew when it is missing,
5. a reminder if macOS Screen Recording access is still not granted.

The window stays open on errors so the message can be read. Two options are available if you run it from Terminal:

```bash
./Open\ Radiant\ Task\ Assistant.command --check      # install everything, do not start the app
./Open\ Radiant\ Task\ Assistant.command --reinstall  # rebuild .venv from scratch
```

You can also launch it from an activated environment:

```bash
source .venv/bin/activate
python3 roblox_task_assistant_qt.py
```

## Install or build

For most users, download **RTA-macos.dmg** from the latest public GitHub Release and open it. In the installer window, drag **Radiant Task Assistant** across the arrow onto **Applications**. The app is signed with a persistent self-signed identity but is not notarized by Apple, so macOS may refuse to open it the first time. Open it once, then go to **System Settings > Privacy & Security** and choose **Open Anyway** for Radiant Task Assistant, then confirm. Afterwards, grant the permissions described in First-time setup above.

To build locally, run `build_macos_app.command` to create `dist/Radiant Task Assistant.app`. When `swiftc` is available, the build also bundles a prebuilt Vision helper so packaged runs do not need the Swift command line tools. The app needs Tesseract as a throttled fallback; if it is missing, RTA offers to launch `brew install tesseract` in Terminal. RTA automatically searches standard Homebrew locations when launched from Finder. It also needs Screen Recording, Accessibility, and optional Input Monitoring permissions. The app can check for and download public GitHub releases without a saved GitHub credential. If GitHub sign-in is available, the app may also use it. It downloads updates in the background, then installs one when you choose **Restart to update** or next close the app.

## Use

1. Open Roblox and bring the task card or E prompt into view.
2. Select **Start task scanning** and keep Roblox in the foreground. RTA waits if another app is active.
3. Turn on **Developer tools** to show **Automatic actions**, the **Restart** button, and the **Activity Log**. For a first run, turn **Automatic actions** off to monitor detections, then turn it on when you want clicks and key presses. Use **Record** to save a modifier-plus-key shortcut. The app uses native macOS key monitoring and requires Input Monitoring permission for global shortcuts. Pick an optional MP3 to play on shortcut toggles; the Dock briefly indicates the same action. The activation shortcut, sound controls, and **AFK mode** stay visible; turn on **AFK mode** when the camera stays still to check cached monitor and phone crops before a full-area scan.
4. Watch **Current Activity** for detections and wait states. Use **Stop task scanning** to pause. Autoclicker and Macro Recorder have their own tabs and controls. Click the **↺** header timer to reset the active tab's clock (or focus it and press Enter or Space).
5. Choose **Theme** in the tab bar to switch between the seven app themes; your choice is saved for the next launch.

## How it works

### Desk Assistant

- **Task detection:** Apple Vision performs fast full-frame scans of the play area below the HUD and re-reads focused task-card and reply crops with its accurate model. Tesseract is a throttled fallback. RTA captures the display that holds the Roblox window, so secondary monitors work too. It remembers where it found a prompt so later scans are faster, and rescans the full play area when a cached crop misses. AFK mode checks cached monitor and phone crops first. The packaged app includes the Apple Vision helper, so no Swift command line tools are needed; source runs compile the helper in the background and use Tesseract while it builds.
- **Desk requests:** PC restarts, payment and checkout checks, chargebacks, merchant onboarding reminders, and receipt resends are handled at the desk. RTA selects a clearly positive reply, makes one quick scan for the task's E prompt, then sends the expected E hold even if the changing label is unreadable. At the desk it still requires a supported **Answer Call** or **Answer Email** prompt before opening the next request.
- **E prompts:** Prompt labels change with the task, so RTA reads the current label instead of expecting one fixed phrase. It holds E for three seconds, rechecks the prompt, and retries up to three times while it remains unchanged. E releases immediately if scanning stops, **Automatic actions** is turned off, or Roblox loses focus. Keys are posted from a HID event source; if another app holds macOS Secure Input, RTA reports that instead of claiming E was sent.
- **Walking tasks:** For printing, copies, reports, shredding, and server or UPS errands, RTA clicks only a clearly recognized dismissal or non-walking alternative. It never accepts the errand or sends E. If no safe response is readable, it leaves the task untouched. Recognized choices include **Maybe later**, **Nah**, **I'm on break**, **I'm a little busy at the moment**, **It's probably fine**, **I'll keep the copy**, **I'll just email the PDF**, and **I'll delete the report**.
- **Shortcut copy:** For the highlighted-text copy question, RTA selects **Ctrl+C** and stops without pressing E.
- **Faster task loop:** Prefer desk tasks. After a task completes and its green confirmation clears, sit at a different second-floor desk to get a new task immediately instead of waiting at the same one.
- **Unclear tasks:** If the task or reply cannot be read clearly, RTA waits and leaves it untouched rather than guessing. Destructive or refusal options are not treated as positive replies.

### Autoclicker

- Choose a fixed interval (starting at 1 minute) or random range, pick the left, right, or middle mouse button, and use a set click count or repeat-until-stopped.
- Clicks pause without counting while RTA is in front and resume when you switch to another app.
- With **Automatic actions** off, it runs in monitor-only mode without sending clicks.

### Macro Recorder

- Records keyboard presses and releases with timing, plus optional mouse movement, clicks, drags, and vertical wheel scrolling.
- Plays back after a three-second countdown with adjustable speed and optional looping. Playback pauses if RTA comes to the front, releases held inputs, excludes paused time from the timeline, and resumes when you switch away.
- Saves and loads JSON macros in `Documents/Radiant Task Assistant/Macros` by default. Starting a recording or playback stops task scanning and the autoclicker first. See the in-app guide for focus behavior, permissions, and limits.

## Troubleshooting

- **“Waiting: bring Roblox to the foreground”**: click Roblox and keep it active. The assistant will not send input while another app is in front.
- **It sees the task but does not choose a reply**: make sure the full task dialogue and response buttons are visible, wait for the display to settle, and review the OCR details in Activity Log. It intentionally does not click if it cannot identify a safe positive option.
- **Vision unavailable**: Tesseract is used automatically. The packaged app includes the Vision helper; in source runs, install Apple’s Swift command line tools to enable it. Tesseract is still needed as a fallback.
- **Screen capture or click/key permissions fail**: for the packaged app, check Screen Recording and Accessibility for **Radiant Task Assistant**; for source runs, check the terminal app. Quit and reopen the same app. If a toggle is already on, open **Updates > Permissions** and choose **Repair and Relaunch** to clear a stale record from an older build. If the packaged app was moved after permission was granted, remove its old Screen Recording entry and add the Applications copy.

## Release notes

The app includes a **Changelog** button at the bottom of the main window. Its **Pre-release history** link opens the detailed pre-1.0 notes on a separate page. The same notes are also in [CHANGELOG.md](CHANGELOG.md) and [CHANGELOG-PRE-RELEASE.md](CHANGELOG-PRE-RELEASE.md).

## Updating

The main scanner and version are in `roblox_task_assistant.py`; platform capture/input backends and keep-awake helpers are in `rta_platform.py`, the OCR data model and scan state are in `rta_model.py`, OCR engines are in `rta_ocr.py`, app themes are in `rta_theme.py`, and the Qt interface is in `roblox_task_assistant_qt.py`. When preparing a new release, update `APP_VERSION` in the scanner module, the Inno Setup fallback version in `Radiant Task Assistant.iss`, and add a matching `## <version>` section to `CHANGELOG.md` — the release workflow checks that they agree with the release tag. The launcher runs the project-local `.venv` when it exists.

## License

RTA is released under the [MIT License](LICENSE).
