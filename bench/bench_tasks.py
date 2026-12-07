"""Task-mix bench: counting / reasoning / coding, the three shapes a peak TPS claim uses.

Reports engine tok/s from the request's own timings (same figure the engine's
`done tg=` line prints) plus draft acceptance, so two configs can be compared on
draft length rather than on wall-clock noise.
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import basalt_client as bc

TASKS = [
    ("counting", "Count from 1 to 400, one number per line, no other text.", 400),
    ("reasoning", "A train leaves at 14:20 travelling 92 km/h for 47 minutes, then 6 minutes "
                  "late it continues at 78 km/h for 1h13m. Work out the total distance travelled, "
                  "step by step.", 400),
    ("coding", "Write a complete Python implementation of a binary min-heap with push, pop, "
               "peek and heapify, with type hints.", 400),
]


def main(label="run", repeats=1):
    rows = []
    for name, prompt, gen in TASKS:
        best, acc, gens = 0, None, None
        for _ in range(repeats):
            r = bc.chat([{"role": "user", "content": prompt}], max_tokens=gen, temperature=0.0)
            t = r["timings"] or {}
            rate = t.get("predicted_per_second") or 0
            best = max(best, rate)
            acc = f"{t.get('draft_n_accepted')}/{t.get('draft_n')}"
            gens = r["generated"]
        rows.append({"task": name, "engine_tok_s": best, "acc": acc, "gen": gens})
        print(f"  {label:<16} {name:<10} engine={best:7.1f} t/s  acc={acc}", flush=True)
    return {"bench": "tasks", "label": label, "rows": rows}


if __name__ == "__main__":
    label = sys.argv[1] if len(sys.argv) > 1 else "run"
    res = main(label)
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    with open(os.path.join(HERE, "results", f"tasks-{label}.json"), "w") as f:
        json.dump(res, f, indent=1)
