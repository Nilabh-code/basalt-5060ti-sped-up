"""Concurrency bench: N simultaneous requests, aggregate and per-request tok/s."""
import json, os, statistics, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import basalt_client as bc

PROMPT = ("Write a Python module that implements a bounded work queue with retries and "
          "backoff, then explain the design decisions.")


def one(results, idx, gen):
    t0 = time.time()
    try:
        r = bc.chat([{"role": "user", "content": PROMPT}], max_tokens=gen, temperature=0.0)
        results[idx] = {"ok": True, "gen": r["generated"], "wall": time.time() - t0,
                        "tok_s": r["decode_tok_s"], "ttft": r["ttft_s"]}
    except Exception as e:
        results[idx] = {"ok": False, "err": f"{type(e).__name__}: {str(e)[:80]}",
                        "wall": time.time() - t0}


def run(n, gen=256):
    results = [None] * n
    threads = [threading.Thread(target=one, args=(results, i, gen)) for i in range(n)]
    t0 = time.time()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    wall = time.time() - t0
    ok = [r for r in results if r and r["ok"]]
    tokens = sum(r["gen"] for r in ok)
    out = {
        "concurrency": n, "wall_s": round(wall, 1), "ok": len(ok), "failed": n - len(ok),
        "tokens": tokens,
        "aggregate_tok_s": round(tokens / wall, 1) if wall else 0,
        "per_request_tok_s": round(statistics.median([r["tok_s"] for r in ok if r["tok_s"]]), 1) if ok else 0,
        "per_request_wall_s": round(statistics.median([r["wall"] for r in ok]), 1) if ok else None,
        "errors": [r["err"] for r in results if r and not r["ok"]],
    }
    print(f"  n={n:<3} wall={out['wall_s']:6.1f}s  aggregate={out['aggregate_tok_s']:6.1f} tok/s  "
          f"per-req={out['per_request_tok_s']:5.1f} tok/s  ok={out['ok']}/{n}", flush=True)
    return out


if __name__ == "__main__":
    ns = [int(x) for x in (sys.argv[1] if len(sys.argv) > 1 else "1,4,10").split(",")]
    rows = [run(n) for n in ns]
    with open(os.path.join(HERE, "results", "concurrency.json"), "w") as f:
        json.dump(rows, f, indent=1)
