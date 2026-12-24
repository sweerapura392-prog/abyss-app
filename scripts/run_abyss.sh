#!/usr/bin/env sh
# Linux/macOS dev launcher (the app targets Windows 11; some features are Windows-only)
cd "$(dirname "$0")/.." && exec python3 main.py "$@"
