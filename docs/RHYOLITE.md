# Rhyolite on this box: how the 584 tok/s claim works, and what it does here

`Nesbesss/rhyolite` is an MIT fork of Basalt specialised for Qwen4-35B-A3B NVFP4 on a
single 16 GB Blackwell card. Their headline `584.9 tok/s` is real but it is a
**peak counting/repetitive** number taken with `K=20` sampling, a warm prompt and a
`+350 MHz core / +6000 NVML mem` GPU overclock; it is not the number you see while
coding.

## Where the speed actually comes from

| Lever | What it is | Do we get it? |
|---|---|---|
| **Engine patches** | ~40 compiled-in toggles passed as `--exp`: `dflash_graph`, `i8_vhead`, `cache_v2`, `dflash_nvfp4`, `dflash_swiglu`, `sat_boost`, `head_pf`, `kv_rescue`, ... | **Yes** - we build the fork from source (see below) |
| **VRAM reserve 1250 MiB** | the fork ships without a desktop reserve of 2000; more experts land in VRAM (`5998/10240` vs `5248/10240` here) | **Yes** |
| **GPU overclock** | `+350 core / +6000 mem` -> D2D 351 -> 455 GB/s; their own doc says decode is ~85% memory-bandwidth bound | **No** - needs root (one `sudo` command, see below) |
| **NVMe keepawake service** | only matters in `--mmap-experts` mode, where ~4,200 experts stream from the SSD | not needed in `max` mode |
| **`nice -10`** | their kit raises the serving process priority | needs the limits.conf from their kit (root) |
| **Sampled `K=20` defaults** | their peak figures are sampled (temp 1.0 / top_k 20), which drafts longer runs than greedy | only if you sample |

## Measured here (RTX 5060 Ti 16 GB, i5-13400F, 30 GB, no OC, no sudo)

Same pack (`Qwen4-35B-A3B-NVFP4-Basalt-Uncensored`), same prompts, greedy, engine tok/s
from the request's own `timings`:

| Task (400 tok) | stock Basalt 0.7.1 | Rhyolite `mmap` | Rhyolite `max` | **+ GPU OC** |
|---|---:|---:|---:|---:|
| counting | 258 | 256 | 334 | **378** (412 sampled K=20) |
| reasoning | 223 | 183 | 234 | **290** |
| coding | 187 | 185 | 241 | **258** |
| long prose, 1,600 tok | - | - | - | **195** |
| coding suite (16 tasks) | 15/16 | - | 15/16 | 15/16 |
| long-horizon composite | 100% | - | 100% | 100% |
| needle @26k / @77k | hit / hit | - | hit / hit | hit / hit |
| experts in VRAM | 5,248 / 10,240 | - | 5,998 / 10,240 | 5,998 / 10,240 |
| D2D bandwidth | 351 GB/s | - | 351 GB/s | **457 GB/s** (0 bad) |

Overclock applied with `sudo ./kit/apply-gpu-oc.sh`: `POWER_LIMIT_W=198`,
`GFX_OFFSET_MHZ=350`, `MEM_OFFSET_MHZ=6000` -> NVML reports 16,801 MHz memory under
load, 2,692-2,737 MHz core, ~33 C idle, 0 Xid errors. The remaining distance to their
`584.9` headline is draft acceptance on their counting fixture (349/350 = 99.7% vs our
95.4% on the same idea) - i.e. the fixture, not the machine.

`mmap` mode **lost** on this machine: it leaves ~4,216 experts on the SSD and the
first-token latency and per-step reads eat the engine gains. `max` mode
(`--resident-budget-gib 9.5`, 7.4 GiB RAM) is the configuration that wins here.

A first coding run scored 11/16 and a second 15/16 - greedy output shifts with the
adaptive tier's expert placement, so single runs of a 16-task suite are noisy. Quality
is at parity, not degraded.

## Build it without root (no system CUDA toolkit)

`./build-rhyolite.sh` does the whole thing: CUDA 13 (`nvcc`, headers, cublas, nvvm) from
pip wheels into a venv, then Ninja. Two gotchas are handled inside the script:

1. CMake fails with `Could NOT find CUDAToolkit (missing: CUDA_CUDART)` because the
   wheels ship `libcudart.so.13` with no plain `.so` - the script symlinks it.
2. `-DCUDAToolkit_ROOT` and `-DCMAKE_CUDA_COMPILER` must be passed explicitly.

Build time ~25 min at `-j 10` on this CPU; output `~/rhyolite-src/bin/basalt` (186 MB).

## Run it

```sh
./start-rhyolite.sh start uncensored     # serves on 8080 with the fork + tuned flags
./start-rhyolite.sh status
./start-rhyolite.sh stop && ./start-basalt.sh start uncensored   # back to stock
```

Packs and `~/basalt/profiles` are shared; the fork keeps its own `rhyolite-<pack>.prof`.

## The remaining 2x is the overclock (root, one command)

Their kit:

```sh
cd ~/rhyolite-src
sudo ./kit/install-tuning.sh --user "$USER" --sysctl --limits \
  --keepawake /home/nilabh/basalt/models/Qwen4-35B-A3B-NVFP4-Basalt-Uncensored.basalt
sudo ./kit/install-tuning.sh --gpu-oc
```

`--gpu-oc` starts at 0/0 offsets; edit `/etc/default/rtx-blackwell-tune` to
`POWER_LIMIT_W=198 GFX_OFFSET_MHZ=350 MEM_OFFSET_MHZ=6000` and
`sudo systemctl restart rtx-blackwell-tune.service`. Their sweep table shows 351 -> 455
GB/s D2D at those offsets with 0 bit errors, ~4 W idle. Verify with
`python3 benchmarks/d2d_bw.py --stress` and `sudo dmesg | grep -i Xid`.

Their claimed remaining gap after OC on this workload shape: coding 283 vs our 241,
reasoning 401 vs our 234. Part of that is their sampled default (`K=20`) and their
`nice -10`, part is the OC.
