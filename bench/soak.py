"""Soak: mixed long-context load for N minutes, counting failures and restarts."""
import os, random, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import basalt_client as bc
import stress_long as sl

LOG = "/home/nilabh/basalt-5060ti-sped-up/run/rhyolite.log"


def restarts():
    try:
        txt = open(LOG, errors="replace").read()
    except OSError:
        return -1
    return txt.count("restarting it") + txt.count("engine running again")


def main(minutes=15, seed=0):
    t_end = time.time() + minutes * 60
    rnd = random.Random(seed)
    i = fails = 0
    r0 = restarts()
    while time.time() < t_end:
        i += 1
        ctx = rnd.choice([12000, 20000, 28000, 36000, 44000, 52000])
        p = sl.long_prompt(ctx, 900 + i)
        t0 = time.time()
        try:
            r = bc.chat([{"role": "user", "content": p}], max_tokens=rnd.choice([256, 400, 600]),
                        temperature=0.0, tools=sl.TOOLS)
            ok = bool((r["text"] or "") or r.get("tool_calls"))
            print(f"[{i}] ctx~{ctx} {'ok' if ok else 'EMPTY'} {r['generated']}tok "
                  f"{r['decode_tok_s'] or 0:.0f}t/s {time.time()-t0:.1f}s", flush=True)
            fails += 0 if ok else 1
        except Exception as e:
            print(f"[{i}] ctx~{ctx} FAIL {type(e).__name__} {str(e)[:110]}", flush=True)
            fails += 1
    print(f"SOAK: {i} requests, {fails} failures, engine restarts {restarts()-r0}")
    return fails


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 15)
