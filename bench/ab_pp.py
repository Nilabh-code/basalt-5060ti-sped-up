"""A/B driver for prefill: restart per config, read fresh prompts, report pp."""
import json, os, statistics, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sweep as sw
import bench_pp

RES = os.path.join(HERE, "results")


def main(names, sizes=(16000, 64000), reps=2):
    rows = []
    for name in names:
        over = sw.CONFIGS[name]
        p, log = sw.start(name, over)
        if not sw.wait_ready(log, p):
            print(f"=== {name}: START FAILED ===")
            sw.stop(p)
            rows.append({"config": name, "failed": True})
            continue
        time.sleep(2)
        r = bench_pp.main(name, sizes, reps)
        r["config"] = name
        r["overrides"] = over
        r["engine"] = sw.engine_metrics()
        rows.append(r)
        sw.stop(p)
        with open(os.path.join(RES, "pp-ab.json"), "w") as f:
            json.dump(rows, f, indent=1)

    print("\n| config | pp @16k | pp @64k |")
    print("|---|---:|---:|")
    for r in rows:
        if r.get("failed"):
            print(f"| `{r['config']}` | start failed | |")
            continue
        d = {x["ctx"]: x["pp_tok_s"] for x in r["rows"]}
        print(f"| `{r['config']}` | {d.get(16000) or 0:.0f} | {d.get(64000) or 0:.0f} |")


if __name__ == "__main__":
    main(sys.argv[1].split(",") if len(sys.argv) > 1 else ["base"])
