#!/usr/bin/env bash
# One command to serve the model over Tailscale with a single stable API key.
#
#   ./basalt.sh              start: tailscale up if needed, engine loaded, prints the URL + key
#   ./basalt.sh stop
#   ./basalt.sh status
#   ./basalt.sh key          print the API key
#   ./basalt.sh setup        one-time: install tailscale and join the tailnet (asks for sudo)
#
# The key lives in ~/.basalt-api-key (0600) and never changes: the engine is started with
# --api-key-file, so every client (OrcaRoute, curl, your phone) uses the same one.
set -uo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
LAUNCHER="$HERE/start-rhyolite.sh"
KEYFILE="${BASALT_API_KEY_FILE:-$HOME/.basalt-api-key}"
TS_HOST="${TS_HOSTNAME:-rtx5060ti}"
PACK="${BASALT_PACK:-uncensored}"
PORT="${BASALT_PORT:-8080}"

ensure_key() {
  if [ ! -s "$KEYFILE" ]; then
    ( umask 077; python3 -c 'import secrets;print("sk-basalt-"+secrets.token_urlsafe(32))' > "$KEYFILE" )
    echo "created API key in $KEYFILE"
  fi
  chmod 600 "$KEYFILE"
}

ts_setup() {
  echo "== installing tailscale (sudo) =="
  curl -fsSL https://tailscale.com/install.sh | sh || { echo "install failed"; exit 1; }
  sudo systemctl enable --now tailscaled
  sudo tailscale up --hostname "$TS_HOST"
}

# Make sure the tailnet is up. Returns 0 when this box has a 100.x address.
ensure_tailscale() {
  command -v tailscale >/dev/null 2>&1 || {
    echo "tailscale is not installed. Run once:  sudo $0 setup" >&2
    return 1
  }
  if ! tailscale status >/dev/null 2>&1; then
    echo "== tailscaled is not up (sudo) =="
    sudo systemctl enable --now tailscaled || return 1
    sudo tailscale up --hostname "$TS_HOST" || return 1
  fi
  TS_IP="$(tailscale ip -4 2>/dev/null | head -1)"
  [ -n "$TS_IP" ] || { echo "no tailscale IPv4; check 'tailscale status'" >&2; return 1; }
  TS_NAME="$(tailscale status --json 2>/dev/null | python3 -c '
import json,sys
d=json.load(sys.stdin)
print((d.get("Self") or {}).get("DNSName","").rstrip("."))' 2>/dev/null)"
  [ -n "$TS_NAME" ] || TS_NAME="$TS_HOST"
  return 0
}

start() {
  ensure_key
  if ensure_tailscale; then
    TS_OK=1
  else
    TS_OK=0
    echo "!! starting local-only (no tailnet). Fix with: sudo $0 setup" >&2
  fi

  BASALT_EXPOSE=1 "$LAUNCHER" start "$PACK" --expose || exit 1

  KEY="$(cat "$KEYFILE")"
  echo
  echo "=============================================================="
  if [ "$TS_OK" = "1" ]; then
    echo " tailnet   http://$TS_NAME:$PORT/v1      (also http://$TS_IP:$PORT/v1)"
  fi
  echo " lan       http://$(hostname -I | awk '{print $1}'):$PORT/v1"
  echo " local     http://127.0.0.1:$PORT/v1"
  MODEL="$(curl -fsS -m 5 -H "Authorization: Bearer $KEY" "http://127.0.0.1:$PORT/v1/models" | python3 -c 'import json,sys;print(json.load(sys.stdin)["data"][0]["id"])' 2>/dev/null)"
  echo " model     $MODEL"
  echo " api key   $KEY"
  echo
  echo " test:"
  echo "   curl -s http://${TS_NAME:-127.0.0.1}:$PORT/v1/chat/completions \\"
  echo "     -H 'Authorization: Bearer \$KEY' -H 'Content-Type: application/json' \\"
  echo "     -d '{\"model\":\"$MODEL\",\"messages\":[{\"role\":\"user\",\"content\":\"hi\"}],\"max_tokens\":64}'"
  echo "=============================================================="
}

case "${1:-start}" in
  setup)   ts_setup ;;
  start)   start ;;
  stop)    "$LAUNCHER" stop ;;
  status)  "$LAUNCHER" status; command -v tailscale >/dev/null && tailscale status | head -3 ;;
  key)     ensure_key; cat "$KEYFILE" ;;
  *)       echo "usage: $0 {start|stop|status|key|setup}"; exit 2 ;;
esac
