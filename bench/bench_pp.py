"""Prefill bench: cold prompt reads of fresh text (no prompt-cache reuse)."""
import json, os, random, statistics, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import basalt_client as bc

WORDS = ("router expert cache tensor kernel pipeline latency throughput quantize vector "
         "matrix attention token window shard buffer stream offset scale gradient sample "
         "decode prefill adaptive placement resident fabric").split()


def read_once(n_tokens, seed, gen=32):
    rnd = random.Random(seed)
    body = " ".join(rnd.choice(WORDS) for _ in range(int(n_tokens * 0.75)))
    r = bc.chat([{"role": "user", "content": "Summarise:\n\n" + body}], max_tokens=gen, temperature=0.0)
    t, u = r["timings"] or {}, r["usage"] or {}
    new = (u.get("prompt_tokens") or 0) - (t.get("cache_n") or 0)
    return new, (t.get("prompt_ms") or 0) / 1000.0, r["ttft_s"]


def main(label="run", sizes=(16000, 64000), reps=2):
    rows = []
    for n in sizes:
        vals = []
        for k in range(reps):
            tok, secs, ttft = read_once(n, seed=100 + n + k * 7)
            if secs > 0.5 and tok > 500:      # skip fully-cached reads
                vals.append(tok / secs)
        med = statistics.median(vals) if vals else None
        rows.append({"ctx": n, "pp_tok_s": med, "samples": [round(v) for v in vals]})
        print(f"  {label:<16} ctx~{n:<6} pp={med or 0:7.0f} t/s  {[round(v) for v in vals]}", flush=True)
    return {"bench": "pp", "label": label, "rows": rows}


if __name__ == "__main__":
    label = sys.argv[1] if len(sys.argv) > 1 else "run"
    res = main(label)
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    with open(os.path.join(HERE, "results", f"pp-{label}.json"), "w") as f:
        json.dump(res, f, indent=1)
