"""Slots/max-context trade-off sweep: expert slots in VRAM, single-stream and aggregate speed."""
import json, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(HERE)
import basalt_client as bc
import concurrency

RES = os.path.join(HERE, "results")
COMBOS = [(1, 262144), (4, 131072), (6, 65536), (10, 32768), (10, 262144)]


def metrics():
    return bc.get("/metrics")["engine"]


def start(slots, ctx):
    env = dict(os.environ, BASALT_SLOTS=str(slots), BASALT_MAX_CTX=str(ctx))
    subprocess.run([os.path.join(ROOT, "basalt.sh"), "stop"], env=env, capture_output=True)
    time.sleep(2)
    p = subprocess.run([os.path.join(ROOT, "basalt.sh"), "start"], env=env,
                       capture_output=True, text=True, timeout=300)
    ok = "ready:" in p.stdout
    line = [l for l in p.stdout.splitlines() if "slots" in l and "up to" in l]
    return ok, (line[0].strip() if line else "")


def main():
    rows = []
    for slots, ctx in COMBOS:
        print(f"\n=== slots={slots} ctx={ctx}", flush=True)
        ok, line = start(slots, ctx)
        if not ok:
            print("  start failed")
            rows.append({"slots": slots, "ctx": ctx, "failed": True})
            continue
        time.sleep(3)
        print("  " + line)
        for _ in range(2):
            bc.chat([{"role": "user", "content": "Write a short paragraph about caches."}],
                    max_tokens=200, temperature=0)
        m = metrics()
        single = concurrency.run(1)
        agg = concurrency.run(min(slots, 10))
        rows.append({"slots": slots, "ctx": ctx, "expert_slots": m.get("expert_slots"),
                     "vram_free": m.get("vram_free_mib"),
                     "single_tok_s": single["per_request_tok_s"],
                     "agg_10_tok_s": agg["aggregate_tok_s"], "start": line})
        with open(os.path.join(RES, "slots-sweep.json"), "w") as f:
            json.dump(rows, f, indent=1)

    print("\n| slots | max ctx | experts in VRAM | single stream | aggregate (n=slots) |")
    print("|---:|---:|---:|---:|---:|")
    for r in rows:
        if r.get("failed"):
            print(f"| {r['slots']} | {r['ctx']} | start failed | | |")
            continue
        print(f"| {r['slots']} | {r['ctx']} | {r['expert_slots']} | {r['single_tok_s']:.0f} t/s "
              f"| {r['agg_10_tok_s']:.0f} t/s |")


if __name__ == "__main__":
    main()
