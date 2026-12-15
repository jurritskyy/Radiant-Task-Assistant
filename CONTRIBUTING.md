# Contributing to Radiant Task Assistant

Thanks for wanting to help. Bug reports and feature ideas are always welcome —
those need no paperwork. Code contributions need one extra step.

## Reporting bugs and asking for features

Open a [GitHub issue](https://github.com/jurritskyy/Radiant-Task-Assistant/issues)
with your platform, macOS/Windows version, RTA version, what you did, what you
expected, what happened, and any relevant Activity Log lines.

Please don't attach screenshots or files that contain private information.

## Contributing code

Code, documentation, and asset pull requests require signing the
[Contributor License Agreement](CLA.md). It takes one comment:

1. Open the pull request.
2. The CLA Assistant bot comments on it.
3. Reply with: `I have read the CLA Document and I hereby sign the CLA`

You only sign once; it covers all your future contributions. The CLA keeps you
as the copyright owner of your work while letting the project stay able to
change its license in the future (for example, shipping a commercial build).

Pull requests that haven't been signed can't be merged.

## Pull request guidelines

- Keep the change focused. One fix or feature per pull request.
- Match the existing code style. The app is plain PySide6, no build step.
- Test on your platform before opening the pull request. For UI changes, run
  from the virtual environment: `.venv/bin/python roblox_task_assistant_qt.py`.
- Update `CHANGELOG.md` if the change is user-visible.
- Don't bump version numbers or edit release workflow files.

## What the project won't accept

- Changes that break the scanner safety rules (it must never click after a
  dialogue disappears).
- Replacing in-window dialogs with native `QMessageBox` popups.
- Changes to the bundle ID `com.robloxtaskassistant.rta` or the QSettings domain
  `RobloxTaskAssistant`. Saved settings and macOS permission grants depend on
  them.

The project is maintained in spare time, so reviews can take a while.
