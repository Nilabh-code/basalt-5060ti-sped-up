"""Final validation pass: throughput + coding + long-horizon for one running engine.

Usage: python3 final.py <label>     # label = baseline | tuned
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bench_coding, bench_longhorizon, bench_throughput

RES = os.path.join(HERE, "results")


def save(name, obj):
    with open(os.path.join(RES, name), "w") as f:
        json.dump(obj, f, indent=1)


def main(label):
    print(f"--- throughput ({label})", flush=True)
    thr = bench_throughput.main(label, sizes=(256, 4096, 16384, 65536), gen=256, reps=3)
    save(f"throughput-{label}.json", thr)

    print(f"--- coding ({label})", flush=True)
    cod = bench_coding.main(label)
    save(f"coding-{label}.json", cod)

    print(f"--- long-horizon ({label})", flush=True)
    lh = bench_longhorizon.main(label)
    save(f"longhorizon-{label}.json", lh)
    print(f"done: {label}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "run")
