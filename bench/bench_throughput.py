"""Throughput bench: prefill (pp) and decode (tg) at several context sizes.

Protocol (matters, this card's decode swings 10-20% run to run):
  * the prompt is read cold once (32-token reply) -> that is the pp number
  * then `reps` decode windows of `gen` tokens on the same conversation ->
    median is the tg number
  * hit= / pcie= from the engine's last `done` line are recorded next to it
"""
import json, os, random, re, statistics, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import basalt_client as bc

HERE = os.path.dirname(os.path.abspath(__file__))

WORDS = ("router expert cache tensor kernel pipeline latency throughput quantize "
         "vector matrix attention token window shard buffer stream offset scale "
         "gradient sample decode prefill adaptive placement resident fabric").split()


def filler(n_tokens, seed=7):
    rnd = random.Random(seed)
    return " ".join(rnd.choice(WORDS) for _ in range(int(n_tokens * 0.75)))


def _one(prompt, gen):
    r = bc.chat([{"role": "user", "content": prompt}], max_tokens=gen, temperature=0.0)
    t, u = r["timings"] or {}, r["usage"] or {}
    pp_ms = t.get("prompt_ms") or 0
    pp_tok = u.get("prompt_tokens") or 0
    cache_n = t.get("cache_n") or 0
    return {
        "prompt_tokens": pp_tok,
        "new_tokens": pp_tok - cache_n,
        "pp_tok_s": (pp_tok / (pp_ms / 1000)) if pp_ms else None,
        "ttft_s": r["ttft_s"],
        "gen_tokens": u.get("completion_tokens"),
        "tg_tok_s": r["decode_tok_s"],
    }


def last_done(logpath):
    try:
        txt = open(logpath, errors="replace").read()[-4000:]
    except OSError:
        return {}
    m = [l for l in txt.splitlines() if " done " in l]
    if not m:
        return {}
    line = m[-1]
    out = {}
    for k in ("hit", "pcie", "acc", "dl", "end"):
        g = re.search(k + r"=([0-9.]+%?)", line)
        if g:
            out[k] = g.group(1)
    return out


def measure(label, ctx_tokens, gen=256, reps=3, logpath=None):
    prompt = ("Read the following technical notes, then answer the question at the end.\n\n"
              + filler(ctx_tokens)
              + "\n\nQuestion: In two sentences, describe what the notes are about.")
    cold = _one(prompt, 32)
    ts = [_one(prompt, gen) for _ in range(reps)]
    tgs = [x["tg_tok_s"] for x in ts if x["tg_tok_s"]]
    row = {
        "label": label, "ctx_target": ctx_tokens,
        "prompt_tokens": cold["prompt_tokens"],
        "pp_tok_s": cold["pp_tok_s"], "ttft_cold_s": cold["ttft_s"],
        "tg_tok_s": statistics.median(tgs) if tgs else None,
        "tg_all": [round(t, 1) for t in tgs],
        "tg_min": min(tgs) if tgs else None, "tg_max": max(tgs) if tgs else None,
        "engine": last_done(logpath) if logpath else {},
    }
    print(f"  ctx~{ctx_tokens:<6} prompt={row['prompt_tokens']:<6} pp={row['pp_tok_s'] or 0:>7.0f}t/s  "
          f"tg_med={row['tg_tok_s'] or 0:>6.1f}t/s  [{', '.join(f'{t:.0f}' for t in row['tg_all'])}]  "
          f"hit={row['engine'].get('hit','?')} pcie={row['engine'].get('pcie','?')}", flush=True)
    return row


def main(label="run", sizes=(4096, 16384), gen=256, reps=3, logpath=None):
    return {"bench": "throughput", "label": label,
            "rows": [measure(label, n, gen, reps, logpath) for n in sizes]}


if __name__ == "__main__":
    label = sys.argv[1] if len(sys.argv) > 1 else "run"
    sizes = [int(x) for x in sys.argv[2].split(",")] if len(sys.argv) > 2 else (256, 4096, 16384, 65536)
    res = main(label, sizes)
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    with open(os.path.join(HERE, "results", f"throughput-{label}.json"), "w") as f:
        json.dump(res, f, indent=1)
