# Radiant Task Assistant

<p align="center">
  <img src="assets/RTA-transparent.png" alt="RTA logo" width="180">
</p>

**Radiant Task Assistant (RTA)** is a desktop helper for the Roblox game **Southwest Florida**. It watches the screen for supported job tasks, and includes separate **Autoclicker** and **Macro Recorder** tools for keyboard and mouse input. The Desk Assistant rules are specific to Southwest Florida; the Autoclicker and Macro Recorder are general-purpose tools.

> **Use responsibly:** RTA is an unofficial helper and is not affiliated with Roblox Corporation. Automation may violate the game's rules and put your account at risk, so supervise it while it runs. Screen reading stays on your computer; the only network activity is optional update checks against GitHub releases.

## How it works

### Desk Assistant

- **Finding tasks:** RTA scans the play area below the HUD for supported desk requests and labelled E prompts. It remembers where it found a prompt so later scans are faster, and falls back to a full-area scan when a cached crop misses.
- **AFK mode:** Turn on **AFK mode** when the camera stays still. RTA checks cached monitor and phone prompt crops first, then falls back to a full-area scan if neither matches. A successful full scan refreshes the cached crops.
- **Desk requests:** PC restarts, payment and checkout checks, chargebacks, merchant onboarding reminders, and receipt resends are handled at the desk. RTA selects a clearly positive reply, makes one quick scan for the task's E prompt, then sends the expected E hold even if the changing label is unreadable. For a new call or email prompt, it still waits for a supported **Answer Call** or **Answer Email** badge before opening the next request.
- **E prompts:** Prompt labels change with the task, so RTA reads the current label instead of expecting a fixed phrase. It holds E for three seconds, rechecks the prompt, and retries up to three times while it remains. E releases immediately if scanning stops, **Automatic actions** is turned off, or Roblox loses focus.
- **Walking tasks:** For printing, copies, reports, shredding, and server or UPS errands, RTA clicks only a clearly recognized dismissal or non-walking alternative. It never accepts the errand or sends E. If no safe response is readable, it leaves the task untouched.
- **Shortcut copy:** When the task asks how to copy highlighted text, RTA selects the **Ctrl+C** reply and stops without pressing E.
- **Faster task loop:** Prefer desk tasks. After a task completes and its green confirmation clears, sit at a different second-floor desk to receive a new task immediately instead of waiting at the same one.
- **Unclear tasks:** If the task or reply cannot be read clearly, RTA waits and leaves it untouched rather than guessing. The **Activity Log** records what was detected and what it is waiting for.

### Autoclicker

- Choose a fixed interval (starting at 1 minute) or a random range, pick the left, right, or middle mouse button, and use either a set click count or repeat-until-stopped.
- Clicks pause without counting while RTA is in front and resume when you switch to another app.
- With **Automatic actions** off, the autoclicker runs in monitor-only mode, following the timing and repeat settings without sending clicks.

### Macro Recorder

- Records keyboard presses and releases with their timing, plus optional mouse movement, clicks, drags, and vertical wheel scrolling.
- Plays back with a three-second countdown, adjustable speed, and optional looping. Playback pauses if RTA comes to the front, releases held inputs, excludes paused time from the timeline, and resumes when you switch away.
- Saves and loads JSON recordings in `Documents/Radiant Task Assistant/Macros` by default. Starting a recording or playback stops task scanning and the autoclicker first so their synthetic input cannot enter the macro.

### Good to know

- RTA acts only while Roblox is in the foreground; otherwise it waits.
- Turn **Automatic actions** off to watch what RTA detects before allowing clicks and key presses.
- Toggle **Developer tools** to show **Automatic actions**, the **Restart** button, and the Activity Log. The activation shortcut, sound controls, and **AFK mode** stay visible.
- Choose **Theme** in the tab bar to switch between seven presets: **Amethyst** (the default), **Quartz** (light), **Obsidian**, **Onyx**, **Ruby**, **Jade**, and **Sapphire**. The choice is saved for the next launch.
- RTA keeps your computer awake while scanning so system sleep does not pause the scanner or drop the game connection.
- The Activity Log keeps the whole session; choose **Load earlier** to bring back older entries.

## Requirements and install

- **macOS:** macOS 15 or later on Apple silicon. The packaged app includes the Apple Vision OCR helper and needs Tesseract as a throttled fallback. Screen Recording, Accessibility, and optional Input Monitoring permissions are required. See [the macOS guide](README-macOS.md).
- **Windows:** Windows 10 or 11 (64-bit). Uses built-in Windows OCR with a detailed focused re-read and Tesseract as a throttled fallback. See [the Windows guide](README-Windows.md).
- **Downloads:** Tagged GitHub releases provide a macOS disk image and update archive, plus a Windows installer and portable archive. Installs from 0.6.x should download and install a current release manually once because the app bundle was renamed; automatic updates resume after that.

## Quick start

1. Install the app and grant the permissions described in your platform guide.
2. Open Roblox, bring the task card or E prompt into view, and keep Roblox in front.
3. Select **Start task scanning**, or use the **Autoclicker** or **Macro Recorder** tab for those tools.
4. Watch **Current Activity** for detections and wait states, and open the **Activity Log** when you need details.

See [CHANGELOG.md](CHANGELOG.md) for release notes and [CHANGELOG-PRE-RELEASE.md](CHANGELOG-PRE-RELEASE.md) for detailed pre-1.0 development history.

## Updating

Release builds check for newer public releases and download them in the background. Choose **Restart to update** inside RTA or let the update install when the app next closes. The platform guides cover permissions, manual installs, and troubleshooting.

## Report an issue

Please open a [GitHub issue](https://github.com/jurritskyy/Radiant-Task-Assistant/issues) with your platform and OS version, the RTA version, what you did, what happened, and any relevant Activity Log lines. Please do not attach screenshots or files containing private information.

## License

RTA is released under the [MIT License](LICENSE).

The license covers the source code. The "Radiant Task Assistant" name and logo are not licensed, so forks and reuploads should ship under their own name and icon.
