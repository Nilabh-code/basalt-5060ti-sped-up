"""A/B driver for the counting/reasoning/coding task mix (peak-TPS comparison)."""
import json, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sweep as sw
import bench_tasks

RES = os.path.join(HERE, "results")


def main(names, repeats=1):
    rows = []
    for name in names:
        p, log = sw.start(name, sw.CONFIGS[name])
        if not sw.wait_ready(log, p):
            print(f"=== {name}: START FAILED ===")
            sw.stop(p)
            rows.append({"config": name, "failed": True})
            continue
        time.sleep(2)
        r = bench_tasks.main(name, repeats)
        r["config"] = name
        r["overrides"] = sw.CONFIGS[name]
        r["engine"] = sw.engine_metrics()
        rows.append(r)
        sw.stop(p)
        with open(os.path.join(RES, "tasks-ab.json"), "w") as f:
            json.dump(rows, f, indent=1)

    print("\n| config | counting | reasoning | coding |")
    print("|---|---:|---:|---:|")
    for r in rows:
        if r.get("failed"):
            print(f"| `{r['config']}` | fail | | |")
            continue
        d = {x["task"]: x for x in r["rows"]}
        print(f"| `{r['config']}` | {d['counting']['engine_tok_s']:.0f} "
              f"({d['counting']['acc']}) | {d['reasoning']['engine_tok_s']:.0f} "
              f"({d['reasoning']['acc']}) | {d['coding']['engine_tok_s']:.0f} "
              f"({d['coding']['acc']}) |")


if __name__ == "__main__":
    main(sys.argv[1].split(",") if len(sys.argv) > 1 else ["base"],
         int(sys.argv[2]) if len(sys.argv) > 2 else 1)
