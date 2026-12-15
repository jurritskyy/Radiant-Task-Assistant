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

## CLA

Code and documentation contributions require signing the
[Contributor License Agreement](../CLA.md). The CLA Assistant bot comments on
this pull request with a signing link — reply with:

`I have read the CLA Document and I hereby sign the CLA`

Pull requests can't be merged until that comment is posted.
