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
  --name "Radiant Task Assistant" \
  --osx-bundle-identifier "com.robloxtaskassistant.rta" \
  --icon "assets/RadiantTaskAssistant.icns" \
  --add-data "vision_ocr.swift:." \
  --add-data "CHANGELOG.md:." \
  --add-data "CHANGELOG-PRE-RELEASE.md:." \
  --add-data "assets/RTA-transparent.png:assets" \
  --add-data "assets/RTA-active.png:assets" \
  --add-data "assets/activation-default.mp3:assets" \
  --hidden-import AppKit \
  --hidden-import Quartz \
  --hidden-import HIServices \
  --collect-data certifi \
  --collect-submodules playsound3 \
  roblox_task_assistant_qt.py
if [[ ! -d "dist/Radiant Task Assistant.app/Contents/Frameworks/HIServices" && ! -d "dist/Radiant Task Assistant.app/Contents/Resources/HIServices" ]]; then
  print "ERROR: HIServices was not bundled, so macOS Accessibility checks would silently fail."
  print "Install pyobjc-framework-ApplicationServices and rebuild."
  exit 1
fi
if command -v swiftc >/dev/null 2>&1; then
  swiftc -O -target arm64-apple-macosx15.0 -framework AppKit -framework Vision vision_ocr.swift -o "dist/Radiant Task Assistant.app/Contents/Resources/vision-helper"
else
  print "WARNING: swiftc was not found, so the prebuilt Vision helper was not bundled. Macs without the Swift command line tools will use the Tesseract fallback."
fi
.venv/bin/python assets/finalize_macos_app.py
.venv/bin/python assets/check_macos_bundle.py --min-macos 15.0 "dist/Radiant Task Assistant.app"

print "Built: dist/Radiant Task Assistant.app"
if [[ -t 0 ]]; then read "?Press Return to close..."; fi
