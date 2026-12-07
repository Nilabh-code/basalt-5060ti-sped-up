"""Fixed-work load test: N identical generations, reported as one wall-clock number.

This is the metric that survives the adaptive tier's ramp: every config runs the
same prompt and the same number of decode tokens, so total wall time is directly
comparable and repeats within a couple of percent.
"""
import json, os, random, statistics, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import basalt_client as bc

HERE = os.path.dirname(os.path.abspath(__file__))
WORDS = ("router expert cache tensor kernel pipeline latency throughput quantize vector "
         "matrix attention token window shard buffer stream offset scale gradient sample "
         "decode prefill adaptive placement resident fabric").split()


def prompt_for(n_tokens, seed=11):
    rnd = random.Random(seed)
    body = " ".join(rnd.choice(WORDS) for _ in range(int(n_tokens * 0.75)))
    return ("Read the following notes, then write a detailed summary of the operational "
            "risks they describe, one bullet per risk.\n\n" + body + "\n\nSummary:")


def run(label, ctx=12000, n=10, gen=256, logpath=None):
    prompt = prompt_for(ctx)
    # one cold read: warms the prompt, the expert placement and the adaptive tier
    bc.chat([{"role": "user", "content": prompt}], max_tokens=64, temperature=0.0)
    times, toks, rates = [], [], []
    t0 = time.time()
    for _ in range(n):
        r = bc.chat([{"role": "user", "content": prompt}], max_tokens=gen, temperature=0.0)
        times.append(r["wall_s"])
        toks.append(r["generated"])
        rates.append(r["decode_tok_s"])
    total = time.time() - t0
    out = {
        "bench": "load", "label": label, "ctx_target": ctx, "requests": n,
        "total_tokens": sum(toks), "wall_s": total,
        "tok_s_overall": sum(toks) / total,
        "tok_s_median": statistics.median([x for x in rates if x]),
        "per_request_s": times,
        "per_request_tok_s": rates,
    }
    print(f"  {label:<18} {sum(toks)} tok in {total:6.1f}s = {out['tok_s_overall']:6.1f} tok/s "
          f"(median req {out['tok_s_median']:.0f})", flush=True)
    return out


if __name__ == "__main__":
    label = sys.argv[1] if len(sys.argv) > 1 else "run"
    ctx = int(sys.argv[2]) if len(sys.argv) > 2 else 12000
    res = run(label, ctx)
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    with open(os.path.join(HERE, "results", f"load-{label}.json"), "w") as f:
        json.dump(res, f, indent=1)
