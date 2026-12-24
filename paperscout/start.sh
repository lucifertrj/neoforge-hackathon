#!/usr/bin/env sh
# PaperScout: one command. Sets everything up the first time (about 5 to 10 minutes), then opens the demo.
set -e
cd "$(dirname "$0")"
PY=$(command -v python3 || command -v python || true)
if [ -z "$PY" ]; then echo "Python 3.10 or newer is needed: https://www.python.org/downloads/"; exit 1; fi
if [ ! -x .venv/bin/python ]; then
  echo "Creating a Python environment in .venv ..."
  "$PY" -m venv .venv
fi
echo "Installing packages (first time takes a few minutes) ..."
.venv/bin/python -m pip install --disable-pip-version-check -q -r requirements.txt
exec .venv/bin/python -m paperscout.launch
