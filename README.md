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

See `docs/RESULTS.md` for the full tables (throughput by context size, coding pass rate,
long-horizon composite, per-config sweep). Summary:

<!-- HEADLINE -->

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
