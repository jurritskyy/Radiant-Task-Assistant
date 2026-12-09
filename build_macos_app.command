#!/bin/zsh
set -e
cd "${0:A:h}"

if [[ ! -x ".venv/bin/python" ]]; then
  print "The project virtual environment is missing. Create it and install requirements first."
  if [[ -t 0 ]]; then read "?Press Return to close..."; fi
  exit 1
fi

if ! .venv/bin/python -c 'import PyInstaller' >/dev/null 2>&1; then
  .venv/bin/python -m pip install -r requirements.txt
fi

.venv/bin/python assets/make_app_icon.py
.venv/bin/python -m PyInstaller \
  --clean \
  --noconfirm \
  --windowed \
  --name "Roblox Task Assistant" \
  --osx-bundle-identifier "com.robloxtaskassistant.rta" \
  --icon "assets/RobloxTaskAssistant.icns" \
  --add-data "vision_ocr.swift:." \
  --add-data "CHANGELOG.md:." \
  --add-data "assets/RTA-transparent.png:assets" \
  --add-data "assets/activation-default.mp3:assets" \
  --hidden-import AppKit \
  --hidden-import Quartz \
  --hidden-import HIServices \
  --collect-data certifi \
  --collect-submodules playsound3 \
  roblox_task_assistant_qt.py
if [[ ! -d "dist/Roblox Task Assistant.app/Contents/Frameworks/HIServices" && ! -d "dist/Roblox Task Assistant.app/Contents/Resources/HIServices" ]]; then
  print "ERROR: HIServices was not bundled, so macOS Accessibility checks would silently fail."
  print "Install pyobjc-framework-ApplicationServices and rebuild."
  exit 1
fi
.venv/bin/python assets/finalize_macos_app.py

print "Built: Radiant Task Assistant (legacy-compatible app bundle path)"
if [[ -t 0 ]]; then read "?Press Return to close..."; fi
