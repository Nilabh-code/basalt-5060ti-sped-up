"""Config sweep driver: restart the engine per config, measure, save JSON.

Usage: python3 sweep.py <config-name>[,<config-name>...] [--full]
"""
import json, os, shutil, signal, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BASE = os.path.dirname(ROOT)                 # /home/nilabh
ENGINE = os.path.join(BASE, "basalt", "engine")
PACK = os.path.join(BASE, "basalt", "models", "Qwen4-35B-A3B-NVFP4-Basalt-Uncensored.basalt")
PROFILES = os.path.join(BASE, "basalt", "profiles")
LOGDIR = os.path.join(HERE, "results", "logs")
RES = os.path.join(HERE, "results")
CU13 = os.path.join(ENGINE, ".venv/lib/python3.12/site-packages/nvidia/cu13/lib")

COMMON = [
    "--host", "127.0.0.1", "--port", "8080",
    "--max-context", "262144", "--kv", "int8", "--max-running", "1",
    "--vision", "dynamic",
    "--vram-reserve-mib", "2000", "--ram-reserve-mib", "2048",
    "--checkpoint-pool-mib", "512",
    "--pool-workers", "8", "--prefill-cpu-share", "0.45",
    "--adapt-every", "8",
    "--conversation-cache-mib", "1024", "--prompt-cache-root", "1024",
    "--resident-budget-gib", "9",
]

# name -> list of (flag, value) overrides; value None means "drop the flag pair"
CONFIGS = {
    "base":        {},
    "kv-nvfp4":    {"--kv": "nvfp4"},
    "kv-k8v5":     {"--kv": "k8v5"},
    "kv-q4_0":     {"--kv": "q4_0"},
    "kv-nvfp4-vr1000": {"--kv": "nvfp4", "--vram-reserve-mib": "1000"},
    "vr1000":      {"--vram-reserve-mib": "1000"},
    "res10":       {"--resident-budget-gib": "10"},
    "res11":       {"--resident-budget-gib": "11"},
    "adapt4":      {"--adapt-every": "4"},
    "adapt16":     {"--adapt-every": "16"},
    "adapt32":     {"--adapt-every": "32"},
    "spec4":       {"--spec": "4"},
    "spec12":      {"--spec": "12"},
    "spec16":      {"--spec": "16"},
    "spec-off":    {"--spec": "0"},
    "suffix8":     {"--suffix-draft": "8"},
    "pool4":       {"--pool-workers": "4"},
    "prefill02":   {"--prefill-cpu-share": "0.2"},
    "prefill00":   {"--prefill-cpu-share": "0.0"},
    "prefill32k":  {"--prefill": "auto:32768"},
    "shortread128": {"--short-read": "128"},
    "swap256":     {"--adapt-swaps": "256"},
    "ctx131":      {"--max-context": "131072"},
    "ctx65":       {"--max-context": "65536"},
    "res10vr1000": {"--resident-budget-gib": "10", "--vram-reserve-mib": "1000"},
    "rts3":        {"--route-tail-skip": "3"},
    "drafter-mtp": {"--drafter": "mtp"},
    "drafter-mtp-spec16": {"--drafter": "mtp", "--spec": "16"},
    "dflash-spec16": {"--spec": "16"},
    "dflash-spec4": {"--spec": "4"},
    "mtp-window8k": {"--mtp-window": "8192"},
    "grammar-off": {"--no-grammar": None},
    "combo":       {"--resident-budget-gib": "10", "--vram-reserve-mib": "1000", "--route-tail-skip": "3"},
    "combo-ctx131": {"--resident-budget-gib": "10", "--vram-reserve-mib": "1000", "--max-context": "131072"},
    "spec24":      {"--spec": "24"},
    "spec32":      {"--spec": "32"},
    "relaxed07":   {"--relaxed-drafting": "0.7"},
    "relaxed09":   {"--relaxed-drafting": "0.9"},
    "combo-spec16": {"--resident-budget-gib": "10", "--vram-reserve-mib": "1000", "--spec": "16"},
    "combo-suffix8": {"--resident-budget-gib": "10", "--vram-reserve-mib": "1000", "--suffix-draft": "8"},
    "combo2":      {"--resident-budget-gib": "10", "--vram-reserve-mib": "1000", "--spec": "16", "--route-tail-skip": "3"},
    "combo-spec12": {"--resident-budget-gib": "10", "--vram-reserve-mib": "1000", "--spec": "12"},
    "combo-res11": {"--resident-budget-gib": "11", "--vram-reserve-mib": "1000", "--spec": "16"},
    "combo-suf8-spec16": {"--resident-budget-gib": "10", "--vram-reserve-mib": "1000", "--spec": "16", "--suffix-draft": "8"},
    "spec20":      {"--spec": "20"},
    "spec20-mtp":  {"--spec": "20", "--drafter": "mtp"},
    "spec20-relaxed": {"--spec": "20", "--relaxed-drafting": "0.95"},
    "spec20-suffix": {"--spec": "20", "--suffix-draft": "16"},
    "mmap":        {"--mmap-experts": None},
}
# "base2" etc: same flags as base, a second sample for the noise floor
for _n in ("base2", "base3"):
    CONFIGS[_n] = {}


def merge_flags(over):
    pairs, i = [], 0
    flags = list(COMMON)
    while i < len(flags):
        f = flags[i]
        if f.startswith("--"):
            v = flags[i + 1] if i + 1 < len(flags) and not flags[i + 1].startswith("--") else None
            pairs.append([f, v])
            i += 2 if v is not None else 1
        else:
            i += 1
    out = []
    for f, v in pairs:
        if f in over:
            nv = over[f]
            if nv is None:      # bare switch -> emit the flag, no value
                out.append(f)
            else:
                out.extend([f, str(nv)])
        else:
            out.append(f)
            if v is not None:
                out.append(v)
    for f, v in over.items():
        if f not in COMMON:
            out.append(f)
            if v:
                out.append(str(v))
    return out


def start(name, over):
    log = os.path.join(LOGDIR, f"{name}.log")
    os.makedirs(LOGDIR, exist_ok=True)
    prof = os.path.join(PROFILES, f"sweep-{name}.prof")
    if os.path.exists(prof):
        os.unlink(prof)
    shutil.copy(os.path.join(PROFILES, "seed.prof"), prof)
    args = ["bin/basalt", "serve", PACK] + merge_flags(over) + [
        "--expert-profile", prof, "--expert-profile-save", prof]
    env = dict(os.environ)
    env["LD_LIBRARY_PATH"] = CU13 + (":" + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else "")
    f = open(log, "w")
    p = subprocess.Popen(args, cwd=ENGINE, stdout=f, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, env=env, start_new_session=True)
    open(os.path.join(LOGDIR, f"{name}.pid"), "w").write(str(p.pid))
    return p, log


def wait_ready(log, p, limit=300):
    t0 = time.time()
    while time.time() - t0 < limit:
        if p.poll() is not None:
            return False
        txt = open(log, errors="replace").read()
        if "loaded" in txt and " up to " in txt:
            return True
        time.sleep(1)
    return False


def stop(p):
    if p.poll() is None:
        try:
            os.killpg(os.getpgid(p.pid), signal.SIGTERM)
        except ProcessLookupError:
            pass
        for _ in range(60):
            if p.poll() is not None:
                break
            time.sleep(0.5)
        if p.poll() is None:
            try:
                os.killpg(os.getpgid(p.pid), signal.SIGKILL)
            except ProcessLookupError:
                pass
    time.sleep(3)


def engine_metrics():
    import urllib.request
    with urllib.request.urlopen("http://127.0.0.1:8080/metrics", timeout=20) as r:
        m = json.load(r)
    e = m.get("engine", {})
    return {k: e.get(k) for k in ("expert_slots", "expert_total", "vram_free_mib",
                                  "ram_experts_mib", "kv", "spec", "mtp_max",
                                  "lookup", "pool_workers")}


def main(names, full=False):
    os.makedirs(RES, exist_ok=True)
    summary = []
    for name in names:
        over = CONFIGS[name]
        print(f"\n=== {name} : {over} ===", flush=True)
        p, log = start(name, over)
        if not wait_ready(log, p):
            print(f"  FAILED to start; tail:\n{open(log, errors='replace').read()[-800:]}")
            stop(p)
            continue
        time.sleep(3)
        meta = engine_metrics()
        print("  engine:", meta, flush=True)
        import bench_throughput, bench_coding
        sizes = (1024, 16384) if not full else (256, 4096, 16384, 65536)
        logpath = os.path.join(LOGDIR, f"{name}.log")
        thr = bench_throughput.main(name, sizes, gen=256, reps=3, logpath=logpath)
        cod = bench_coding.main(name, limit=None if full else 2)
        row = {"config": name, "overrides": over, "engine": meta,
               "throughput": thr["rows"], "coding": {k: cod[k] for k in
               ("n", "pass", "pass_rate", "tok_s_avg")}}
        with open(os.path.join(RES, f"sweep-{name}.json"), "w") as f:
            json.dump(row, f, indent=1)
        summary.append(row)
        stop(p)
    with open(os.path.join(RES, "sweep-summary.json"), "w") as f:
        json.dump(summary, f, indent=1)

    print("\n\n| config | experts VRAM | vram free | tg @1k | tg @16k | pp @1k | pp @16k | hit@16k | coding |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|---|")
    for r in summary:
        t = {x["ctx_target"]: x for x in r["throughput"]}
        a, b = t.get(1024, {}), t.get(16384, {})
        print(f"| `{r['config']}` | {r['engine'].get('expert_slots')} | {r['engine'].get('vram_free_mib')} | "
              f"{a.get('tg_tok_s') or 0:.0f} | {b.get('tg_tok_s') or 0:.0f} | "
              f"{a.get('pp_tok_s') or 0:.0f} | {b.get('pp_tok_s') or 0:.0f} | "
              f"{(b.get('engine') or {}).get('hit','?')} | {r['coding']['pass']}/{r['coding']['n']} |")


if __name__ == "__main__":
    names = sys.argv[1].split(",") if len(sys.argv) > 1 else ["base"]
    main(names, full="--full" in sys.argv)
