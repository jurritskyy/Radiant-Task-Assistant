#!/bin/zsh
# Double-click launcher for Radiant Task Assistant (macOS).
#
# Installs whatever the scanner needs when it is missing — the Python
# environment, the pinned packages, and Tesseract OCR — then starts the app.
# Pass --check to run the setup without launching, or --reinstall to rebuild
# the environment from scratch.
set -u
cd "${0:A:h}" || exit 1

launch=1
reinstall=0
for arg in "$@"; do
  case "$arg" in
    --check) launch=0 ;;
    --reinstall) reinstall=1 ;;
    *) print "Unknown option: $arg"; launch=0 ;;
  esac
done

fail() {
  print ""
  print "ERROR: $1"
  print ""
  if [[ -t 0 ]]; then read -k 1 "?Press any key to close this window..."; print ""; fi
  exit 1
}

STEP_COUNT=5
step=0
step_note() {
  step=$((step + 1))
  print ""
  print "[$step/$STEP_COUNT] $1"
}

print "Radiant Task Assistant — checking what the scanner needs"
print "Project folder: ${PWD}"

# --- 1. A supported Python ---------------------------------------------------
step_note "Looking for Python 3.12 or later"
python_bin=""
# Do not use a variable called `path`: in zsh it is tied to $PATH, and
# assigning to it silently replaces the search path.
for candidate in python3.13 python3.12 python3; do
  candidate_path="$(command -v "$candidate" 2>/dev/null)"
  [[ -n "$candidate_path" ]] || continue
  version="$("$candidate_path" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null)"
  major="${version%%.*}"
  minor="${version##*.}"
  if [[ "$major" == "3" && "$minor" -ge 12 ]]; then
    python_bin="$candidate_path"
    break
  fi
done
if [[ -z "$python_bin" ]]; then
  print "No Python 3.12+ found. Opening the download page; install it, then run this again."
  open "https://www.python.org/downloads/macos/"
  fail "Python 3.12 or later is required"
fi
print "Using $python_bin ($("$python_bin" --version 2>&1))"

# --- 2. The virtual environment ---------------------------------------------
step_note "Preparing the Python environment (.venv)"
if [[ $reinstall -eq 1 && -d .venv ]]; then
  print "Removing the existing environment as requested."
  rm -rf .venv
fi
if [[ ! -x .venv/bin/python ]]; then
  print "Creating .venv"
  "$python_bin" -m venv .venv || fail "Could not create the virtual environment"
fi
print "Environment ready"

# --- 3. The pinned packages --------------------------------------------------
step_note "Installing the packages in requirements.txt"
requirements_stamp=".venv/.requirements-installed"
needs_install=1
if [[ -f "$requirements_stamp" && -f requirements.txt ]]; then
  if [[ requirements.txt -ot "$requirements_stamp" ]]; then
    needs_install=0
  fi
fi
if [[ $needs_install -eq 1 ]]; then
  .venv/bin/python -m pip install --upgrade pip --quiet || fail "Could not upgrade pip"
  .venv/bin/python -m pip install -r requirements.txt --quiet \
    || fail "Could not install requirements.txt (check the network connection)"
  touch "$requirements_stamp"
  print "Packages installed"
else
  print "Packages already up to date (delete .venv/.requirements-installed to force)"
fi

# --- 4. Tesseract OCR --------------------------------------------------------
step_note "Checking for Tesseract OCR"
tesseract_ok=0
for candidate in /opt/homebrew/bin/tesseract /usr/local/bin/tesseract /opt/local/bin/tesseract; do
  if [[ -x "$candidate" ]]; then
    tesseract_ok=1
    print "Found $candidate"
    break
  fi
done
if [[ $tesseract_ok -eq 0 ]] && command -v tesseract >/dev/null 2>&1; then
  tesseract_ok=1
  print "Found $(command -v tesseract)"
fi
if [[ $tesseract_ok -eq 0 ]]; then
  brew_bin=""
  for candidate in /opt/homebrew/bin/brew /usr/local/bin/brew; do
    if [[ -x "$candidate" ]]; then
      brew_bin="$candidate"
      break
    fi
  done
  if [[ -z "$brew_bin" ]]; then
    print "Tesseract is missing and Homebrew is not installed."
    print "RTA opens the Tesseract install page the first time a scan needs it,"
    print "or install Homebrew from https://brew.sh/ and run: brew install tesseract"
  else
    print "Installing Tesseract with Homebrew (this can take a few minutes)..."
    "$brew_bin" install tesseract || print "Tesseract install did not finish; RTA offers it again when a scan needs it."
  fi
else
  print "Tesseract ready"
fi

# --- 5. Screen access, then start -------------------------------------------
step_note "Starting Radiant Task Assistant"
if ! .venv/bin/python - <<'PY' >/dev/null 2>&1
import Quartz
raise SystemExit(0 if Quartz.CGPreflightScreenCaptureAccess() else 1)
PY
then
  print "macOS Screen Recording access is not granted yet."
  print "RTA explains how to enable it; grant Screen Recording and Accessibility,"
  print "then quit and reopen RTA."
fi

if [[ $launch -eq 0 ]]; then
  print ""
  print "Setup check finished. Start the app by double-clicking this file."
  if [[ -t 0 ]]; then read -k 1 "?Press any key to close this window..."; print ""; fi
  exit 0
fi

exec .venv/bin/python roblox_task_assistant_qt.py
