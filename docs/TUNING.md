# Tuning notes - Qwen4-35B-A3B NVFP4 on one RTX 5060 Ti 16 GB

Measured numbers live in [RESULTS.md](RESULTS.md). This file is the reasoning: what the
card's bottleneck actually is, which flags move it, and which ones do nothing here.

## The shape of the problem

The pack is ~34 GB on disk / ~20 GiB resident. The card is 16 GB minus ~1 GB for the
desktop. So the engine keeps a **subset of the routed experts in VRAM** and the rest in
pinned RAM (`expert_slots` / `expert_total` in `/metrics`; typically ~5,300 / 10,240
here, i.e. about half).

Decode therefore costs, per token, the routed experts that are *not* in VRAM: they are
copied over PCIe every step (or read from the RAM copy). The engine's `pcie=` figure in
the `done` line is exactly that share - 30-40% on this box. **Everything about decode
speed on a 16 GB card is that number.**

Practical consequences:

1. Anything that puts more experts in VRAM, or makes routing hit the resident ones more
   often, speeds up decode. KV cache size competes for that same VRAM.
2. Anything that reduces bytes moved per expert step helps proportionally.
3. Prefill is a different regime (CPU workers + prompt chunking) and is tuned separately.

## Flags that matter here

| Flag | Why | Measured effect |
|---|---|---|
| `--resident-budget-gib` | Size of the RAM resident copy. Every expert held in RAM is one that does not need an SSD/mmap fault. | Largest single knob, see RESULTS. 9 -> 11 GiB pushes some configs well past 170 tok/s at 16k context |
| `--vram-reserve-mib` | VRAM the engine keeps free for the desktop. Lower = more expert slots in VRAM. | Dropping 2000 -> 1000 raises `expert_slots` by ~600 (+11%) |
| `--kv int8` | Halves KV VRAM vs fp16 with no measurable quality loss | Keep. fp16 costs slots for nothing |
| `--kv nvfp4` / `q4_0` / `k8v5` | Smaller KV still | **No win measured** on this pack: the KV pool is elastic and does not free expert slots at start, while prefill gets slower |
| `--max-context` | The KV pool is sized for the full context at start | 262144 costs VRAM that would otherwise hold experts; halving it is a real trade if you never pass 128k |
| `--adapt-every N` | Adaptive tier re-placement cadence | 8 is the sweet spot; 4 re-places too often, 16+ lags topic changes |
| `--adapt-swaps` | Experts moved per round | Bigger rounds (256) catch a topic change faster at the cost of PCIe bursts |
| `--spec` / `--drafter` | MTP vs DFlash 2 drafters | Default 8 with `dflash2` on one card; both are lossless |
| `--suffix-draft N` | Prompt-lookup drafting, very effective on code editing | Free for code-heavy work, off for prose |
| `--pool-workers`, `--prefill-cpu-share` | How prefill splits between CPU and GPU | Prefill only; pgfrom probe suggestions |
| `--checkpoint-pool-mib`, `--conversation-cache-mib` | Pinned RAM that the experts cannot use | Trim if RAM is tight |
| `--grammar` | Holds tool calls / JSON to a schema inside the engine | On for agents (correctness), off for plain chat is slightly faster |

## Measurement protocol (why the bench looks like this)

Decode speed **ramps during a request** while the adaptive tier learns, and a fresh
engine starts cold, so single-shot numbers swing 10-20%:

* read a prompt cold once -> that is the prefill number (`pp`);
* then decode 3 x 256 tokens on the same conversation -> median is the `tg` number;
* record `hit=` and `pcie=` from the engine's own `done` line next to it;
* restart cost is ~25 s and the seed profile is re-copied per config, so every config in
  a sweep starts from the same placement.

Anything below ~8% between two configs is inside the noise floor measured by running
`base` twice in the same sweep.

## What is NOT available without a rebuild

The engine binary is a prebuilt release; the CUDA kernels (NVFP4 MMA, MMQ, the MoE
gather/scatter, the drafter verify window) are inside it. A source rebuild with
`-DBASALT_MODELS=qwen4exp` and `CMAKE_CUDA_ARCHITECTURES=120a` is possible on a machine
with a CUDA toolkit (none on this host, and no sudo to install one). The flags above are
the supported way to change what the kernels do; they cover placement, precision, and
speculation, which is where this card's speed is.

## Long-horizon / coding behaviour

The pack holds up: 36-turn fact recall, an agentic tool loop over a real file workspace,
and needle retrieval at 26k and 77k tokens are the guard rails used to make sure a speed
setting did not buy throughput with quality. `--route-tail-skip` and
`--relaxed-drafting` are the only flags in the sweep that **change output**, and both are
checked against the same tasks before they are recommended.
