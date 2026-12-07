#!/usr/bin/env bash
# Desktop launcher for the Basalt/Rhyolite engine.
# Double-click friendly: opens a terminal that starts the engine and stays open,
# or, if it is already serving, just says where and how to reach it.
set -uo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
KEYFILE="$HOME/.basalt-api-key"
URL_LOCAL="http://127.0.0.1:8080"
TS_NAME="rtx5060ti.tailcb8887.ts.net"

term() { for t in ptyxis kgx gnome-terminal konsole xfce4-terminal x-terminal-emulator; do
           command -v "$t" >/dev/null && { echo "$t"; return 0; }; done; return 1; }

already_up() {
  curl -fsS -m 2 -H "Authorization: Bearer $(cat "$KEYFILE" 2>/dev/null)" \
    "$URL_LOCAL/v1/models" >/dev/null 2>&1
}

MSG="Basalt is already serving
local:   $URL_LOCAL/v1
tailnet: http://$TS_NAME:8080/v1
key:     $KEYFILE  (print with: basalt key)"

if already_up; then
  notify-send -i utilities-terminal --expire-time=8000 "Basalt already running" "$MSG" 2>/dev/null
  echo "$MSG"
  exit 0
fi

# --status: report only, never open a window (used by tests)
if [ "${1:-}" = "--status" ]; then echo "not running"; exit 1; fi

if T="$(term)"; then
  if [ "$T" = "ptyxis" ]; then
    exec ptyxis -- bash -c "cd '$HERE' && ./basalt.sh start; echo; echo 'press Enter to close'; read -r"
  fi
  exec "$T" -e bash -c "cd '$HERE' && ./basalt.sh start; echo; echo 'press Enter to close'; read -r"
fi

# no terminal: start detached and notify
notify-send -i utilities-terminal "Basalt" "starting the model (about 20 s)…" 2>/dev/null
cd "$HERE" && ./basalt.sh start >> "$HERE/run/desktop-launch.log" 2>&1
if already_up; then
  notify-send -i utilities-terminal "Basalt ready" "local: $URL_LOCAL/v1
tailnet: http://$TS_NAME:8080/v1" 2>/dev/null
else
  notify-send -i dialog-error "Basalt failed" "see $HERE/run/desktop-launch.log" 2>/dev/null
fi
