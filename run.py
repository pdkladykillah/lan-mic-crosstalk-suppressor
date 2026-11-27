"""Launcher script for PyInstaller (which needs a file, not `-m package`)."""

import sys

from lan_mic_suppressor.main import main

if __name__ == "__main__":
    sys.exit(main())
