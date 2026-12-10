#!/bin/bash
# Running Lab — run it on this Mac. Double-click this file (or run: ./run-local.command).
# Serves the app folder; no internet needed. Your phone can open it too if it's on the same Wi-Fi.
cd "$(dirname "$0")" || exit 1
ROOT="$PWD"; cd app || exit 1
PORT="${PORT:-8766}"
IP="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null)"
if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "Something is already running on port $PORT; opening it."
  open "http://localhost:$PORT/"; exit 0
fi
echo ""
echo "  Running Lab is running."
echo "  On this Mac:   http://localhost:$PORT/"
[ -n "$IP" ] && echo "  On your phone: http://$IP:$PORT/   (same Wi-Fi)"
echo ""
echo "  Keep this window open while you use it. Press Ctrl+C to stop."
echo ""
[ -z "$NO_OPEN" ] && (for i in $(seq 1 60); do curl -s -o /dev/null "http://localhost:$PORT/" && break; sleep 0.5; done; open "http://localhost:$PORT/") &
# Mac engine (optional): if setup-mac-engine.command has been run, serve with it for ~5x faster form checks.
ENGINE="$ROOT/engine"
if [ -x "$ENGINE/.venv/bin/python" ]; then
  echo "  Starting the Mac engine (first start takes a few seconds)..."
  PORT="$PORT" exec "$ENGINE/.venv/bin/python" "$ENGINE/server.py"
fi
echo "  (Tip: run setup-mac-engine.command once for much faster form checks.)"
# same server without the engine: it still answers byte-range requests, which phone browsers need for video
PORT="$PORT" exec python3 "$ENGINE/server.py"
