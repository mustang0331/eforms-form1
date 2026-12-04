#!/bin/sh
# Double-click this on a Mac to start the eForms Form 1 helper. The first time, it installs the helper (a few
# minutes), then opens the setup window. Linux: run it from a terminal (./"Start eForms Helper.command").
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
  echo "Installing the eForms Form 1 helper. This takes a few minutes."
  ./install.sh || { echo; echo "The install didn't finish. Read the messages above, then try again."; exit 1; }
fi
if ! .venv/bin/python -c "import tkinter" 2>/dev/null; then
  echo "This Python has no Tkinter, which the setup window needs."
  echo "macOS with Homebrew: brew install python-tk   Linux: install python3-tk   Or use the menu: ./atf"
  exit 1
fi
exec .venv/bin/python src/gui.py
