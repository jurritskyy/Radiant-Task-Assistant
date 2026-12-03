# Roblox Task Assistant — TODO

## Current priority: reliable task handling

- [ ] Improve recognition of Roblox task messages and dynamic action prompts.
- [ ] Select only the intended positive response; never choose destructive or refusal options.
- [ ] Reduce OCR timeouts and scan delays without making detection less reliable.
- [ ] Recheck supported desk tasks, ignored printing/shredding/server/walking tasks, and the Ctrl+C-only shortcut task in live use.
- [ ] Keep unknown or unclear tasks untouched and make the Activity Log useful for diagnosing misses.

## Optional input tools

- [ ] Add a separate, opt-in autoclicker mode with configurable button, interval, and start/stop controls.
- [ ] Add keyboard and mouse recording, with a way to review or clear a recording.
- [ ] Add playback controls, including repeating a recording in a loop and an immediate stop/pause hotkey.
- [ ] Keep task handling, autoclicking, and recording/playback as separate modes so one cannot trigger another accidentally.

## Easier Mac and Windows downloads

- [ ] Package a Mac build as a downloadable `.app` or DMG so setup does not require creating a venv.
- [ ] Include or clearly guide installation of Tesseract, and explain the required macOS Screen Recording and Accessibility permissions.
- [ ] Port platform-specific foreground-app and permission checks to Windows.
- [ ] Package a Windows build as a downloadable app or installer with no manual Python setup.

## Easy updates

- [ ] Add a **Check for updates** control that checks the latest published version and guides the user through installing it.
- [ ] Show the app version clearly and publish concise release notes for Mac and Windows builds.
- [ ] Consider automatic updates after the manual update flow is dependable on both platforms.

## Maintenance

- [ ] Keep this list and the README current as behavior, setup, and supported tasks change.
