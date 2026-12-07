#!/usr/bin/env bash
# Basalt 0.7.1 + Qwen4-35B-A3B on the RTX 5060 Ti 16 GB / 30 GB RAM - tuned launcher.
#
#   ./basalt-tuned.sh                     start (last pack, else official)
#   ./basalt-tuned.sh start uncensored    start the OpenUncensored repack
#   ./basalt-tuned.sh stop
#   ./basalt-tuned.sh status              /slots + /metrics one-liners
#   ./basalt-tuned.sh logs                follow the engine log
#   ./basalt-tuned.sh packs               what is installed on disk
#
# One engine at a time: both packs are ~20 GiB resident and cannot share the card.
# Chat UI http://127.0.0.1:8080 · API http://127.0.0.1:8080/v1
set -uo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
BASE="${BASALT_HOME:-$HOME/basalt}"
ENGINE="$BASE/engine"
PORT=8080
URL="http://127.0.0.1:$PORT"
mkdir -p "$HERE/run" "$BASE/profiles"
PIDFILE="$HERE/run/server.pid"
LOG="$HERE/run/server.log"
PACKNAME="$HERE/run/pack"

# ---- tuned flag set (see docs/TUNING.md for the measurement behind each line)
TUNED_FLAGS=(
  --host 127.0.0.1 --port "$PORT"
  --max-context 262144 --kv int8 --max-running 1
  --vision dynamic
  --vram-reserve-mib 1000
  --ram-reserve-mib 2048
  --checkpoint-pool-mib 512
  --pool-workers 8 --prefill-cpu-share 0.45
  --adapt-every 8
  --conversation-cache-mib 1024 --prompt-cache-root 1024
  --resident-budget-gib 11
)

pack_path() {
  case "$1" in
    official)   echo "$BASE/models/Qwen4-35B-A3B-NVFP4.basalt" ;;
    uncensored) echo "$BASE/models/Qwen4-35B-A3B-NVFP4-Basalt-Uncensored.basalt" ;;
    *) return 1 ;;
  esac
}

# CUDA 13 runtime (libcudart/libcublas .so.13) ships in Python wheels, not in the release archive.
export LD_LIBRARY_PATH="$ENGINE/.venv/lib/python3.12/site-packages/nvidia/cu13/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
[ -x "$HOME/.hermes/tools/ffmpeg-9.0.1-linux-x64/bin/ffmpeg" ] && \
  export PATH="$HOME/.hermes/tools/ffmpeg-9.0.1-linux-x64/bin:$PATH"

running() { [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; }

stop() {
  if running; then
    local pid; pid="$(cat "$PIDFILE")"
    kill "$pid" 2>/dev/null
    for _ in $(seq 60); do kill -0 "$pid" 2>/dev/null || break; sleep 1; done
    kill -9 "$pid" 2>/dev/null
  fi
  rm -f "$PIDFILE"
}

start() {
  local name="${1:-official}" pack profile
  pack="$(pack_path "$name")" || { echo "unknown pack: $name (official|uncensored)"; exit 2; }
  [ -x "$ENGINE/bin/basalt" ] || { echo "engine missing at $ENGINE/bin/basalt"; exit 1; }
  [ -s "$pack" ] || { echo "model pack missing at $pack"; exit 1; }
  stop
  sleep 2
  profile="$BASE/profiles/learned-$name.prof"
  [ -f "$profile" ] || cp "$BASE/profiles/seed.prof" "$profile"
  cd "$ENGINE" || exit 1
  setsid nohup bin/basalt serve "$pack" "${TUNED_FLAGS[@]}" \
    --expert-profile "$profile" --expert-profile-save "$profile" \
    > "$LOG" 2>&1 < /dev/null &
  echo $! > "$PIDFILE"
  echo "$name" > "$PACKNAME"
  echo "starting $name (log: $LOG)"
  for _ in $(seq 300); do
    grep -qE "loaded .*cuda0=|slots .* up to " "$LOG" 2>/dev/null && break
    running || { echo "engine exited:"; tail -15 "$LOG"; rm -f "$PIDFILE"; exit 1; }
    sleep 1
  done
  grep -E "loaded|slots|experts|RAM" "$LOG" | tail -5
  echo "ready: $URL   (kill with: $0 stop)"
}

status() {
  echo "pack: $(cat "$PACKNAME" 2>/dev/null || echo unknown)"
  curl -fsS -m 3 "$URL/slots" 2>/dev/null | python3 -c 'import json,sys;d=json.load(sys.stdin);s=d[0] if isinstance(d,list) else d;print("slot: state=%s ctx_used=%s generated=%s tok_s=%.0f" % (s.get("state"),s.get("ctx_used"),s.get("generated"),s.get("tok_s") or 0))' 2>/dev/null || echo "no /slots"
  curl -fsS -m 3 "$URL/metrics" 2>/dev/null | python3 -c '
import json,sys
m=json.load(sys.stdin);e=m.get("engine",{});l=m.get("live",{});t=m.get("totals",{})
print("model %s | ctx %s | kv %s | experts in VRAM %s/%s | vram free %s MiB" % (e.get("model"),e.get("max_context"),e.get("kv"),e.get("expert_slots"),e.get("expert_total"),e.get("vram_free_mib")))
print("now: %s %s" % (l.get("state"), (("%.0f tok/s"%l["tok_s"]) if l.get("tok_s") else "")))
if t.get("decode_ms"): print("since start: %s reqs, %s tokens, avg %.0f tok/s" % (t.get("requests"),t.get("written"),(t.get("written") or 0)/t["decode_ms"]*1000))' 2>/dev/null || echo "no /metrics"
  awk '/MemAvailable/{printf "RAM available: %.1f GiB\n", $2/1048576}' /proc/meminfo
}

packs() {
  local n p
  for n in official uncensored; do
    p="$(pack_path "$n")"
    if [ -s "$p" ]; then printf '%-11s %6.1f GB  %s\n' "$n" "$(awk -v b="$(stat -c%s "$p")" 'BEGIN{print b/1e9}')" "$p"
    else printf '%-11s missing (incomplete download?)\n' "$n"; fi
  done
}

case "${1:-start}" in
  start|restart)  stop; start "${2:-$(cat "$PACKNAME" 2>/dev/null || echo official)}" ;;
  stop)           stop; echo stopped ;;
  status)         status ;;
  logs)           tail -n 60 -f "$LOG" ;;
  packs)          packs ;;
  *)              echo "usage: $0 {start [official|uncensored]|stop|status|logs|packs}"; exit 2 ;;
esac
