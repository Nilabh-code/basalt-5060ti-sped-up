"""A/B driver: fixed-work load test per config, two samples each, JSON + table."""
import json, os, statistics, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sweep as sw
import bench_load

RES = os.path.join(HERE, "results")


def main(names, ctx=12000, n=10, samples=2):
    rows = []
    for name in names:
        over = sw.CONFIGS[name]
        out = {"config": name, "overrides": over, "samples": []}
        for s in range(samples):
            p, log = sw.start(name + (f"-s{s}" if samples > 1 else ""), over)
            if not sw.wait_ready(log, p):
                print(f"=== {name}: START FAILED ===\n{open(log, errors='replace').read()[-600:]}")
                sw.stop(p)
                out["failed"] = True
                break
            time.sleep(2)
            meta = sw.engine_metrics()
            row = bench_load.run(name, ctx=ctx, n=n)
            row["engine"] = meta
            out["samples"].append(row)
            sw.stop(p)
        if out["samples"]:
            out["tok_s"] = statistics.median([s["tok_s_overall"] for s in out["samples"]])
            out["tok_s_all"] = [round(s["tok_s_overall"], 1) for s in out["samples"]]
            out["expert_slots"] = out["samples"][0]["engine"].get("expert_slots")
            out["vram_free"] = out["samples"][0]["engine"].get("vram_free_mib")
        rows.append(out)
        with open(os.path.join(RES, "load-ab.json"), "w") as f:
            json.dump(rows, f, indent=1)

    print("\n| config | experts VRAM | vram free | tok/s (median) | samples |")
    print("|---|---:|---:|---:|---|")
    for r in rows:
        if r.get("failed"):
            print(f"| `{r['config']}` | start failed | | | |")
            continue
        print(f"| `{r['config']}` | {r['expert_slots']} | {r['vram_free']} | "
              f"**{r['tok_s']:.1f}** | {r['tok_s_all']} |")


if __name__ == "__main__":
    main(sys.argv[1].split(",") if len(sys.argv) > 1 else ["base"],
         samples=int(sys.argv[2]) if len(sys.argv) > 2 else 2)
