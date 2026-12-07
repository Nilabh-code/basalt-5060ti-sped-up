# Basalt on the RTX 5060 Ti 16 GB - measured results

All numbers from `bench/` on the same machine: RTX 5060 Ti 16 GB, i5-13400F, 30 GB RAM,
Ubuntu 26.04, Basalt 0.7.1, Qwen4-35B-A3B NVFP4 (uncensored repack) at ctx 262144.

## Flag sweep (tg = decode tok/s, pp = prefill tok/s)

| config | experts in VRAM | VRAM free MiB | tg @1k | tg @16k | pp @16k | coding (2) |
|---|---:|---:|---:|---:|---:|---:|
| `base` | 5342 | 1676 | 151 | 146 | 5530 | 2/2 |
| `base2` | 5345 | 1857 | 151 | 150 | 5629 | 2/2 |
| `res10` | 5198 | 2092 | 171 | 158 | 5965 | 2/2 |
| `res10vr1000` | 5917 | 869 | 151 | 164 | 5366 | 1/2 |
| `ctx131` | 5288 | 1802 | 169 | 154 | 5737 | 1/2 |
| `swap256` | 5247 | 1816 | 170 | 144 | 5773 | 2/2 |
| `suffix8` | 5262 | 1873 | 158 | 145 | 5473 | 1/2 |
| `rts3` | 5266 | 1919 | 157 | 158 | 5395 | 2/2 |

## Fixed-work load test (10 x 256 tokens at ~12k context)

Same prompt, same token count, one wall-clock number per sample.

| config | experts in VRAM | VRAM free MiB | tok/s (median of 2) | samples | vs base |
|---|---:|---:|---:|---|---:|
| `base` | 5283 | 1849 | **151.1** | [148.9, 153.4] | +0% |
| `vr1000` | 5895 | 803 | **152.7** | [149.9, 155.4] | +1% |
| `res10` | 5317 | 1871 | **154.4** | [152.2, 156.7] | +2% |
| `res10vr1000` | 5855 | 873 | **157.3** | [159.5, 155.1] | +4% |
| `ctx131` | 5355 | 1873 | **154.9** | [158.9, 150.9] | +3% |
| `rts3` | 5343 | 1797 | **158.3** | [155.7, 160.8] | +5% |
| `drafter-mtp` | 5218 | 1996 | **138.9** | [133.6, 144.3] | -8% |
| `dflash-spec16` | 5119 | 1946 | **149.3** | [150.5, 148.1] | -1% |
| `combo2` | 5690 | 908 | **155.3** | [155.3] | +3% |
| `combo-spec12` | 5698 | 1103 | **154.3** | [154.3] | +2% |
| `combo-res11` | 5800 | 904 | **147.2** | [147.2] | -3% |
| `combo-suf8-spec16` | 5763 | 865 | **149.9** | [149.9] | -1% |

## Throughput - baseline config

| ctx (target) | prompt tokens | prefill tok/s | TTFT s | decode tok/s | gen tokens |
|---:|---:|---:|---:|---:|---:|
| 256 | 254 | 758 | 0.35 | 131.0 | 192 |
| 4096 | 3357 | 2841 | 1.19 | 148.3 | 192 |
| 16384 | 13271 | 5764 | 2.33 | 149.8 | 192 |
| 65536 | 52857 | 3829 | 13.90 | 131.5 | 192 |

## Coding - baseline config

15/16 tasks pass (94%), avg 237.2 tok/s. Failing: lru

## Long-horizon - baseline config

| test | result |
|---|---|
| 14-turn fact recall | 100% (6/6 facts) |
| agentic tool-loop task | 100% (tests pass, 7 tool calls) |
| needle @32000 (25809 tok) | hit |
| needle @96000 (77273 tok) | hit |

Composite: **100%**

