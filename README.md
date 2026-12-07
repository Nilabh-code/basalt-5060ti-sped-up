# basalt-5060ti-sped-up

Tuning, benchmarking and launcher kit for **Basalt 0.7.1 + Qwen4-35B-A3B (NVFP4)** on a
single **RTX 5060 Ti 16 GB** (Blackwell, sm_120) with 30 GB of system RAM.

Basalt is a Blackwell-only engine (github.com/jesdga95/basalt, MIT); the model is a 35B
MoE (A3B) packed as NVFP4, ~20 GiB resident, of which the card holds only part of the
routed experts and the rest live in RAM. Everything here is about the gap between the
stock launch and what this specific card can actually do.

## What is in this repo

| Path | What it is |
|---|---|
| `basalt-tuned.sh` | One-file launcher with the tuned flag set (`start [official\|uncensored]`, `stop`, `status`, `logs`) |
| `bench/basalt_client.py` | Stdlib OpenAI-compatible client (streaming, TTFT, timings, tool calls) |
| `bench/bench_throughput.py` | Prefill + decode sweep over context sizes |
| `bench/bench_coding.py` | 16 self-verifying coding tasks, tests executed in a subprocess |
| `bench/bench_longhorizon.py` | 36-turn fact recall, agentic tool-loop task, needle-in-haystack at 26k/77k tokens |
| `bench/sweep.py` | Restarts the engine per flag set, measures, writes JSON |
| `bench/report.py` | Renders `docs/RESULTS.md` |
| `docs/RESULTS.md` | Every measured number, baseline vs tuned |
| `docs/TUNING.md` | Why each flag, and what the card's actual bottleneck is |

## Quick start

```sh
./basalt-tuned.sh start uncensored      # serve on 127.0.0.1:8080
./basalt-tuned.sh status
cd bench && python3 bench_throughput.py myrun
```

The launcher expects the engine at `~/basalt/engine` and the packs at `~/basalt/models`
(edit `BASE` at the top if yours differ). It does not need sudo, a CUDA toolkit, or any
Python package beyond the standard library for the bench scripts.

## Headline numbers

See `docs/RESULTS.md` for every table and `docs/RHYOLITE.md` for the fork work.
Short version, same machine, same pack, greedy:

| | stock Basalt 0.7.1 | Rhyolite + GPU OC (now running) |
|---|---:|---:|
| counting, 400 tok | 258 t/s | **378 t/s** (+47%) |
| reasoning, 400 tok | 223 t/s | **290 t/s** (+30%) |
| coding, 400 tok | 187 t/s | **258 t/s** (+38%) |
| long prose, 1,600 tok | - | **195 t/s** |
| coding suite (16 tasks) | 15/16 | 15/16 |
| long-horizon composite | 100% | 100% |
| D2D bandwidth | 351 GB/s | **457 GB/s** |
| experts in VRAM | 5,248 / 10,240 | **5,998 / 10,240** |

Flag tuning alone on the stock engine is worth ~5% - everything else above comes from
rebuilding on the `Nesbesss/rhyolite` fork (its `--exp` kernel toggles), which
`build-rhyolite.sh` does here with **no root and no system CUDA toolkit**. The other
~2x visible in that project's headline is a GPU overclock, which needs one `sudo`
command (see `docs/RHYOLITE.md`).

## Reproduce

```sh
# full baseline on the currently installed engine
cd bench
python3 bench_throughput.py baseline && python3 bench_coding.py baseline && python3 bench_longhorizon.py baseline

# flag sweep (restarts the engine per config; needs port 8080 free)
python3 sweep.py base,kv-nvfp4,res11

# render the tables
python3 report.py
```

Results land in `bench/results/*.json`, one file per run, plus `bench/results/logs/`
with the engine log of each swept config (so a start failure is diagnosable).

## Notes

- The engine binary is a prebuilt release; the reproducible wins here are KV format,
  expert placement/adaptation cadence, RAM budget, speculation and prefill division,
  plus the launcher. No CUDA rebuild is attempted (no toolkit on the host).
- Both packs (`official`, `uncensored`) are supported by the launcher; they can never
  run at the same time on a 16 GB card.
