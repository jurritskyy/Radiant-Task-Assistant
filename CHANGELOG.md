# Changelog

## 1.0.11 — One-click setup and a full Activity Log (2026-12-23)

- Make the double-click launcher install what the scanner needs. On macOS it finds Python 3.12 or newer, creates `.venv`, installs `requirements.txt` only when that file changed, installs Tesseract with Homebrew when it is missing, warns when Screen Recording is not granted, and then starts the app. The Windows launcher does the same with `py -3` and `winget`, and both accept `--check` to set up without launching and `--reinstall` to rebuild the environment.
- Keep the whole session's Activity Log. The log still shows the newest entries so it stays fast, but every message is retained in memory and a **Load earlier** button in the log header brings older ones back, so a message that scrolled out is no longer lost.
- Keep your place when loading earlier messages. The view re-anchors on the line you were reading instead of snapping to the bottom, and new messages no longer move the view while you are scrolled up.
- Re-dispatch the release build when GitHub leaves the macOS job queued with no runner and cancels it, so a release publishes without manual retries.

## 1.0.10 — Focus guard, Windows updater and input fixes (2026-12-23)

- Autoclicker and Macro Recorder now act only while RTA is not focused. The autoclicker pauses without advancing its run and resumes when another app is focused; macro recording ignores input aimed at RTA while still recording releases of inputs pressed in the game; macro playback pauses, releases keys and buttons it was holding, excludes paused time from the timeline, and resumes when focus leaves RTA. Status badges and guide text explain the paused states.
- Replace the Windows updater batch script with a hidden PowerShell script. It tolerates RTA having already exited instead of failing `Wait-Process`, runs from a temporary working directory so the install folder is not locked, expands and validates the new build, retries the directory swap with rollback and fallback relaunch, logs to `%TEMP%\rta-update-install.log`, and removes the downloaded archive after a successful install.
- Guard Windows response clicks against UIPI elevation mismatch before moving the pointer, using the same explanation as the E key guard, and offer a one-time in-app prompt to restart RTA as administrator with a UAC prompt when Roblox is elevated and RTA is not.
- Keep the machine awake while scanning (macOS power assertion, Windows `SetThreadExecutionState`) so system sleep cannot freeze the scanner and drop the game connection; release it when scanning stops.
- Keep the full session in the activity log and add a Load earlier button instead of discarding messages beyond the newest 300 entries.
- Treat “Can't do it!” as a walking-task dismissal so shredding errands can be dismissed without sending E, and recognize “Disputes is busy enough.” as a desk dismissal for reply inference.
- Give the first Apple Vision OCR request a longer cold-start timeout so a slow helper launch no longer causes repeated Vision timeouts and Tesseract-only scanning.

## 1.0.9 — Faster scanning and an AFK fix (2026-12-20)

- Skip OCR when the task area has not changed. A coarse pixel sample of the play area costs about 0.04 ms and is compared with the previous frame; an identical frame reuses the last fast-OCR result, and a real read still happens at least every 0.9 seconds so a change smaller than the sampling stride is delayed rather than missed. Over a static second that cut OCR reads from roughly 36 to 2. Nothing about the E hold changes: the game still requires the full three-second press.
- Start that sample below the top HUD strip, matching the OCR crops. A cash counter, payout timer or minimap changes every frame and would otherwise keep the gate from tripping.
- Hand Apple Vision raw 8-bit grayscale instead of a colour JPEG. Preparing the payload for a 2963×1610 crop fell from 16.9 ms to 0.6 ms, and the bundled helper now builds its image directly from those bytes with no image decode. The helper still accepts the older JPEG request format, so a mismatched helper and app cannot silently misread each other.
- Fix AFK mode going blind after a missed scan. When no remembered crop matched and the fallback full scan also found nothing, the scan timer kept that miss looking fresh and later cycles skipped scanning until it expired. The timestamp is now cleared so the next cycle scans again.
- Report a malformed Vision request separately from a recognition failure in the helper's reply.

## 1.0.8 — Windows UIPI diagnostics, capture fallback, and affirmative replies (2026-12-20)

- Detect a Windows UIPI elevation mismatch before sending E. When Roblox runs as administrator while RTA does not, Windows silently drops synthetic input even though `SendInput` reports success; RTA now skips the attempt and tells the player to run both programs at the same privilege level instead of claiming the key event was accepted.
- When Windows reports no foreground window (for example during a background launch), the capture check now uses the primary display instead of exiting with “Screen capture unavailable”. A foreground window whose monitor still cannot be read keeps its diagnostic.
- Treat the affirmative “No problem” as positive wherever it appears in a reply, so labels such as “Sure, no problem” and “Yeah, no problem” are accepted again. Negated labels such as “Absolutely not” and “Of course not” remain rejected.

## 1.0.7 — Safer reply matching and E-hold cancellation (2026-12-20)

- Reject negated reply labels. Buttons such as “Absolutely not” and “Of course not” start with a known positive phrase, so the prefix match used to accept them as task-accepting replies; a desk task could then be accepted with a decline and still send E. The affirmatives “No problem” and “No problem at all” still count as positive.
- Release E as soon as scanning stops or Automatic actions is turned off while E is held, instead of finishing the full three-second hold. The desk follow-up E is skipped when Automatic actions is off, and a cancelled hold no longer counts against the three-attempt limit.
- Show the Macro Recorder activity log when Developer tools is switched on after that tab was opened; the log stayed hidden because it was missing from the Developer tools visibility list.
- Fix macro duration labels: a 59.6-second recording read “1:60” and a 59-minute one read “59:60”, and recordings longer than an hour had no hour field.
- Guard the dialogue-region estimate against a zero-size capture instead of failing with a division by zero.

## 1.0.6 — Windows OCR recovery and diagnostics (2026-12-20)

- Retire the Windows OCR worker after recognition failures, prevent initialization from reinstalling a worker after shutdown, and keep the backend state lock available while recognition waits. Prefer English OCR when installed and report the selected language in the scanner log.
- Skip Windows scanning with a clear diagnostic when the foreground monitor cannot be identified instead of silently capturing the primary display.
- Distinguish Windows accepting an E key event from OCR confirming that the in-game prompt advanced.

## 1.0.5 — Windows native OCR, multi-monitor input, and a modular scanner backend (2026-12-19)

- Add built-in Windows OCR (`Windows.Media.Ocr`) as the fast full-frame scanner backend on Windows, with Tesseract for focused checks and fallback. OCR runs on a dedicated worker thread, reads a game-area crop, upscales small captures within `OcrEngine.max_image_dimension`, maps word rectangles back to screenshot pixels, and retries after transient startup failures or timeouts instead of disabling OCR permanently.
- Capture the monitor containing the Roblox window on Windows, so secondary monitors, negative monitor origins, and mixed display scaling keep OCR coordinates aligned. macOS keeps its in-process Quartz capture.
- Send Windows clicks through `SendInput` in absolute virtual-desktop coordinates: move the pointer, verify it with `GetCursorPos`, hover briefly, confirm the cursor stayed on the reply, then press and release the left button with a short hold. Send E by scan code, check the foreground process, release E if Roblox loses focus, and report explicit input errors (including UIPI/access-denied hints) instead of claiming success.
- Keep Windows anti-idle nudges inside the virtual desktop bounds. When a stale-response recheck sees the active monitor changed between the scan and the click, skip that click and let the next scan remap coordinates.
- Refresh the scanner's cached regions, stable-text state, retry counters, and capture rect when switching tabs, while preserving an E prompt or desk interaction still in flight.
- Split the platform I/O, OCR data model, and OCR engines into `rta_platform.py`, `rta_model.py`, and `rta_ocr.py` behind capture/input/OCR protocols. `TaskAssistant` accepts injected capture, input, and OCR backends, and the scan loop's intermediate state uses a `ScanResult` object.
- Add the Windows PyWinRT OCR packages to `requirements.txt`, bundle them in the Windows PyInstaller build, and run the cross-platform unit tests in the Windows CI smoke check.
- Add tests for negative-origin and scaled coordinate mapping, virtual-desktop normalization, pointer-nudge bounds, Windows OCR scaling and word mapping, backend injection, and tab-switch cache refresh.
- Update the Windows guide for built-in OCR, multi-monitor capture and input, and tab refresh behavior.
- Keep Windows automatic input strict: only the Roblox player executable (`RobloxPlayerBeta.exe` / `RobloxPlayer.exe`) authorizes actions, never a matching window title or substring. Clicks recheck Stop, Automatic actions, and the foreground app after the hover delay; out-of-image, non-finite, or negative image coordinates are rejected before mapping; and `capture_frame()` clears the previous monitor rectangle when a capture reports none.
- Harden stale-response verification: every recheck takes a fresh capture, rejects a changed monitor rectangle, requires both the response and task dialogue text to remain visible, and falls back to the same low-confidence focused Tesseract scans when native OCR is unavailable or fails instead of approving the click. Native OCR failures during prompt, follow-up, and confirmation scans also fall back to Tesseract, while successful native reads that find no text do not trigger extra Tesseract passes.
- Bound the Windows OCR worker lifecycle: timed-out workers are retired and reaped, at most four abandoned workers can accumulate before waiting for one to exit, initialization failures/timeouts report unavailable and recover asynchronously through the existing setup thread, `read()` never starts or waits for a new worker, and late results stay isolated to their own request. The Windows OCR maximum image dimension is now a hard limit (including sub-1% downscales and extreme aspect ratios), and word coordinates map using the actual resized bitmap dimensions.
- Tesseract preprocessing now uses plain grayscale instead of CLAHE/Gaussian blur and upscales focused crops up to 1.5x within the width cap, improving faint italic reply text while preserving the existing crops and timeouts. Tesseract is not required before startup on Windows: built-in OCR handles full-frame scanning, and RTA offers the Windows installer when a focused check first needs Tesseract. After installing it, reopen RTA so the new `tesseract.exe` is picked up.
- Add a private `--rta-frozen-ocr-smoke` startup check that runs the packaged Windows OCR worker on a generated image without opening the UI or emitting input, with distinct exit codes for missing OCR language support, startup/projection imports, and recognition failures. Windows CI now runs source checks as separate failure-propagating steps, runs the frozen OCR smoke check after PyInstaller and before the installer, and the local `build_windows.bat` matches CI by collecting `certifi` data.
- Bound Apple Vision helper request writes and newline-delimited response reads with non-blocking pipes and the existing 1.5-second timeout, so a stalled helper cannot block scanning on a full stdin pipe or a partial stdout line; timed-out helpers are still killed and restarted automatically.

## 1.0.4 — Anti-idle nudge and a scanner stall fail-safe (2026-12-17)

- Infer an unreadable positive reply from the task card's button layout: when a desk task's other buttons clearly read as dismissals (for example “That sounds pretty complicated.” and “Are you sure that is necessary?”) and exactly one button in the stacked layout has no readable label, RTA now picks that remaining button instead of leaving the task untouched. This only runs after normal reply matching fails, so ordinary scans stay fast, and it never runs for walking tasks.
- Recognize small task and reply text: lower Apple Vision's minimum text height so short task lines and faint replies such as **Will do** are read instead of silently dropped before matching.
- Search for reply buttons below the detected task body instead of a fixed screen fraction, so short cards whose buttons sit higher still have their replies found.
- Keep faint italic positive replies in the stale-click recheck: re-read the response band with the same low confidence floor as the original focused scan, so a visible reply is no longer skipped as if it had disappeared.
- Keep Roblox's 20-minute idle check from kicking an unattended session: while scanning in automatic mode, nudge the pointer by one pixel and back every 4 minutes so the game keeps seeing mouse activity.
- Add a scanner stall fail-safe: if what's on screen hasn't meaningfully changed for 1 minute (no task or E prompt, a bad cached crop, or a stuck dialogue/prompt), clear the cached scan regions and retry counters and retry with a fresh full scan. Small OCR differences on the same screen do not count as progress.
- Ignore disconnect dialogs: reconnecting only drops the character at spawn away from the office, so RTA leaves those alone.

## 1.0.3 — Uptime indicators, Fintech tips, and steadier E presses (2026-12-15)

- Add a header uptime indicator that switches with the selected tab: Desk Assistant shows total scanning time, Autoclicker shows total clicking time, and Macro Recorder shows total recording/playback time. A smaller session timer shows how long RTA has been open.
- Add Fintech task-loop tips to the in-app guide and READMEs: prefer desk tasks, and move to a different second-floor desk after a task completes instead of waiting at the same one.
- Make E presses land more reliably: send them from a HID-state event source, detect when macOS Secure Input is swallowing synthetic keystrokes (and report that instead of claiming E was sent), and retry once when the prompt recheck fails instead of treating a failed OCR read as a cleared prompt.
- Click short positive replies such as **Will do** again: read the response buttons from a focused Vision crop and keep faint italic text that the old confidence floor discarded before the positive-reply check.
- Detect the small E badge more reliably: accept low-confidence Vision sightings beside a valid action label, scan the badge crop directly when the full frame misses it, and allow prompt OCR up to 1.8 seconds on slower frames.
- Stop reporting clicks macOS never delivered: check Accessibility before clicking and confirm the pointer actually moved, so a dropped event now logs the real cause (missing permission, or a click the system rejected) instead of claiming the response was selected.

## 1.0.2 — Keep the app open when closing the Screen Recording prompt (2026-12-13)

- Fix the startup Screen Recording prompt so closing it (Close button, Escape, or clicking the backdrop) only dismisses the popup and keeps the app running, instead of quitting the app. Restart RTA and Repair still relaunch as before, and scanning simply waits until Screen Recording is granted.

## 1.0.1 — Fix walking-task dismissals and foreground log spam (2026-12-13)

- Fix walking tasks being left untouched after the focused scan found a clear dismissal: the stale-click recheck only asked Vision to confirm the button, but Vision is often what missed it in the first place. The recheck now verifies with the same focused Tesseract scans on the fresh frame before skipping, so valid dismissals are clicked while responses that really disappeared are still skipped.
- Log “bring Roblox to the foreground” once per episode instead of repeating it every few seconds while RTA is in front; it warns again next time Roblox actually loses focus.

## 1.0.0 — First public release (2026-12-13)

- Rename the **Key Recorder** tab and feature to **Macro Recorder** because it records and replays both keyboard and mouse input.
- Add a Macro Recorder tab with record, stop, play, save, and load controls. Recording captures keyboard presses and releases (and mouse movement, clicks, drags, and scrolling when the mouse option is on) with native macOS event monitors or pynput on Windows.
- Add Macro Recorder playback that sends real key presses and mouse input from the recording, with a countdown, playback speed, optional looping, and release of held keys and buttons on stop.
- Add Macro Recorder save/load as JSON files (`*.rta-rec.json`) with validation of event kinds and limits.
- Stop task scanning and the autoclicker while a macro records or plays, so their synthetic input cannot leak into the recording or playback.
- Keep the activation shortcut working as the global record/stop control for the Macro Recorder tab, and make the shortcut itself part of the recording when it stops it.
- Update the updater to check public GitHub releases anonymously first, using saved GitHub sign-in only if the anonymous check fails.
- Add the MIT license for the public repository and update the READMEs for the public repo name and public release wording.
- Fix a macOS memory leak where WindowServer memory grew unbounded (tens of GB, eventually crashing the system) while scanning. Each screen capture now drains its own autorelease pool and releases its CGImage, so full-frame capture surfaces no longer accumulate on the scanner thread until RTA quits.
- Fix a second macOS memory leak in the Apple Vision OCR helper, which could grow to 18 GB of compressed memory during a long scan and stayed alive after scanning stopped. The helper now drains an autorelease pool for every OCR request instead of retaining each CGImage and Vision result, and exits for a clean restart if it ever exceeds 512 MB. RTA also restarts the helper automatically if it stops.
- Cap the Activity Log at 300 entries, matching the Autoclicker and Macro Recorder logs, so long scanning sessions cannot grow it without bound.
- Fix Macro Recorder edge cases found in review: stopping an empty recording no longer crashes, playback releases physically held keys and mouse buttons even if Automatic actions is toggled off mid-playback, fractional trackpad scrolling is accumulated instead of being rounded away, the Macro play shortcut now works without an activation shortcut saved, duplicate shortcut assignments are rejected, task scanning is joined before recording or playback starts so a finishing scan cannot leak synthetic input into it, and macro files with non-finite values are rejected instead of crashing or stalling playback.
- Add “You do it, lazy bones.” as a recognized dismissal reply for walking print tasks, such as Connor's monthly merchant payout report email.
- Retry a response click when the same dialogue is still visible after 1.4 seconds (up to three attempts), so a dropped click on a walking dismissal such as “Maybe later.” cannot leave that task untouched for the rest of the session.
- Keep matching “You do it, lazy bones.” when Vision OCR drops the small italic glyphs in “lazy” and reads the button as “You do it, i y bones”, which happens on Nathan's Q3 print email.
- Recheck a response found in an older frame before clicking it, so a slow fallback scan cannot click the game after the player already dismissed the dialogue.
- Keep the main tabs perfectly still when switching pages: every tab now has the same width, so the labels no longer shift sideways as the active tab changes.
- Roll the old tab up and bring the new tab down with a smooth collapse-and-expand transition, while keeping cards, text, and scrollbars at a fixed size so nothing squashes or reflows.
- Open and close the Activation SFX card as one piece, keeping its rows at natural height while the card grows or shrinks, so the controls never compress and the bottom padding no longer snaps at the end.
- Save and load macro recordings in **Documents/Radiant Task Assistant/Macros** by default, creating that folder on the first save so recordings have a predictable home.
- Show update prompts, permission checks (including the startup Screen Recording prompt), macro confirmations, and error notices as in-window app dialogs over a blurred, dimmed backdrop instead of separate system-style windows. Clicking outside, Escape, and Enter work as expected, and the rest of the window cannot be used until the dialog closes.
- Add a separate **Macro play shortcut** in Developer tools that toggles macro playback start and stop from anywhere, and use the app's styled confirmation window when clearing a recording or replacing it with a loaded one.
- Move the **SFX volume** slider into its own inset strip inside the activation-sound card, so it reads as a separate playback control instead of a third sound file.
- Bundle the Apple Vision OCR helper inside the packaged macOS app, so first runs no longer need the Swift command line tools installed. Source runs still compile the helper when `swiftc` is available, and Tesseract remains the fallback.
- Require macOS 15 or later on Apple silicon for the Mac release, and pin the Python dependencies to the exact tested versions so release builds are reproducible.
- Rename the app bundle and executable from “Roblox Task Assistant” to “Radiant Task Assistant” so the installed app matches the public name. The bundle identifier is unchanged, so signed release builds keep the same permission identity and your settings carry over; installs from 0.6.x need one manual update to 1.0.0 because older updater scripts look for the previous bundle name.
- Wait for task scanning to finish stopping before Macro Recorder recording or playback starts; if it has not stopped within a few seconds, RTA now asks you to try again instead of starting anyway.

## 0.6.11 — Fix AFK desk replies and a Tesseract false positive

- Stop treating a partial AFK crop as a complete desk dialogue. If the remembered crop catches the sender or task text but not the reply buttons, RTA now falls back to a full-frame scan instead of retrying the crop indefinitely.
- Reserve space below the task text when caching a dialogue, so the response options stay inside the crop even when they render a moment after the sender.
- Reject detached leading icons that Tesseract reads as “I’ll…” so task prose cannot be mistaken for a reply.
- Fixes desk tasks, including “On it.”, getting stuck on “no clear positive response” while AFK mode is enabled.

## 0.6.10 — Restart or repair macOS permissions from RTA

- Add **Restart RTA** to the macOS permissions and Screen Recording dialogs. It stops background work and reopens the app, so a new Screen Recording grant takes effect without quitting by hand.
- Require a confirmation before **Repair** clears RTA's permission records, since those grants must be enabled again afterwards. The prompt points to **Restart RTA** when a permission was just enabled.
- Keep the packaged-only Restart and Repair actions out of source runs, where the permission belongs to your terminal app.

## 0.6.9 — Fix macOS Accessibility detection and the global shortcut

- Bundle the macOS Accessibility permission check in release builds again. The packaged app could report that it sent E while macOS silently dropped the key.
- Detect Accessibility directly from the system framework even if the binding is missing, and fail the macOS build if it would ship without the check.
- Ask for Input Monitoring when a shortcut is saved, so the activation shortcut and its sound keep working while RTA is in the background.

## 0.6.8 — Keep macOS permissions across updates

- Check the downloaded app's macOS signing identity before an automatic update. If it changed, RTA asks you to install the release manually instead of silently losing Screen Recording, Accessibility, or Input Monitoring access.
- Add **Updates > Permissions** on macOS with a one-click repair for stale permission records from older builds. Future updates keep the grants.
- Show the same permissions entry in source runs with terminal-specific guidance, and remove the duplicate header from the Changelog view.
- Send the macOS **E** key through the system HID event tap so Roblox reacts to it again, and report missing Accessibility permission instead of claiming the key was sent.
- Fix status badges, Changelog navigation, activity-log text handling, and the Windows shortcut-sound volume slider.

## 0.6.7 — Fix dialogue detection and settings stability

- Recognize call dialogues when scanning desk tasks.
- Keep Developer tools controls visible when re-enabled and stabilize expanding settings.


## 0.6.6 — Refine footer and tab spacing

- Leave a visible gap between the tab buttons and the page content.
- Keep the footer focused on the copyright notice.

## 0.6.5 — Add consistent window spacing

- Inset the shared header and tab navigation from the window edges, and align them with the page content.

## 0.6.4 — Add the full copyright notice

- Show “© 2026 Radiant Task Assistant” in the app footer.

## 0.6.3 — Improve tab spacing

- Add breathing room around the tab row so it no longer touches the header or window edges.

## 0.6.2 — Make shortcut feedback visible in the Dock

- Use macOS's native Dock attention request when the activation shortcut toggles scanning or autoclicking, while keeping the app window in the background.

## 0.6.1 — Add default activation and stop sounds

- Bundle the selected confirmation MP3 as the default for activation and stop feedback; allow either sound to be customized and reset independently.
- Fall back to the bundled sound when a saved custom file was deleted, and keep activation sound disabled by default.
- Keep the app header fixed while tab content collapses upward and expands into the next page; fade the header subtitle between tabs.
- Include the bundled sound in macOS and Windows builds.

## 0.6.0 — Rebrand and improve shortcut feedback

- Rename the product to **Radiant Task Assistant (RTA)** while keeping the legacy app bundle and settings identifiers so existing permission and update behavior carry forward.
- Add a styled macOS disk image window with a large drag arrow and an Applications shortcut.
- Rename the Windows installer and Start Menu entry to Radiant Task Assistant.
- Route macOS E key events to the foreground Roblox process and release the key immediately if focus changes; report key dispatch status clearly.
- Give activation-shortcut toggles explicit log feedback and a brief Dock/taskbar attention flash.
- Add optional, saved MP3 shortcut feedback with file selection and preview.

## 0.5.15 — Fix signed macOS app startup

- Remove hardened-runtime library validation that rejected the embedded Python framework in self-signed builds.

## 0.5.14 — Keep macOS identity stable across updates

- Sign macOS releases with a persistent self-signed identity to help preserve Screen Recording permission across updates.
- Restyle the restart-to-install update prompt to match RTA.

## 0.5.13 — Retry E prompts in place

- Hold E for the full minimum interaction interval, then recheck the original prompt crop and retry if it remains.

## 0.5.12 — Restyle update settings

- Match the Updates settings dialog to RTA's purple theme and compact controls.

## 0.5.11 — Fix update-check certificates

- Bundle Certifi's trusted certificate authorities so update checks work in packaged apps.

## 0.5.10 — Style the automatic update prompt

- Replace the generic startup question with a compact RTA-styled dialog.

## 0.5.9 — Make update-check failures visible

- Search common Homebrew paths for Git and GitHub CLI credentials when RTA is launched from Finder.
- Fall back to an authenticated GitHub CLI session and show a useful status when a private release check fails.

## 0.5.8 — Refresh RTA branding

- Apply the updated RTA logo to the app window, macOS app icon, and Windows icon.
- Display the logo at the top of the GitHub repository README.

## 0.5.7 — Offer one-click Tesseract setup

- When Tesseract is missing, RTA offers to open a visible installer flow: Homebrew in Terminal on macOS, or winget in a command window on Windows.
- If a package manager is unavailable, RTA opens the corresponding install instructions. The user confirms before any installation starts.

## 0.5.6 — Find Homebrew Tesseract from Finder

- Automatically locate Tesseract in common Apple Silicon, Intel Homebrew, MacPorts, and PATH locations, including when RTA is launched from Finder.
- Document OCR setup in the Desk Assistant’s “How it handles tasks” guide and throttle missing-Tesseract log messages.

## 0.5.5 — Clarify macOS screen permission recovery

- Explain that Finder's Open approval is separate from Screen Recording permission.
- Give packaged-app and source-run permission steps, plus a targeted TCC reset command for a stale RTA permission entry.

## 0.5.4 — Apply the RTA logo

- Use the supplied RTA artwork for the macOS and Windows app icons and the startup screen.

## 0.5.3 — Capture the screen inside the app

- Replace the macOS `screencapture` subprocess with in-process CoreGraphics capture so macOS checks Screen Recording access for RTA itself.
- Check and request macOS Screen Recording access at startup, and describe the screen-reading purpose in the app bundle.

## 0.5.2 — Fix macOS installation and permission guidance

- Add an Applications shortcut to the macOS disk image so users can drag the app into Applications.
- Explain that Screen Recording permission applies to the packaged app, while source runs use the terminal app; include steps for refreshing permission after moving the app.

## 0.5.1 — First GitHub release

- First published RTA release on GitHub, with automatic update checks and simpler installation for macOS and Windows.
- Download newer private GitHub Releases in the background and install the matching Mac or Windows build when the app restarts.
- Publish macOS disk images and Windows installers, along with update archives, from tagged releases.

## 0.5.0 — Windows support and detection improvements

- Port the desktop app to Windows with Tesseract OCR, Roblox foreground detection, global shortcuts, setup instructions, and a Windows build script.
- Improve Answer Call recognition for common OCR errors and allow the clear prompt label to trigger E when OCR misses its badge, on both platforms.
- Hold E for three seconds after accepting a desk task and retry when the same prompt remains visible.

## 0.4.61 — Improve Answer Call prompt detection

- Recognize common OCR misspellings of “Answer Call”; if the E badge is missed, a clear label in the central prompt area is enough to activate it.
- Apply the shared detection improvement to macOS and Windows.

## 0.4.60 — Add Windows support and improve task E actions

- Make the Qt app and screen scanner platform-aware so Windows can use Tesseract OCR without Apple Vision or macOS frameworks.
- Add Windows foreground Roblox detection, global shortcut recording, and a one-folder PyInstaller build.
- Hold E for three seconds after an accepted desk task and retry only if the prompt remains unchanged in its original crop.
- Add Windows setup and launch instructions; keep the existing macOS app workflow.

## 0.4.59 — Check private GitHub updates and package macOS app

- Check the private repository version during startup through the macOS Git Keychain credential helper and show a link when a newer version is available.
- Add a PyInstaller build script for a Finder-launchable macOS app bundle.

## 0.4.58 — Use the RTA splash logo

- Replace the single-letter launch mark with an RTA badge.

## 0.4.57 — Add an animated launch screen

- Show a short purple startup splash with an animated progress bar while screen capture is checked and the main window initializes.

## 0.4.56 — Match the random interval selection style

- Style the random interval option as a rounded selectable row with the same indicator and selected state used by the repeat choices.

## 0.4.55 — Retry unchanged desk E prompts

- After accepting a desk task, send a quick E press, recheck the same prompt crop, and retry up to three times only when its label or text remains unchanged.

## 0.4.54 — Paint spinbox fields without native background

- Draw the number field and rounded arrow segment directly so platform backgrounds cannot show through as black blocks.

## 0.4.53 — Remove native spinbox button blocks

- Disable native spin buttons and draw one custom rounded arrow segment to eliminate the dark rectangles around the arrows.

## 0.4.52 — Clean repeat option background

- Remove the extra frame around both repeat choices and let the count arrows blend into their row while keeping the input outline and divider.

## 0.4.51 — Match repeat count reference sizing

- Keep the repeat label visible beside a compact count field, retain its divider, and leave the arrow segment without an outer border.

## 0.4.50 — Keep divider, remove arrow perimeter

- Draw the number field border only up to the arrow divider, removing the extra outer stroke around each arrow segment.

## 0.4.49 — Remove inner repeat count outline

- Keep the repeat option card as the only outline around its row; show the count, arrows, and clicks label integrated without a nested border.

## 0.4.48 — Remove arrow segment outlines

- Remove the divider stroke from spinbox arrow segments while keeping their rounded background.

## 0.4.47 — Join repeat count and unit

- Place the “clicks” suffix inside a single rounded count control, with no redundant inner outline.

## 0.4.46 — Match spinbox divider to dropdowns

- End the editable number field outline at a light divider before the arrow segment.

## 0.4.45 — Align Developer tools settings

- Align the shortcut description and AFK controls with the Developer tools switch and label.

## 0.4.44 — Reliable Developer tools resizing across tabs

- Keep Developer tools cards collapsing and expanding correctly on Desk Assistant, Autoclicker, and Key Recorder.

## 0.4.43 — Consistent repeat option rows

- Make both rounded repeat choices the same full width and place the click count field inside its repeat option.

## 0.4.42 — Smooth Developer tools resizing

- Animate the Developer tools cards’ height over 480 ms when developer-only sections collapse or return.

## 0.4.41 — Slower developer tools fade

- Restore a slower 420 ms developer controls fade without resizing their layout during the transition.

## 0.4.40 — Keep shortcut and AFK controls available

- Keep activation shortcut and AFK settings visible when Developer tools are off; only developer-only actions, logs, and restart controls collapse.

## 0.4.39 — Fixed header height

- Fix the header height so the title, subtitle, and status badge stay grouped instead of spreading vertically in a tall window.

## 0.4.38 — Reliable Developer tools visibility

- Replace interrupted size/fade transitions with direct visibility updates so developer sections collapse and return reliably across tabs.

## 0.4.37 — Developer controls collapse fix

- Prevent synced Developer tools toggles from recursively restarting their visibility animations, so hidden sections collapse and reappear reliably.

## 0.4.36 — Repeat switch outline

- Remove the dark outline from the vertical repeat switch track and thumb.

## 0.4.35 — Hide developer settings when disabled

- Hide activation shortcut and AFK settings when Developer tools are off, including on secondary tabs.
- Collapse those settings with the existing developer tools animation.

## 0.4.34 — Autoclicker control polish

- Draw each numeric field as one outlined box with a connected dark arrow segment and working up/down click zones, without a divider between the arrows.
- Replace the repeat mode row highlight with a vertical animated pill switch that selects either repeat mode.

## 0.4.33 — Compact header alignment

- Keep the Stopped/Running badge beside the title on narrow windows and reduce its width to prevent it dropping below the title.

## 0.4.32 — Autoclicker developer controls

- Hide the Autoclicker action log while Developer tools are off, and animate it with the other developer-only controls.

## 0.4.31 — Focused AFK scanning

- Scan cached AFK prompt locations directly with Apple Vision instead of running Tesseract on both crops before the full Vision scan.
- Preserve full-area fallback when neither cached location contains a prompt.

## 0.4.30 — Resize and action feedback

- Let scroll content shrink to the window and reflow headers and footers on narrow layouts to prevent right-edge clipping.
- Log when detected actions are held by monitor-only mode, cooldown, foreground focus, or out-of-range click coordinates.
- Send click and E-key events without PyAutoGUI's extra post-event pause.

## 0.4.29 — Faster scan cadence

- Scan on a 250 ms target cadence and avoid adding a full interval after OCR has already taken time.
- Shorten the post-reply pause before the quick task E-prompt check.
- Keep the two-frame task confirmation and required E hold duration for reliability.

## 0.4.28 — Copy prompt and responsive layout

- Improve Ctrl+C choice recognition with higher-resolution focused scans, alternate OCR layouts, and tolerant reading of faint shortcut text.
- Let the app content reflow when the window narrows instead of imposing a wide minimum layout; keep the autoclicker settings vertically scrollable at compact widths.
- Dim and disable Desk Assistant’s Start button while scanning is active or stopping.

## 0.4.27 — Autoclicker input styling

- Match numeric fields to the mouse-button dropdown with an outlined box and contrasting arrow segment.
- Remove the divider between the up/down arrow buttons so the arrow segment is continuous.

## 0.4.26 — Consistent footer label

- Add “RTA: Roblox Task Assistant” to the Desk Assistant footer to match the other tabs.

## 0.4.25 — Footer label

- Label the non-Desk tabs with “RTA: Roblox Task Assistant.”

## 0.4.24 — Feature scope label

- Keep the Southwest Florida label specific to Desk Assistant; use a general app label on other tabs.

## 0.4.23 — Autoclicker layout and repeat selector

- Replace the repeat selector’s static highlight with a vertical sliding pill.
- Place Developer tools directly below the Autoclicker start and stop controls, and keep the Action Log at the bottom of the tab.
- Put a Changelog link at the bottom of each tab and reset a tab’s scroll position to the top when opening it.
- Disable Desk Assistant’s Stop button while scanning is stopped or stopping.

## 0.4.22 — Spin arrow divider

- Add a dark separator between the spin box arrows while keeping their outside edge within the number field’s existing outline.

## 0.4.21 — Autoclicker guide

- Add an expandable Autoclicker guide covering interval settings, random ranges, mouse buttons, repeat modes, monitor-only behavior, and the action log.

## 0.4.20 — AFK mode guide

- Explain when AFK mode is appropriate, how it checks cached monitor and phone crops, and when it falls back to a full task-area scan.

## 0.4.19 — Autoclicker control fixes

- Make the repeat mode selector read as one vertical pill, with a clear selected state.
- Make numeric arrow clicks step reliably, including the repeat count field; changing its count selects finite repeat mode.
- Join the up/down arrow buttons into one outlined vertical control.

## 0.4.18 — AFK prompt caching and action retry

- Add Desk Assistant AFK mode in the Developer tools card. It learns monitor/task and phone prompt crops, checks both first, then scans the full task area if neither finds a prompt.
- Recognize OCR's “anwser call” and “anwser email” spellings as valid E actions in normal and AFK scanning.
- Retry an unchanged E prompt after a short delay, up to three attempts.
- Place Automatic actions at the bottom of the Developer tools card on every tab; it remains hidden when Developer tools is off.

## 0.4.17 — Polished controls and smoother tabs

- Restyle every numeric field with a larger vertical arrow pill; clicking a step arrow changes and selects the number.
- Refresh the mouse-button dropdown and repeat-mode selector to match the app’s purple theme.
- Use a single incoming-page fade to reduce jitter while switching tabs.
- Add an Autoclicker action log for starts, stops, errors, and periodic progress.

## 0.4.16 — Autoclicker layout fix

- Add vertical scrolling to the secondary tabs so controls remain accessible in shorter windows instead of being clipped.
- Give the random interval and mouse selection controls consistent input heights.

## 0.4.15 — Faster Desk Assistant scans

- Reduce the scan interval from 450 ms to 350 ms so Desk Assistant checks for tasks and follow-up prompts sooner.

## 0.4.14 — Autoclicker tab

- Add a configurable autoclicker in the same card-and-button style as Desk Assistant, with fixed or randomized intervals, left/right/middle mouse buttons, finite repeats, and repeat-until-stopped mode.
- Route the shared activation shortcut to the selected tab; the Autoclicker shortcut toggles clicking, and monitor-only mode suppresses mouse input.
- Add monitor-only / Automatic actions settings to the secondary tabs, shown only while Developer tools is enabled.

## 0.4.13 — Shared tab controls and scoped shortcuts

- Show Developer tools and activation shortcut settings on Desk Assistant, Autoclicker, and Key Recorder tabs.
- Keep one saved shortcut synchronized across tabs and dispatch it only to the currently selected feature; the placeholder tabs do not start Desk Assistant scanning.

## 0.4.12 — Developer tools visibility and repeat prompts

- Move the Developer tools pill into its own setting card so it stays available while off; hide the Automatic actions card, Restart controls, and Activity Log until enabled.
- Keep the Developer tools card at its content height so its label, switch, and description stay together.
- Move activation shortcut recording into the Developer tools card and tighten the page layout so controls stay grouped when the window is tall.
- Clear the E-prompt latch when a new dialogue appears, so repeated Answer Call or Answer Email prompts can trigger E even if OCR misses the blank transition frame.

## 0.4.11 — Walking-task dismissal

- Dismiss recognized walking errands by selecting only screenshot-confirmed refusal or non-walking alternatives such as **Maybe later**, **I'll just email the PDF**, and **I'll keep the copy**. If no clear option is visible, leave the prompt untouched and do not send E.
- Keep task-accepting replies such as **On it** classified as positive desk responses.

## 0.4.10 — Desk Assistant tab and smoother switching

- Rename the game-specific Task Assistant tab to **Desk Assistant** while keeping the product name Roblox Task Assistant.
- Slow the eased page crossfade so tab controls remain visible longer during transitions.

## 0.4.9 — Tab transition fix

- Fix tab switching by setting the stacking mode on the QStackedWidget's QStackedLayout, enabling the outgoing/incoming page crossfade without breaking navigation.

## 0.4.8 — Native shortcut capture and responsive controls

- Replace the crashing third-party keyboard listener with native macOS event monitors for shortcut recording and activation.
- Animate the Developer tools reveal of Restart and Activity Log; hide both when the pill is off.
- Use a consistent app-title and version header across Task Assistant, Autoclicker, Key Recorder, and Changelog, with a subtitle for each view and a Developer-gated Restart button on every view.
- Put the main page in a vertical scroll area so short window heights do not squeeze the settings and activity cards.
- Crossfade outgoing and incoming tab pages with eased timing; animate the Activity Log height and opacity together when Developer tools is toggled.
- Keep version and stopped status visible on each tool page, and label task scanning separately from future-tool controls.
- Improve window resizing by keeping collapsed cards and headers compact; slightly increase task scan button height.
- Keep the full app name in the subtitle; RTA remains a short form in documentation only.

## 0.4.7 — Developer visibility and recorder stability

- Make Developer tools a saved pill setting; show Restart and Activity Log only while it is on.
- Show the version on the Changelog page as well as the feature tabs.
- Give each tab its own status display and distinguish task scanning controls from the disabled future-tool controls.
- Handle keyboard-listener errors without letting cleanup exceptions close the app.
- Tighten collapsed-card and header sizing to remove excess spacing.
- Clarify that E-prompt reading and desk-task handling are specific to Roblox Southwest Florida.

## 0.4.6 — Shortcut settings and tool tabs

- Add a recordable global shortcut to start or stop scanning, with the saved combination visible in Automatic actions.
- Add blank Autoclicker and Key Recorder tabs for future tools.
- Add a Developer button in Automatic actions that opens a blank placeholder for future controls and diagnostics.
- Use RTA as the short name for Roblox Task Assistant.

## 0.4.5 — One-scan task follow-up

- Run one fast scan for the task-specific E prompt after a supported reply.
- If the prompt label is missing or unreadable, send E anyway because this follow-up is guaranteed.
- Keep the scan focused on the play area and retain label checks for new email/call prompts.

## 0.4.4 — Immediate task follow-up

- Send the expected E action directly after a supported desk reply, after a brief UI transition pause.
- Skip the extra OCR scan, task-specific E-label detection, and action cooldown for this guaranteed follow-up.
- Keep label and E-badge verification for opening new emails and calls.

## 0.4.3 — Task follow-up actions

- After a supported task reply closes, send the expected E hold without depending on the task-specific label text.
- Keep label-based E detection for answering the next email or call; recognize restart PC prompts as well.
- Limit primary Vision OCR to the play area below the top HUD strip.

## 0.4.2 — Native Vision detection

- Switched primary screen reading to on-device Apple Vision fast OCR with text boxes for full-frame task, response, and prompt detection.
- Kept focused Tesseract checks for the E key and as an automatic fallback if Vision is unavailable.
- Improved OCR tolerance for duplicate-payment wording and the short “On it” reply.

## 0.4.1 — Faster follow-up scans

- Increased the recurring task scan cadence and immediately re-check for the next task after a response or E interaction.
- Cleaned noisy E prompt OCR labels such as “Answer Call ny” and “Open Email f” to their supported action labels.
- Changed Changelog navigation to show release notes in the main window, with a Back button and a brief fade.

## 0.4.0 — Detection update

- Added wider OCR fallback for task dialogue cards and tighter scans for response buttons.
- Improved E prompt reading with higher-resolution prompt crops and a compact, high-contrast key-badge scan.
- Tightened prompt-label validation so words in ordinary message text are less likely to be mistaken for an E action.
- Added OCR-tolerant matching for chargeback and highlighted error-code tasks, plus customer receipt resend prompts.
- Kept printing, shredding, server/UPS, and other walking requests ignored. Unclear tasks and replies remain untouched.
- Added a Changelog button at the bottom of the main window.

## Earlier versions ( Mostly lost )

### 0.3.1 — Bugged UI state documented

- The supplied screenshot shows the v0.3.1 interface in a bugged state and does not establish that layout as an intended feature.

### 0.2.0 — Major UI overhaul

- Introduced the purple card-based main window with a shared version and running-status header, Current Activity panel, and Start/Stop scanning controls.
- Added the Automatic actions switch, expandable “How it handles tasks” guide, and Activity Log panel.

### 0.1.x — UI and reliability improvements

- Refresh the interface with a larger window, clearer status badge, separate Current Activity and task-guidance cards, and a timestamped Activity Log.
- Fix task-guide accordion sizing so expanding and collapsing preserves the chosen window width and adjusts the height to fit the guide.
- Add an executable Finder launcher that starts the assistant with the project virtual environment.
- Improve E-prompt detection by checking the E icon at higher resolution beside recognized action labels such as “Open Email.”
- These changes are grouped under v0.1.x because the older chat identifies the version family but not exact patch numbers.
