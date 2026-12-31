# Changelog

Release notes for Radiant Task Assistant. Versions before 1.0.0 were private development builds; see [Pre-release history](CHANGELOG-PRE-RELEASE.md) for the detailed notes.

## 1.1.0 — Faster scanning, one-click setup, app themes, and a consistent interface (2026-12-31)

### Faster scanning

- Skips OCR when the task area has not changed, while still refreshing at least every 0.9 seconds so real changes are picked up. Over a static second this cut OCR reads from roughly 36 to 2.
- Compares changes against the frame the cached scan was read from, so a small E badge or a slowly fading card triggers a fresh read instead of waiting for the heartbeat.
- Samples below the top HUD strip, so cash counters, payout timers, and minimaps no longer keep the scanner busy.
- Sends raw grayscale frames to the bundled Apple Vision helper instead of colour JPEGs, making frame preparation much faster and avoiding image decoding in the helper.
- Reports malformed Vision requests separately from failed recognition, and gives the first Vision request a longer cold-start timeout so a slow helper launch cannot cause repeated timeouts.
- Fixes AFK mode going blind after a missed scan.
- An idle screen now stays on the frame gate. Previously the gate only engaged once a scan recognised a task, so a screen with no supported task text fell through to the Tesseract rescues every cycle; measured over a static six seconds, an idle scanner ran 14 Tesseract passes and now runs one.
- While native OCR is healthy, Tesseract is a throttled rescue path (at most every four seconds, and never twice on the same screen) instead of running on every cycle. A native OCR failure lifts the throttle for two seconds, so a stalled helper still degrades to the old fallback speed.
- Each rescue scope keeps its own throttle, so a missed prompt crop or reply crop no longer suppresses the full-frame, task-step, and dialogue rescues on the same screen.
- When Windows OCR is unavailable, full Tesseract scans keep the normal task-scan pacing instead of running every cycle.
- AFK-mode crop hits are remembered for the gate too, so a still screen with a cached monitor or phone crop is not re-read either.

### More accurate reads

- macOS asks Apple Vision for the accurate model on the task-card and reply crops whenever the fast full-frame pass finds no usable text, the reply still needs an accurate check, or the positive reply would otherwise be inferred from button layout. The fast model stays the default for full-frame scans.
- Windows gets the same detail hint: focused crops upscale up to 2x while the scaled bitmap stays under an 8-megapixel budget, so 4K reply cards are read larger than before. Full-frame scans keep their existing scale, and detailed reads get a longer response deadline so a large crop does not spuriously retire the OCR worker.
- Vision now returns its two runner-up readings for each line, and the matchers use them when the top guess does not classify a task, does not read as a known positive reply, does not match a walking dismissal, or does not read as Ctrl+C. This recovers faint italic labels the recogniser garbles.
- Prompt-label matching rejects conjugated ordinary phrases such as "Answering calls" or "Opened email", and allows at most two token-level OCR slips against a known label, so dialogue text cannot be mistaken for an E prompt.
- Subtracts the per-cycle copy of the captured frame: the Apple Vision request is written with one `writev` instead of joining the header and pixel buffer into a fresh multi-megabyte `bytes` object.

### macOS display selection

- Captures the display that holds the Roblox window instead of always the main display, so scanning and clicking are correct when Roblox runs on a secondary monitor. Clicks already used the captured monitor's rect; this feeds it.
- The Vision helper refuses a truncated request body before slicing it, which previously crashed the helper instead of reporting a decode error.

### Reliability

- Stops the desk task-step HUD (**Current task step: Open email**) from classifying an open dialogue card as desk work, so a walking errand such as shredding is never accepted with **On it** when the fast pass misses its request line. With the card body unreadable, the task stays untouched until a focused read identifies it, and the task-step rescue no longer fires while a dialogue card is on screen.
- Keeps anti-idle effective when the pointer is not over the captured Roblox display (another monitor, the menu bar, or outside the primary display bounds): the nudge now wiggles inside the game's display and then restores the cursor, instead of moving the pointer wherever it happened to sit, so Roblox actually receives the movement and the session is not disconnected for idling.
- Keeps the computer awake while scanning so system sleep cannot freeze the scanner or drop the game connection.
- Restart gives an in-flight scan a short grace period and then relaunches without waiting for slow OCR to finish, so the Restart button cannot hang behind a stalled scan cycle.
- Pauses Autoclicker and Macro Recorder input while RTA is focused. The autoclicker pauses without advancing its run, macro recording ignores input aimed at RTA, and macro playback pauses, releases held inputs, excludes paused time, and resumes when focus returns to the game.
- Replaces the Windows updater batch script with a hidden PowerShell updater that handles an already-exited app, installs from a temporary folder, validates the new build, retries the swap with rollback, and logs to `%TEMP%\rta-update-install.log`.
- Detects Windows elevation mismatches before clicking or holding E, and offers a one-time prompt to restart RTA as administrator when Roblox is elevated and RTA is not.
- Tolerates brief failures to identify the foreground app while E is held, while still releasing E immediately when another app takes focus or focus cannot be confirmed for half a second.
- Treats “Can't do it!” as a walking-task dismissal and recognizes “Disputes is busy enough.” and “I'm in the middle of something!” as desk dismissals.
- Stops a completed Ctrl+C shortcut copy task from blocking later labelled E prompts. The copy guard now covers only a short 1.5-second transition and clears when scanning starts or resets.

### Easier setup

- The double-click launchers now install what the scanner needs before starting RTA: Python 3.12+, `.venv`, pinned packages from `requirements.txt` when that file changes, Tesseract when missing (Homebrew on macOS, `winget` on Windows), and a macOS Screen Recording reminder.
- Both launchers accept `--check` to set up without launching the app and `--reinstall` to rebuild the environment.

### Interface

- Renames the Desk Assistant tab to **Job Assistant**, since it handles all supported Southwest Florida job tasks, not only desk tasks.
- Adds a collapsible work-in-progress **Job** selector to the Job Assistant tab, showing the current job when closed: **Fintech** is available now, and **Edy's Guns & Ammo** is listed as coming soon.
- Adds **Theme** in the tab bar with seven presets: **Amethyst** (the original violet look, still the default), **Quartz** (light), **Obsidian** (soft charcoal black), **Onyx** (true black), **Ruby**, **Jade**, and **Sapphire**. Choosing a theme previews it live across the window, dialogs, startup screen and custom-painted controls; **Cancel** restores the previous theme, and the saved choice is remembered for the next launch. Amethyst is marked **DEFAULT**.
- Theme changes dissolve instead of cutting: the previous look is held in a snapshot that fades out over the restyled window, theme picker included, so previewing, applying and cancelling all crossfade, and quick successive picks chain without flashing. The selector's swatch cards fade their hover outline and selected ring in and out rather than snapping them on, and the fade ignores mouse events so the picker stays clickable throughout.
- Quartz uses dark stars on its light backdrop, translucent surfaces that let the starfield show through, and neutral grey action buttons, while Quartz, Obsidian and Onyx each get a logo mark that stays legible against their background. Onyx gets white stars.
- Shows detailed pre-1.0 history on its own page, opened from the Changelog's Pre-release history link, with the full notes bundled in `CHANGELOG-PRE-RELEASE.md`.
- Adds a randomized field of 240 background stars that changes on every launch, with noticeable gentle brightness swings. The startup splash gets its own twinkling starfield, pulsing logo glow, and smooth progress bar tied to real startup stages, with at least 1.4 seconds on screen.
- Brings the startup glow into the main window: a pulsing halo behind the header logo, soft violet auras across the backdrop, violet-tinted card borders and gradients, and a status pill that lights up while scanning, recording, or playing.
- Cross-fades the Dock/taskbar app icon from the normal logo to its glowing variant with a small extra star whenever RTA is scanning, autoclicking, or recording/playing a macro, then fades back when idle or paused.
- Fixes laggy scrolling on the main tabs: cards no longer use per-card drop-shadow effects that repainted offscreen buffers on every scroll frame, and the starfield pauses its twinkle while a view is scrolling and resumes once it settles.
- The Autoclicker now starts with a 1-minute click interval.
- Restores the Developer tools transition, with developer-only sections expanding, collapsing, and reversing direction smoothly and Restart buttons fading in and out.
- Keeps the whole session's Activity Log. Recent messages still appear instantly, while a **Load earlier** button brings older entries back instead of discarding them.
- Preserves your scroll position when loading earlier messages, and stops new messages from moving the view while you are scrolled up.
- Unifies Activity Log and Developer tools labels across all three tabs, with even card spacing on the Autoclicker tab.
- Smoothes fades for the status badge, Current Activity, and header subtitle without shifting text or layout, collapses the outgoing page up and expands the new page down when switching tabs, and keeps dialogs centered while they fade in.
- Gives the header uptime clocks fixed-width tabular digits so they do not jitter every second, and keeps Sound effects cards closed on inactive tabs when SFX is turned off.
- Fixes the header status pill clipping the end of **Recording**, and keeps the page from scrolling to the bottom when starting or stopping the autoclicker or scan controls. The autoclicker header clock keeps accumulating across runs and resets only from the timer badge.
- Recalculates cards, scroll content, and scrollbar ranges on every animation frame, so enabling Developer tools and toggling Activation SFX resize smoothly without chunking or a final snap.
- The header timer badge is clickable and shows a **↺** icon. Click it (or focus it and press Enter or Space) to reset the active tab's clock, including Job Assistant and Macro Recorder. The Autoclicker clock still resets when a run starts or stops.
- Adds tactile motion across the interface: buttons fade in a hover sheen, dip on press, and ripple from the click point; switching tabs pulses the newly active tab; guide toggles rotate a chevron and crossfade their label; spinbox arrows and dropdown chevrons animate between states; pill switches, repeat-mode switches, the volume slider handle, and the header timer badge respond with hover and press transitions.
- Keeps the Current Activity panel compact below the Start and Stop buttons, gives it a little extra breathing room with the message centered vertically, and removes the text offset that made new activity messages jump between positions while fading in.
- Builds the Autoclicker and Macro Recorder pages during startup and pauses the starfield during page transitions, so switching tabs stays smooth.
- Widens the expanded **How it works** guides over a dark changelog-style inset, pairs the Autoclicker **Click options** and **Repeat** cards side by side, moves the active timer and **Up** clock under the status badge, gives the SFX Reset buttons an icon-only **↺** label, shifts Autoclicker numbers inward, trims bottom scroll padding, removes the Macro play shortcut row from the Autoclicker tab, and keeps controls from colliding.
- Lowers the minimum window size to **640 × 480**: below 880 px the Autoclicker **CLICK OPTIONS** and **REPEAT** cards stack vertically, and below 700 px the Macro Recorder run buttons wrap into two rows so nothing overlaps or clips.
- Animates the blurred backdrop and dialog card when in-window menus such as **Updates**, **Permissions**, notices, and confirmations open and close, and warns that **Releases** will redirect to GitHub in the web browser before opening it.

### Project

- Removes the Contributor License Agreement and CLA Assistant checks; contributions no longer require signing any agreement.
- Packs the macOS app icon directly into an `.icns` when `iconutil` refuses a valid iconset, which newer macOS releases do, so the Mac build no longer stops at the icon step.
- Adds tests for the idle gate, the per-scope Tesseract throttle, the accurate second-opinion and focused scans, the detailed Windows scale and timeout, the trailing quality flag, runner-up readings, macOS display selection, prompt-label inflections, timer-badge resets, the Autoclicker's 1-minute default, scrolling backdrop pauses, cross-platform rendering differences, and theme logo contrast.

## 1.0.8 — Windows elevation diagnostics, capture fallback, and affirmative replies (2026-12-20)

- Detects Windows UIPI elevation mismatches before sending E. When Roblox runs as administrator and RTA does not, Windows silently drops synthetic input; RTA now explains how to run both at the same privilege level.
- Uses the primary display when Windows reports no foreground window at launch, instead of failing with “Screen capture unavailable”.
- Accepts “No problem” as an affirmative reply while still rejecting negated labels such as “Absolutely not” and “Of course not”.

## 1.0.7 — Safer reply matching and E-hold cancellation (2026-12-20)

- Rejects negated reply labels such as “Absolutely not” and “Of course not” instead of matching their positive prefixes.
- Releases E immediately when scanning stops or Automatic actions is turned off, and does not count a cancelled hold against the retry limit.
- Shows the Macro Recorder Activity Log when Developer tools is switched on after that tab was opened.
- Fixes macro duration labels around the one-hour mark and for recordings longer than an hour.
- Guards dialogue-region detection against empty captures.

## 1.0.6 — Windows OCR recovery and diagnostics (2026-12-20)

- Retires the Windows OCR worker after repeated recognition failures, recovers without reinstalling after shutdown, and prefers installed English OCR.
- Skips scanning with a clear diagnostic when Windows cannot identify the foreground monitor, instead of silently capturing the primary display.
- Reports whether Windows accepted the E key event separately from whether OCR confirms the prompt advanced.

## 1.0.5 — Windows native OCR, multi-monitor input, and a modular scanner backend (2026-12-19)

- Adds built-in Windows OCR (`Windows.Media.Ocr`) as the fast full-frame scanner on Windows, with Tesseract for focused checks and fallback. OCR runs on a dedicated worker thread with timeout recovery and automatic restarts.
- Captures the monitor containing the Roblox window on Windows, keeping secondary monitors, negative origins, and mixed display scaling aligned.
- Sends Windows clicks through `SendInput` in virtual-desktop coordinates, verifies the pointer position before clicking, and sends E by scan code while checking the foreground process and releasing E if Roblox loses focus.
- Keeps anti-idle nudges inside the virtual desktop bounds, and skips a click when the active monitor changes during a stale-response recheck.
- Refreshes cached scan regions, retry counters, and capture rectangles when switching tabs while preserving an in-flight prompt or desk interaction.
- Splits platform I/O, OCR data, and OCR engines into `rta_platform.py`, `rta_model.py`, and `rta_ocr.py` with injectable capture, input, and OCR backends.
- Adds Windows PyWinRT OCR packages to `requirements.txt`, bundles them in the Windows build, runs the unit tests in Windows CI, and adds a frozen OCR smoke check.
- Tightens Windows input safety: only the Roblox player executable authorizes automatic input, and stale responses must still be visible and readable before clicking.
- Simplifies Tesseract preprocessing to grayscale with focused upscaling, and does not require Tesseract on Windows at startup; RTA offers to install it when a focused check needs it.
- Bounds Apple Vision helper pipes and adds timeouts and automatic restarts so a stalled helper cannot block scanning.

## 1.0.4 — Anti-idle nudge and a scanner stall fail-safe (2026-12-17)

- Infers an unreadable positive reply from the task card's button layout when two other buttons are clearly dismissals and one button has no readable label. This never runs for walking tasks.
- Recognizes smaller task and reply text, finds reply buttons below the detected task body, and keeps faint italic replies during stale-click rechecks.
- Keeps Roblox's 20-minute idle check from kicking an unattended session by nudging the pointer by one pixel and back every four minutes while scanning in automatic mode.
- Adds a scanner stall fail-safe: if the screen has not meaningfully changed for a minute, RTA clears cached regions and retry counters and retries with a fresh full scan.
- Ignores disconnect dialogs.

## 1.0.3 — Uptime indicators, Fintech tips, and steadier E presses (2026-12-15)

- Adds a header uptime indicator for each tab and a smaller session timer for how long RTA has been open.
- Adds Fintech task-loop tips to the in-app guide and READMEs.
- Sends E from a HID event source, warns when macOS Secure Input is swallowing synthetic keystrokes, and retries once when a prompt recheck fails.
- Checks Accessibility before clicking and confirms the pointer moved, so dropped clicks report the real cause instead of claiming success.
- Improves short reply detection and E badge detection with focused crops and lower confidence thresholds.

## 1.0.2 — Keep the app open when closing the Screen Recording prompt (2026-12-13)

- Closing the startup Screen Recording prompt now dismisses only the popup and keeps RTA running. Scanning waits until Screen Recording is granted.

## 1.0.1 — Fix walking-task dismissals and foreground log spam (2026-12-13)

- Fixes walking tasks being left untouched when the focused scan found a clear dismissal but the stale-click recheck relied only on Vision. The recheck now verifies with Tesseract on a fresh frame.
- Logs “bring Roblox to the foreground” once per episode instead of repeating it every few seconds.

## 1.0.0 — First public release (2026-12-13)

- First public release under the MIT License, with an anonymous public GitHub updater and updated READMEs.
- Adds the **Macro Recorder** tab with keyboard and mouse recording, playback countdown, speed control, optional looping, JSON save/load, and input release on stop.
- Renames the old Key Recorder feature to **Macro Recorder**.
- Stops task scanning and the autoclicker during macro recording and playback so synthetic input cannot leak into recordings.
- Keeps the activation shortcut working as the global record/stop control and includes it in recordings when it stops one.
- Fixes macOS memory growth in screen capture and the Apple Vision helper, and caps the Activity Log at 300 entries.
- Adds more walking-task dismissal handling, including “You do it, lazy bones.” and OCR-tolerant matching.
- Retries a response click when the same dialogue remains visible, and verifies a response is still on screen before clicking.
- Keeps tab labels and content width fixed when switching tabs, with a smooth collapse-and-expand tab transition.

## Pre-release history

Detailed notes for versions 0.4.0–0.6.11 and earlier are in [Pre-release history](CHANGELOG-PRE-RELEASE.md).

Versions 0.4.0–0.6.11 were private development builds.

- **Detection and task handling:** Native Apple Vision detection, faster follow-up scans, one-scan task follow-up, retry of unchanged E prompts, walking-task dismissals for print, copy, report, shredding, and server or UPS errands, prompt-facing copy handling, AFK prompt caching, and tighter prompt-label validation.
- **Desktop interface:** Desk Assistant, Autoclicker, and Macro Recorder tabs; responsive controls and repeat-mode options; Developer tools and Activity Logs; native shortcut recording; activation and stop sounds; animated splash, logo, and branding refresh.
- **Windows support:** Windows build and installer packaging, Windows OCR and input updates, Windows launcher, and Windows-focused detection changes.
- **macOS packaging and updates:** Signed app bundle with a persistent signing identity across updates, in-app screen capture, permission and installation guidance, one-click Tesseract setup, App Store–style installer guidance, and GitHub release update checking.
- **Earlier versions (0.1–0.3):** Card-based main window, status badge, Current Activity panel, task guide, timestamped Activity Log, executable Finder launcher, and higher-resolution E icon detection beside recognized action labels. Version 0.3.1 is documented as a bugged UI state rather than an intended layout.
