## What changed

<!-- One or two sentences. -->

## Testing

<!-- Platform and version you tested on, plus anything the reviewer should try. -->

## Checklist

- [ ] Focused change, no unrelated edits
- [ ] User-visible change noted in `CHANGELOG.md`
- [ ] Tested locally (`\.venv/bin/python roblox_task_assistant_qt.py` for UI changes)
- [ ] Scanner safety kept: never clicks after a dialogue disappears
- [ ] No `QMessageBox`; confirmations stay as in-window dialogs
- [ ] Bundle ID `com.robloxtaskassistant.rta` and QSettings domain `RobloxTaskAssistant` untouched
