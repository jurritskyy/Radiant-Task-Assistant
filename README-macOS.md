# Radiant Task Assistant

**Radiant Task Assistant (RTA)** is a desktop helper for the E prompts and desk tasks in the Roblox game **Southwest Florida**. Those detection and task-response features are specific to that game. The Autoclicker is a separate configurable tool, and the Macro Recorder is its own feature area. On macOS, RTA uses Apple Vision fast OCR with Tesseract for focused checks and fallback; on Windows, it uses built-in Windows OCR with Tesseract as fallback. Text positions and task rules locate dialogue, choices, and labelled action prompts. The scanner is experimental; use monitor-only mode first and supervise it while it runs. RTA is an unofficial helper and is not affiliated with Roblox Corporation; automation may violate the game's rules and risk your account. Screen reading happens locally on your Mac; the only network activity is optional update checks against GitHub releases.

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

After setup, open `Open Radiant Task Assistant.command` in Finder. You can also launch it from an activated environment:

```bash
source .venv/bin/activate
python3 roblox_task_assistant_qt.py
```

## Install or build

For most users, download **RTA-macos.dmg** from the latest public GitHub Release and open it. In the installer window, drag **Radiant Task Assistant** across the arrow onto **Applications**. The app is signed with a persistent self-signed identity but is not notarized by Apple, so macOS may refuse to open it the first time. Open it once, then go to **System Settings > Privacy & Security** and choose **Open Anyway** for Radiant Task Assistant, then confirm. Afterwards, grant the permissions described in First-time setup above.

To build locally, run `build_macos_app.command` to create `dist/Radiant Task Assistant.app`. When `swiftc` is available, the build also bundles a prebuilt Vision helper so packaged runs do not need the Swift command line tools. The app needs Tesseract for focused checks and fallback; if it is missing, RTA offers to launch `brew install tesseract` in Terminal. RTA automatically searches standard Homebrew locations when launched from Finder. It also needs Screen Recording, Accessibility, and optional Input Monitoring permissions. The app can check for and download public GitHub releases without a saved GitHub credential. If GitHub sign-in is available, the app may also use it. It downloads updates in the background, then installs one when you choose **Restart to update** or next close the app.

## Use

1. Open Roblox and bring the task dialogue or action prompt into view.
2. Start the assistant and keep Roblox in the foreground. The assistant will wait if another app is active.
3. Turn on the standalone **Developer tools** pill to show the **Automatic actions** card, Restart button, Activity Log, and shortcut sound controls. For a first run, turn **Automatic actions** off to monitor what it recognizes; turn it on only when you want clicks and key presses. Use **Record** there to save a modifier-plus-key shortcut. The app uses native macOS key monitoring and requires Input Monitoring permission for global shortcuts. Pick an optional MP3 to play on shortcut toggles; the Dock briefly indicates the same action.
4. Watch **Current Activity** for detections and wait states. Use **Start task scanning** and **Stop task scanning** for the Southwest Florida feature. When Developer tools is off, the Automatic actions card, Restart controls, and Activity Log are hidden. Autoclicker and Macro Recorder have their own tabs and controls.

The scanner runs one Vision fast OCR pass on the play area below the top HUD strip and uses returned text boxes to identify task and response text. The E-key badge is small and can be hard to read, so it confirms likely supported labels with a focused Tesseract scan. RTA looks for Tesseract in standard Homebrew locations even when launched from Finder. The packaged app includes a prebuilt Vision helper; in source runs, Swift command line tools are used to compile the native helper in the background. The assistant uses Tesseract while that helper builds and continues to use it if Vision cannot start. Task scans run every 0.35 seconds. After it selects a supported desk-task reply, it pauses briefly and makes one fast scan for the task-specific E prompt. If the label is not found, it sends E anyway because that follow-up is guaranteed. New email and call prompts require a supported prompt label; a clear Answer Call label can still trigger E if OCR misses its badge. If it recognizes a desk task but cannot read a safe positive reply clearly, it leaves the task alone.

## What it handles

- **Desk requests:** supported PC restarts, payment and checkout checks, chargebacks, merchant onboarding reminders, and customer-receipt resends. It selects a clearly positive reply (for example, **Sure thing**, **Will do**, or **On it**), then sends the expected E hold after the reply closes, without depending on the changing task-action label. At the desk it still checks the labelled **Answer Email** or **Answer Call** prompt before opening the next request. The E badge scan now retries multiple localized OCR readings to handle UI scaling and translucent prompt backgrounds; ordinary task-message words such as “update” are not treated as an action prompt. It holds E for 3 seconds, then rechecks the same crop and retries up to three times while the prompt is unchanged. Keys are posted from a HID event source; if another app holds macOS Secure Input, RTA reports that instead of claiming E was sent.
- **Highlighted-text shortcut:** selects **Ctrl+C** and stops; if the broad OCR pass misses the buttons, it re-reads the response area with a focused scan. It does not press E.
- **Walking-task dismissal:** for printing, copies, reports, shredding, and server or UPS errands, it clicks only a clearly recognized decline or non-walking alternative. Screenshot-confirmed choices include **Maybe later**, **Nah**, **I'm on break**, **I'm a little busy at the moment**, **It's probably fine**, **I'll keep the copy**, **I'll just email the PDF**, and **I'll delete the report**. It does not accept the errand or send E for it. If no clear dismissal is visible, it leaves the task untouched.
- **Fintech task loop:** prefer desk tasks. After a task completes and its green confirmation clears, sit at a different second-floor desk to get a new task immediately instead of waiting at the same one.
- **Unclear tasks or replies:** left untouched rather than guessed. Destructive or refusal options are not treated as positive replies.

## Troubleshooting

- **“Waiting: bring Roblox to the foreground”**: click Roblox and keep it active. The assistant will not send input while another app is in front.
- **It sees the task but does not choose a reply**: make sure the full task dialogue and response buttons are visible, wait for the display to settle, and review the OCR details in Activity Log. It intentionally does not click if it cannot identify a safe positive option.
- **Vision unavailable**: Tesseract is used automatically. The packaged app includes the Vision helper; in source runs, install Apple’s Swift command line tools to enable it. Tesseract is still needed for the focused E-key check and fallback.
- **Screen capture or click/key permissions fail**: for the packaged app, check Screen Recording and Accessibility for **Radiant Task Assistant**; for source runs, check the terminal app. Quit and reopen the same app. If a toggle is already on, open **Updates > Permissions** and choose **Repair and Relaunch** to clear a stale record from an older build. If the packaged app was moved after permission was granted, remove its old Screen Recording entry and add the Applications copy.

## Release notes

The app includes a **Changelog** button at the bottom of the main window. The full release history is also in [CHANGELOG.md](CHANGELOG.md).

## Updating

The main scanner and version are in `roblox_task_assistant.py`; Windows capture/input adapters are in `rta_platform.py`, the OCR data model and scan state are in `rta_model.py`, OCR engines are in `rta_ocr.py`, and the Qt interface is in `roblox_task_assistant_qt.py`. When preparing a new release, update `APP_VERSION` in the scanner module, the Inno Setup fallback version in `Radiant Task Assistant.iss`, and add a matching `## <version>` section to `CHANGELOG.md` — the release workflow checks that they agree with the release tag. The launcher runs the project-local `.venv` when it exists.

## License

RTA is released under the [MIT License](LICENSE).
