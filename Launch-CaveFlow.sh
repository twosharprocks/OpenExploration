#!/bin/sh
# Run with sh Launch-CaveFlow.sh from a trusted checkout or extracted source ZIP.
set -eu
cd "$(dirname "$0")"
if [ -x .venv/bin/python ]; then
    python=.venv/bin/python
else
    python=python3
fi
if ! "$python" -c 'import sys, tkinter, numpy, PIL.ImageTk, reportlab; sys.exit(sys.version_info < (3,11))'; then
    printf '%s\n' "CaveFlow needs Python 3.11+ with Tk, NumPy, Pillow and ReportLab." \
        "See docs/desktop.md for the one-time setup. No software was installed."
    exit 1
fi
exec "$python" -B -m caveflow.launcher
