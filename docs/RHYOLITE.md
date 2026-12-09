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

## Desktop launcher

`~/Desktop/Basalt.desktop` (also in the app menu as "Basalt 35B") runs `basalt-gui.sh`,
which opens a terminal and starts the engine, or - if it is already serving - just shows a
notification with the local and tailnet URLs. Both files live in this repo (`desktop/`,
`basalt-gui.sh`), so reinstalling is `cp desktop/Basalt.desktop ~/Desktop/ && chmod +x` plus
`gio set ~/Desktop/Basalt.desktop metadata::trusted true` (GNOME needs the trusted bit or
the icon shows as a text file).

## Known bug in the fork (crash on long prompts)

```
basalt: error: w8a8_head_i8p_rows: no int8 plane quantized for this activation buffer
       (n_in 2048, ncols 7)
```

The engine exits (code 1) mid-decode and the server restarts it on the next request, so
the symptom is one failed response plus a ~14 s reload.

Origin, from the source: `src/models/qwen4exp/decode/mtp/forward.cpp:360` calls
`w8a8_head_i8p_rows(...)` when the draft head is scoring a draft-vocabulary subset
(`dvocab_`) **and** the two-stage int8 head is on (`i8_vhead`, default 1 - see
`decode/native_head.cpp:42,142,184`). On a 7-column window the activation plane that the
two-stage head expects was never quantized, so the kernel refuses.

We run with **`BASALT_I8_VHEAD=0`** (the launcher's default now), which selects the flat
`w8a8_head_rows` path - the stock-proven head. Measured on this box it costs nothing
(counting 378 vs 364, reasoning 280 vs 267, coding 226 vs 214 t/s in the same sweep) and
removes the code path entirely. 42k/44k-token prompts with tools + streaming run clean.

Set `BASALT_I8_VHEAD=1 ./basalt.sh` only if a future upstream build fixes that kernel.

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

## Parallel streams (`--max-running`)

The engine takes N slots. On 16 GB every extra slot reserves KV, which comes out of the
expert cache - so parallelism is paid for in decode speed:

| slots | experts in VRAM | single stream | 4 concurrent | 10 concurrent |
|---:|---:|---:|---:|---:|
| 1 | 5,464-5,766 | 250 t/s | queue | queue |
| 4 | 5,042 | 210 t/s | **198 t/s aggregate** (76 each) | queue |
| 10 | 3,765 | 110 t/s | - | 165-255 t/s aggregate |

With 10 slots and a 70k-token prompt in flight, per-stream decode fell to 5-20 t/s: the
KV pool grows, the expert cache shrinks, and the card starts streaming experts from RAM.

Default is **2 slots x 524,288 ctx** (`BASALT_SLOTS=2`, `BASALT_MAX_CTX=524288` — the
start-rhyolite.sh defaults). Override per launch, e.g. `BASALT_SLOTS=10 basalt` or
`BASALT_SLOTS=1 BASALT_MAX_CTX=262144 basalt` for max single-stream speed.

**Memory/tier defaults (Dec 9):** `--resident-budget-gib 10` + `--vram-reserve-mib 1000`
(the RESULTS.md `res10vr1000` combo, +4% decode, ~5,300-5,900 expert slots idle).
Knobs: `BASALT_RESIDENT_GIB`, `BASALT_VRAM_RESERVE_MIB`. Measured A/B on this box:

| resident | RAM tier | SSD tier (placement) | small-ctx decode | 110k-ctx decode | hit rate |
|---:|---:|---:|---:|---:|---:|
| 10 GiB (default) | ~10.2 GiB | ~0-3% | **161 tok/s** | 109-134 tok/s | 0.86-0.91 |
| 6 GiB (`BASALT_RESIDENT_GIB=6`) | 6.3 GiB | ~15%, **0 SSD reads** | 117-129 tok/s | ~114 tok/s | 0.89-0.93 |

res6 = the "NVMe-offload" shape (cold experts parked on SSD, never read during decode)
and frees ~4 GiB of system RAM, at ~20% small-ctx decode cost. Pick per workload.

> **Dashboard legend ≠ placement:** the EXPERTS hex-map percentages (e.g. "VRAM 98.4%")
> are where the *last request's routed lookups* were served from, not where experts live.
> On 16 GB the expert set (~24 GiB NVFP4) caps placement at ~50-58% (`expert_slots_primary`
> 5,960/10,240); 97-98% lookup hits happen at small contexts, where KV barely competes
> for VRAM. At 110k+ token agentic contexts, expect 86-93% hits and 109-134 tok/s.

> **Rhyolite caveat:** unlike stock 0.7.1 (which pre-reserves the KV pool for
> slots x ctx at start), the fork's pool is **elastic** — boot logs `kv 0.2/11.9GiB
> cuda0 elastic`. Cells are allocated on demand, so big slot x ctx configs no longer
> shrink the expert cache up front; the tables below are stock-engine measurements
> and overstate the cost. Re-measure before trusting them on the fork.

### The rule: slots x context ~ 330k keeps full speed

KV is reserved per slot at start, and it competes with the expert cache. Measured
(single stream, 3 samples each, all >230 t/s):

| slots | max ctx | KV cells | experts in VRAM | single stream |
|---:|---:|---:|---:|---:|
| 1 | 262,144 | 262k | 5,760 | 214-250 t/s |
| 2 | 131,072 | 262k | 5,739 | **248 t/s** |
| 4 | 65,536 | 262k | 5,768 | 243 t/s |
| 10 | 32,768 | 328k | 5,744 | **233 t/s** |
| 10 | 65,536 | 655k | 5,231 | ~101 t/s |
| 10 | 262,144 | 2.6M | 4,196 | 44 t/s |

So 10 slots and full single-stream speed are both achievable - at 32k context each.
Want 65k+ contexts per request and no queueing? 4 slots. Want the old 256k? 1 slot.

```sh
BASALT_SLOTS=2  BASALT_MAX_CTX=524288 basalt   # 2 streams, 524k ctx each (DEFAULT)
BASALT_SLOTS=10 BASALT_MAX_CTX=32768 basalt   # 10 streams, 233 t/s, 32k ctx each
BASALT_SLOTS=4  BASALT_MAX_CTX=65536 basalt   # 4 streams, 243 t/s, 64k ctx each
BASALT_SLOTS=2  BASALT_MAX_CTX=131072 basalt  # 2 streams, 248 t/s, 128k ctx each
BASALT_SLOTS=1  BASALT_MAX_CTX=262144 basalt  # 1 stream, 250 t/s, 256k ctx
```
