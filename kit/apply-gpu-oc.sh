#!/usr/bin/env bash
# Apply the validated RTX 5060 Ti profile from Nesbesss/rhyolite's tuning kit.
# ROOT REQUIRED - this is the one step the agent cannot do for you.
#
#   ./kit/apply-gpu-oc.sh            install the service + write the 198W / +350 / +6000 profile
#   ./kit/apply-gpu-oc.sh --verify   check clocks, bandwidth and for any Xid errors
#
# Why: decode on Qwen4-35B-A3B is ~85% GDDR7 memory-bandwidth bound. Their sweep measured
# D2D 351 -> 455 GB/s at +350 core / +6000 NVML mem with 0 bit errors over 245 GB moved.
set -euo pipefail

# Under sudo $HOME is /root; resolve the invoking user's home instead.
if [ "$(id -u)" -eq 0 ] && [ -n "${SUDO_USER:-}" ]; then
  USER_HOME="$(getent passwd "$SUDO_USER" | cut -d: -f6)"
else
  USER_HOME="$HOME"
fi

RHYOLITE="${RHYOLITE_SRC:-$USER_HOME/rhyolite-src}"
PACK="${PACK:-$USER_HOME/basalt/models/Qwen4-35B-A3B-NVFP4-Basalt-Uncensored.basalt}"
CONF=/etc/default/rtx-blackwell-tune

verify() {
  echo "== clocks =="
  nvidia-smi --query-gpu=clocks.sm,clocks.mem,power.draw,power.limit,temperature.gpu \
             --format=csv
  echo "== d2d bandwidth =="
  if [ -f "$RHYOLITE/benchmarks/d2d_bw.py" ]; then
    python3 "$RHYOLITE/benchmarks/d2d_bw.py" --stress 2>/dev/null | tail -5
  fi
  echo "== Xid errors (empty is good) =="
  sudo dmesg | grep -i "NVRM: Xid" | tail -5 || true
}

if [ "${1:-}" = "--verify" ]; then verify; exit 0; fi

[ "$(id -u)" -eq 0 ] || { echo "run with sudo: sudo $0"; exit 1; }

echo "installing kit (sysctl + limits + nvme keepawake) ..."
"$RHYOLITE/kit/install-tuning.sh" --user "${SUDO_USER:-$USER}" --sysctl --limits \
  --keepawake "$PACK"
echo "installing GPU OC service (starts at 0/0) ..."
"$RHYOLITE/kit/install-tuning.sh" --gpu-oc

echo "writing validated RTX 5060 Ti profile to $CONF ..."
cat > "$CONF" <<'EOF'
# RTX 5060 Ti 16 GB - validated max (P1/CUDA). Step down to +300/+5600 if 3D games in P0 artifact.
POWER_LIMIT_W=198
GFX_OFFSET_MHZ=350
MEM_OFFSET_MHZ=6000
EOF

systemctl restart rtx-blackwell-tune.service || systemctl start rtx-blackwell-tune.service
sleep 2
systemctl --no-pager status rtx-blackwell-tune.service | head -8
verify
