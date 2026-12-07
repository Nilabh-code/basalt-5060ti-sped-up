"""Does reserving 10 slots cost speed when only one stream is active?

For each (slots, max_ctx): start, warm 3 requests, report expert slots in VRAM,
single-stream decode, and whether a second simultaneous request queues.
"""
import json, os, subprocess, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(HERE)
import basalt_client as bc

RES = os.path.join(HERE, "results")
COMBOS = [(1, 262144), (10, 262144), (10, 65536), (10, 32768), (10, 16384)]
PROMPT = ("Write a Python module implementing a bounded work queue with retries, "
          "backoff and graceful shutdown, then explain the design.")


def metrics():
    e = bc.get("/metrics")["engine"]
    return e.get("expert_slots"), e.get("vram_free_mib"), e.get("kv")


def start(slots, ctx):
    env = dict(os.environ, BASALT_SLOTS=str(slots), BASALT_MAX_CTX=str(ctx))
    subprocess.run([os.path.join(ROOT, "basalt.sh"), "stop"], env=env, capture_output=True)
    time.sleep(2)
    p = subprocess.run([os.path.join(ROOT, "basalt.sh"), "start"], env=env,
                       capture_output=True, text=True, timeout=300)
    return "ready:" in p.stdout


def single(gen=256):
    r = bc.chat([{"role": "user", "content": PROMPT}], max_tokens=gen, temperature=0.0)
    return r["decode_tok_s"], r["generated"], r["wall_s"]


def overlap():
    """Second request while the first is decoding: does it start immediately?"""
    out = {}

    def bg():
        t0 = time.time()
        r = bc.chat([{"role": "user", "content": PROMPT}], max_tokens=256, temperature=0.0)
        out["bg_ttft"] = r["ttft_s"]
        out["bg_wall"] = time.time() - t0

    th = threading.Thread(target=bg)
    th.start()
    time.sleep(0.8)
    r = bc.chat([{"role": "user", "content": "Say OK."}], max_tokens=16, temperature=0.0)
    out["fg_ttft"] = r["ttft_s"]
    th.join()
    return out


def main():
    rows = []
    for slots, ctx in COMBOS:
        print(f"\n=== slots={slots} ctx={ctx}", flush=True)
        if not start(slots, ctx):
            rows.append({"slots": slots, "ctx": ctx, "failed": True})
            continue
        time.sleep(3)
        for _ in range(3):
            bc.chat([{"role": "user", "content": PROMPT}], max_tokens=200, temperature=0.0)
        ex, free, kv = metrics()
        ts, gen, wall = single()
        ov = overlap()
        row = {"slots": slots, "ctx": ctx, "experts": ex, "vram_free": free,
               "single_tok_s": round(ts or 0, 1),
               "bg_ttft_when_busy": round(ov.get("bg_ttft") or 0, 2),
               "fg_ttft": round(ov.get("fg_ttft") or 0, 3)}
        rows.append(row)
        print("  ", row, flush=True)
        with open(os.path.join(RES, "slots-idle-cost.json"), "w") as f:
            json.dump(rows, f, indent=1)

    print("\n| slots | max ctx | experts in VRAM | single stream | 2nd request TTFT |")
    print("|---:|---:|---:|---:|---:|")
    for r in rows:
        if r.get("failed"):
            print(f"| {r['slots']} | {r['ctx']} | failed | | |")
            continue
        print(f"| {r['slots']} | {r['ctx']} | {r['experts']} | {r['single_tok_s']:.0f} t/s "
              f"| {r['bg_ttft_when_busy']:.2f}s (fg {r['fg_ttft']:.2f}s) |")


if __name__ == "__main__":
    main()
