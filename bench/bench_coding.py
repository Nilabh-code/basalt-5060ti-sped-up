"""Coding bench: self-verifying Python tasks, tests executed in a subprocess."""
import json, os, re, subprocess, sys, tempfile, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import basalt_client as bc

HERE = os.path.dirname(os.path.abspath(__file__))
TASKS = os.path.join(HERE, "tasks", "coding.json")
SYS = ("You are a precise Python engineer. Answer with a single ```python code block "
       "containing the complete solution. No explanation after the code block.")


def extract_code(text):
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, re.S)
    if blocks:
        return max(blocks, key=len)
    return text


def run_tests(code, tests, timeout=30):
    src = code + "\n\n" + "\n".join(tests) + "\n"
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
        f.write(src)
        path = f.name
    try:
        p = subprocess.run([sys.executable, path], capture_output=True, text=True, timeout=timeout)
        return p.returncode == 0, (p.stderr or "").strip().splitlines()[-1:] if p.returncode else []
    except subprocess.TimeoutExpired:
        return False, ["timeout"]
    finally:
        os.unlink(path)


def main(label="run", limit=None, maxtok=4096):
    tasks = json.load(open(TASKS))
    if limit:
        tasks = tasks[:limit]
    rows = []
    for i, t in enumerate(tasks, 1):
        r = bc.chat(
            [{"role": "system", "content": SYS},
             {"role": "user", "content": t["prompt"]}],
            max_tokens=maxtok, temperature=0.0,
        )
        ok, err = run_tests(extract_code(r["text"]), t["tests"])
        rows.append({
            "id": t["id"], "pass": ok, "err": err,
            "ttft_s": r["ttft_s"], "tok_s": r["decode_tok_s"],
            "gen": r["generated"], "wall_s": r["wall_s"],
        })
        print(f"  [{i}/{len(tasks)}] {t['id']:<16} {'PASS' if ok else 'FAIL'}  "
              f"{r['generated']}tok {r['decode_tok_s'] or 0:.0f}t/s {err if err else ''}", flush=True)

    passed = sum(r["pass"] for r in rows)
    rates = [r["tok_s"] for r in rows if r["tok_s"]]
    out = {
        "bench": "coding", "label": label, "n": len(rows),
        "pass": passed, "pass_rate": passed / len(rows),
        "tok_s_avg": sum(rates) / len(rates) if rates else None,
        "tok_s_min": min(rates) if rates else None,
        "rows": rows,
    }
    print(f"coding: {passed}/{len(rows)} ({passed/len(rows)*100:.0f}%)  avg {out['tok_s_avg']:.1f} t/s")
    return out


if __name__ == "__main__":
    label = sys.argv[1] if len(sys.argv) > 1 else "run"
    lim = int(sys.argv[2]) if len(sys.argv) > 2 else None
    res = main(label, lim)
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    with open(os.path.join(HERE, "results", f"coding-{label}.json"), "w") as f:
        json.dump(res, f, indent=1)
