#!/bin/sh
# Second Read: double-click (macOS) or run ./start.command (Linux). The first run sets everything up.
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
  echo "Setting up Second Read for the first time..."
  python3 -m venv .venv || { echo "Python 3.10+ is needed: https://www.python.org/downloads/"; exit 1; }
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -e ".[nlp]" || { echo "Setup failed: check the internet connection and run again."; exit 1; }
  .venv/bin/python -m spacy download en_core_web_sm
fi
exec .venv/bin/python -m secondread.cli serve "$@"
