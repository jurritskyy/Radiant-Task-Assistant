#!/bin/zsh
cd "${0:A:h}"
if [[ -x ".venv/bin/python" ]]; then
  exec ".venv/bin/python" "roblox_task_assistant_qt.py"
fi
print "The project virtual environment is missing. Create it and install requirements first."
read "?Press Return to close..."
