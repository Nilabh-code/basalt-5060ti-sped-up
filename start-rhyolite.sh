#!/usr/bin/env bash
# Rhyolite (Basalt fork) + Qwen4-35B-A3B on the RTX 5060 Ti 16 GB / 30 GB RAM.
#
#   ./start-rhyolite.sh                     start (last pack, else official)
#   ./start-rhyolite.sh start uncensored    the OpenUncensored repack
#   ./start-rhyolite.sh stop | status | logs | packs
#
# Same packs, same profiles dir, same port as start-basalt.sh - only the engine binary
# and its flag set differ. Falls back cleanly: stop this, then ./start-basalt.sh start.
#
# Why these flags: docs/TUNING.md. Summary - `max` RAM mode (--resident-budget-gib 9.5)
# beats mmap mode on this box (mmap leaves ~4,200 experts on the SSD and measured *slower*
# than stock), and the fork's --exp toggles (dflash_graph, i8_vhead, cache_v2,
# dflash_nvfp4, ...) are what actually buy the speed.
set -uo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
BASE="${BASALT_HOME:-$HOME/basalt}"
RHYOLITE="${RHYOLITE_SRC:-$HOME/rhyolite-src}"
ENGINE="$RHYOLITE"
BIN="$RHYOLITE/bin/basalt"
TOOLCHAIN="${CUDA_VENV:-$HOME/rhyolite-toolchain}"
PORT=8080
URL="http://127.0.0.1:$PORT"
mkdir -p "$HERE/run" "$BASE/profiles"
PIDFILE="$HERE/run/rhyolite.pid"
LOG="$HERE/run/rhyolite.log"
PACKNAME="$HERE/run/pack"
KEYFILE="${BASALT_API_KEY_FILE:-$HOME/.basalt-api-key}"

# Expose on the network: `start <pack> --expose` or BASALT_EXPOSE=1.
# Binds 0.0.0.0 and REQUIRES an api key on /v1/* - never expose this box without one.
EXPOSE="${BASALT_EXPOSE:-0}"
for a in "$@"; do [ "$a" = "--expose" ] && EXPOSE=1; done

# CUDA 13 runtime libs: the wheel tree, or the old engine venv if the toolchain venv is gone.
for d in "$TOOLCHAIN/lib/python3.12/site-packages/nvidia/cu13/lib" \
         "$BASE/engine/.venv/lib/python3.12/site-packages/nvidia/cu13/lib"; do
  [ -d "$d" ] && export LD_LIBRARY_PATH="$d${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" && break
done

# The fork's validated lossless toggles (kit/rhyolite-serve.sh) - all bit-exact.
EXP_TOGGLES="sat_boost=2,head_pf=24,warm_mmap=3,async_mmap_swap=1,async_res_up=1,swap_yield=1,fast_mmap_stage=1,dflash_ple_pf=1,adapt_on_prompt=1,adapt_on_short=1,seed_top=64,seed_cont_keep=0.75,seed_large_top=384,seed_large_tok=256,seed_slow_tok=64,seed_shift_th=0.10,nonblock_swap=1,pipe_swap=1,cache_v2=1,smart_admit=1,once_swaps=0,slow_decay=0.998,slow_w=0.5,cand_slow_w=0.5,prior_w=0.5,cand_prior_w=0.5,slow_admit=1.8,cand_min=1.0,swap_margin=0.5,kv_rescue=1,safe_profile_min_win=2000,dflash_graph=1,ple_async=1,dflash_nvfp4=1,dflash_cb_host=1,dflash_cb_hot=1,dflash_swiglu=1,i8_vhead=${BASALT_I8_VHEAD:-0},dflash_head_hi6=1"

FLAGS=(
  --max-context "${BASALT_MAX_CTX:-524288}" --kv int8 --max-running "${BASALT_SLOTS:-2}"
  --vision dynamic
  --vram-reserve-mib "${BASALT_VRAM_RESERVE_MIB:-1000}"
  --checkpoint-pool-mib 512
  --pool-workers 9 --prefill-cpu-share 0.45
  --adapt-every 1 --adapt-swaps 20 --adapt-decay 0.95
  --short-read 256
  --ple-row-cache 8388608
  --conversation-cache-mib 1024 --prompt-cache-root 1024
  --resident-budget-gib "${BASALT_RESIDENT_GIB:-10}"
  --exp "${BASALT_EXP:-$EXP_TOGGLES}"
)

pack_path() {
  case "$1" in
    official)   echo "$BASE/models/Qwen4-35B-A3B-NVFP4.basalt" ;;
    uncensored) echo "$BASE/models/Qwen4-35B-A3B-NVFP4-Basalt-Uncensored.basalt" ;;
    *) return 1 ;;
  esac
}

running() { [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; }

# Keep basalt's pages in RAM instead of swap: run the engine in a dedicated
# cgroup with swap disabled. Other apps (Brave, Hermes, ...) absorb the swap.
pin_no_swap() {
  local rel parent cg
  rel="$(awk -F: '/^0::/{print $3; exit}' /proc/self/cgroup 2>/dev/null)" || return 0
  case "$rel" in
    */app.slice*) parent="${rel%%/app.slice*}/app.slice" ;;
    *)            parent="$rel" ;;
  esac
  cg="/sys/fs/cgroup$parent/basalt-ram.scope"
  mkdir -p "$cg" 2>/dev/null || return 0
  echo 0 > "$cg/memory.swap.max" 2>/dev/null || true
  echo "$$" > "$cg/cgroup.procs" 2>/dev/null || true
}

stop() {
  if running; then
    local pid; pid="$(cat "$PIDFILE")"
    kill "$pid" 2>/dev/null
    for _ in $(seq 60); do kill -0 "$pid" 2>/dev/null || break; sleep 1; done
    kill -9 "$pid" 2>/dev/null
  fi
  rm -f "$PIDFILE"
}

MODELS_DISK_UUID="${BASALT_MODELS_DISK_UUID:-362A70222A6FDD7D}"

# The packs may live on a second drive that automounts late; mount it if the path is dead.
ensure_models() {
  [ -d "$BASE/models/" ] && return 0
  [ -L "$BASE/models" ] || return 0
  udisksctl mount -b "/dev/disk/by-uuid/$MODELS_DISK_UUID" >/dev/null 2>&1 || true
  for _ in $(seq 30); do [ -d "$BASE/models/" ] && return 0; sleep 0.5; done
  echo "!! model packs not reachable: mount the models drive (udisksctl mount -b /dev/disk/by-uuid/$MODELS_DISK_UUID)" >&2
  return 1
}

start() {
  local name="${1:-official}" pack profile
  ensure_models || exit 1
  pack="$(pack_path "$name")" || { echo "unknown pack: $name (official|uncensored)"; exit 2; }
  [ -x "$BIN" ] || { echo "rhyolite binary missing at $BIN (run ./build-rhyolite.sh)"; exit 1; }
  [ -s "$pack" ] || { echo "model pack missing at $pack"; exit 1; }
  stop; sleep 2
  profile="$BASE/profiles/rhyolite-$name.prof"
  if [ ! -f "$profile" ]; then
    if [ -f "$RHYOLITE/profiles/qwen4-35b-a3b-rtx5060ti.prof" ]; then
      cp "$RHYOLITE/profiles/qwen4-35b-a3b-rtx5060ti.prof" "$profile"
    else
      cp "$BASE/profiles/seed.prof" "$profile" 2>/dev/null || true
    fi
  fi
  cd "$ENGINE" || exit 1
  pin_no_swap || true
  NET=(--host 127.0.0.1 --port "$PORT")
  if [ "$EXPOSE" = "1" ]; then
    if [ ! -s "$KEYFILE" ]; then
      mkdir -p "$(dirname "$KEYFILE")"
      ( umask 077; python3 -c 'import secrets;print("sk-basalt-"+secrets.token_urlsafe(32))' > "$KEYFILE" )
      echo "generated api key: $KEYFILE (0600)"
    fi
    chmod 600 "$KEYFILE"
    NET=(--host 0.0.0.0 --port "$PORT" --api-key-file "$KEYFILE")
    echo "exposed: http://$(hostname -I | awk '{print $1}'):$PORT/v1  (Bearer key in $KEYFILE)"
  fi
  setsid nohup "$BIN" serve "$pack" "${NET[@]}" "${FLAGS[@]}" \
    --expert-profile "$profile" --expert-profile-save "$profile" \
    > "$LOG" 2>&1 < /dev/null &
  echo $! > "$PIDFILE"
  echo "$name" > "$PACKNAME"
  echo "starting rhyolite/$name (log: $LOG)"
  for _ in $(seq 300); do
    grep -qE "loaded .*cuda0=|slots .* up to " "$LOG" 2>/dev/null && break
    running || { echo "engine exited:"; tail -15 "$LOG"; rm -f "$PIDFILE"; exit 1; }
    sleep 1
  done
  grep -E "loaded|slots|warning" "$LOG" | tail -4
  echo "ready: $URL   (kill with: $0 stop)"
}

status() {
  local AUTH=()
  [ -s "$KEYFILE" ] && AUTH=(-H "Authorization: Bearer $(cat "$KEYFILE")" -H "x-api-key: $(cat "$KEYFILE")")
  echo "pack: $(cat "$PACKNAME" 2>/dev/null || echo unknown)  engine: rhyolite"
  curl -fsS -m 3 "${AUTH[@]}" "$URL/slots" 2>/dev/null | python3 -c 'import json,sys;d=json.load(sys.stdin);s=d[0] if isinstance(d,list) else d;print("slot: state=%s ctx_used=%s generated=%s tok_s=%.0f" % (s.get("state"),s.get("ctx_used"),s.get("generated"),s.get("tok_s") or 0))' 2>/dev/null || echo "no /slots"
  curl -fsS -m 3 "${AUTH[@]}" "$URL/metrics" 2>/dev/null | python3 -c '
import json,sys
m=json.load(sys.stdin);e=m.get("engine",{});t=m.get("totals",{})
print("model %s | ctx %s | kv %s | experts in VRAM %s/%s | vram free %s MiB" % (e.get("model"),e.get("max_context"),e.get("kv"),e.get("expert_slots"),e.get("expert_total"),e.get("vram_free_mib")))
if t.get("decode_ms"): print("since start: %s reqs, %s tokens, avg %.0f tok/s" % (t.get("requests"),t.get("written"),(t.get("written") or 0)/t["decode_ms"]*1000))' 2>/dev/null || echo "no /metrics"
  awk '/MemAvailable/{printf "RAM available: %.1f GiB\n", $2/1048576}' /proc/meminfo
}

packs() {
  local n p
  for n in official uncensored; do
    p="$(pack_path "$n")"
    if [ -s "$p" ]; then printf '%-11s %6.1f GB  %s\n' "$n" "$(awk -v b="$(stat -c%s "$p")" 'BEGIN{print b/1e9}')" "$p"
    else printf '%-11s missing\n' "$n"; fi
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
