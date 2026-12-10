#!/bin/bash
# Running Lab: one-time setup of the optional Mac engine (pose tracking on this Mac's GPU).
# Needs Python 3.9-3.12 and about 600 MB of disk. Run once, then use run-local.command as usual.
cd "$(dirname "$0")/engine" || exit 1
PY=""
for c in python3.12 python3.11 python3.10 /opt/homebrew/bin/python3.12 /opt/homebrew/bin/python3.11 /opt/homebrew/bin/python3.10 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if (3,9)<=sys.version_info[:2]<=(3,12) else 1)' 2>/dev/null; then PY="$c"; break; fi
done
[ -z "$PY" ] && { echo "Need Python 3.9 to 3.12 (for example: brew install python@3.11)."; exit 1; }
echo "Using $PY"
"$PY" -m venv .venv && .venv/bin/pip install -q --upgrade pip && .venv/bin/pip install -q "mediapipe==0.10.21" opencv-python-headless || exit 1
.venv/bin/python -c "import mediapipe, cv2; print('Mac engine ready: mediapipe', mediapipe.__version__)"
echo "Now start Running Lab with run-local.command."
