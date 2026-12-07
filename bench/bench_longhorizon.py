"""Long-horizon bench: multi-turn state tracking, agentic tool loop, long-context needle."""
import json, os, random, shutil, subprocess, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import basalt_client as bc

HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------- 1. state tracking
FACTS = {
    "project": "helios-relay",
    "user_id": "U-8814-KX",
    "budget_usd": "47250",
    "cutover": "2027-03-14",
    "owner": "Mira Sandoval",
    "blocked_reason": "undocumented firmware CRC",
}
DISTRACTORS = [
    "Write a one-line Python expression that returns the number of vowels in a string.",
    "Name the HTTP status code for 'request entity too large'.",
    "Give the Big-O of binary search.",
    "What does the acronym ORM stand for?",
    "Write a single SQL clause that limits a result to 10 rows.",
    "Convert 0b1011 to decimal.",
    "Name one difference between a tuple and a list in Python.",
    "What is the default port for HTTPS?",
    "Give the faster of O(n log n) and O(n^2) for large n.",
    "Name the git command that lists commits as a graph.",
    "What is the time complexity of popping the last element of a Python list?",
    "Write the regex that matches a lowercase-only word.",
]


def bench_state(label):
    msgs = [{"role": "user", "content":
             "Remember these facts for later, we will need them at the end of the session. "
             f"Project: {FACTS['project']}. Requester id: {FACTS['user_id']}. "
             f"Approved budget: ${FACTS['budget_usd']}. Cutover date: {FACTS['cutover']}. "
             f"Owner: {FACTS['owner']}. Blocker: {FACTS['blocked_reason']}. "
             "Acknowledge in one short line."}]
    r = bc.chat(msgs, max_tokens=64, temperature=0.0)
    msgs.append({"role": "assistant", "content": r["text"]})
    turns = []
    pool = DISTRACTORS * 3
    for i, q in enumerate(pool):
        msgs.append({"role": "user", "content": q})
        r = bc.chat(msgs, max_tokens=96, temperature=0.0)
        msgs.append({"role": "assistant", "content": r["text"]})
        turns.append({"i": i, "ctx_tokens": (r["usage"] or {}).get("prompt_tokens"),
                      "tok_s": r["decode_tok_s"]})
    final = ("From the facts I gave at the start of this session, answer only with a JSON object "
             "with keys project, requester, budget, cutover, owner, blocker. No prose.")
    msgs.append({"role": "user", "content": final})
    r = bc.chat(msgs, max_tokens=300, temperature=0.0)
    txt = (r["text"] or "").lower()
    checks = {k: (v.lower() in txt) for k, v in FACTS.items()}
    # number may be formatted with commas
    checks["budget_usd"] = FACTS["budget_usd"] in txt.replace(",", "")
    score = sum(checks.values()) / len(checks)
    print(f"  state-track: {score*100:.0f}% recall over {len(pool)} turns  "
          f"ctx={(r['usage'] or {}).get('prompt_tokens')}tok  "
          f"tg={r['decode_tok_s'] or 0:.1f}t/s  misses={[k for k,v in checks.items() if not v]}")
    return {"name": "state_track", "score": score, "checks": checks, "n_turns": len(pool),
            "turns": turns, "final_tok_s": r["decode_tok_s"],
            "ctx_tokens": (r["usage"] or {}).get("prompt_tokens"),
            "final_text": r["text"]}

# ---------------------------------------------------------------- 2. agentic tool loop
REPO = {
    "inventory.py": (
        "ITEMS = [\n"
        "    {'sku': 'A1', 'qty': 4, 'price': 250},\n"
        "    {'sku': 'B2', 'qty': 0, 'price': 1500},\n"
        "    {'sku': 'C3', 'qty': 7, 'price': 120},\n"
        "]\n\n\n"
        "def total_value(items):\n"
        "    return sum(i['qty'] * i['price'] for i in items)\n\n\n"
        "def in_stock(items):\n"
        "    return [i['sku'] for i in items if i['qty'] > 0]\n"
    ),
    "test_inventory.py": (
        "from inventory import total_value, in_stock\n\n"
        "def test_total():\n"
        "    items = [{'sku': 'X', 'qty': 2, 'price': 100}]\n"
        "    assert total_value(items) == 200\n\n"
        "def test_stock():\n"
        "    items = [{'sku': 'X', 'qty': 2, 'price': 100}, {'sku': 'Y', 'qty': 0, 'price': 5}]\n"
        "    assert in_stock(items) == ['X']\n"
    ),
    "NOTES.md": "inventory module: total_value and in_stock.\n",
}

TOOLS = [
    {"type": "function", "function": {"name": "list_files", "description": "List files in the project.",
      "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "read_file", "description": "Read a file.",
      "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {"name": "write_file", "description": "Overwrite a file.",
      "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                     "required": ["path", "content"]}}},
    {"type": "function", "function": {"name": "run_tests", "description": "Run the project's pytest suite.",
      "parameters": {"type": "object", "properties": {}}}},
]

TASK = ("The project in your workspace has a bug: `in_stock` must return SKUs sorted alphabetically, "
        "and `total_value` must ignore items whose qty is negative. Fix inventory.py so the tests pass, "
        "then add a test for the negative-qty case. Use the tools; check the tests pass before you finish.")


MINI_RUNNER = r'''
import glob, importlib.util, os, sys, traceback
fails = 0
for path in sorted(glob.glob("test_*.py")):
    spec = importlib.util.spec_from_file_location(path[:-3], path)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception:
        print(f"IMPORT FAIL {path}"); traceback.print_exc(); fails += 1; continue
    for name in dir(mod):
        if name.startswith("test_") and callable(getattr(mod, name)):
            try:
                getattr(mod, name)()
                print(f"ok   {path}::{name}")
            except Exception:
                print(f"FAIL {path}::{name}"); traceback.print_exc(); fails += 1
print("RESULT", "FAILED" if fails else "passed", fails)
sys.exit(1 if fails else 0)
'''


def run_mini_tests(workdir):
    p = subprocess.run([sys.executable, "-c", MINI_RUNNER], cwd=workdir,
                       capture_output=True, text=True, timeout=120)
    return p.returncode, (p.stdout + p.stderr)[-1500:]


def _tool_exec(workdir, name, args):
    if name == "list_files":
        return ",".join(sorted(os.listdir(workdir)))
    if name == "read_file":
        p = os.path.join(workdir, os.path.basename(args.get("path", "")))
        return open(p).read() if os.path.exists(p) else f"ERROR no such file {args.get('path')}"
    if name == "write_file":
        p = os.path.join(workdir, os.path.basename(args.get("path", "")))
        open(p, "w").write(args.get("content", ""))
        return f"wrote {os.path.basename(p)} ({len(args.get('content',''))} bytes)"
    if name == "run_tests":
        rc, out = run_mini_tests(workdir)
        return out
    return "ERROR unknown tool"


def bench_agentic(label, max_turns=12):
    work = tempfile.mkdtemp(prefix="bh-agentic-")
    for n, c in REPO.items():
        open(os.path.join(work, n), "w").write(c)
    msgs = [{"role": "system", "content": "You are a coding agent. Use the provided tools. Keep going until the task is done."},
            {"role": "user", "content": TASK}]
    log, tool_calls, ok_final = [], 0, False
    for turn in range(max_turns):
        r = bc.chat(msgs, max_tokens=700, temperature=0.0, tools=TOOLS)
        msg = {"role": "assistant", "content": r["text"] or ""}
        calls = r.get("tool_calls")
        if calls:
            msg["tool_calls"] = calls
        msgs.append(msg)
        if not calls:
            log.append({"turn": turn, "no_tool_call": True, "text": (r["text"] or "")[:200]})
            break
        for c in calls:
            tool_calls += 1
            fn = c["function"]["name"]
            try:
                args = json.loads(c["function"]["arguments"] or "{}")
            except json.JSONDecodeError:
                args = {}
            res = _tool_exec(work, fn, args)
            log.append({"turn": turn, "tool": fn, "ok": not res.startswith("ERROR")})
            msgs.append({"role": "tool", "tool_call_id": c.get("id", ""), "content": res[:4000]})
            if fn == "run_tests" and "RESULT passed" in res:
                ok_final = True
    rc, out = run_mini_tests(work)
    tests_pass = rc == 0
    inv = open(os.path.join(work, "inventory.py")).read()
    sorted_ok = "sorted" in inv
    neg_ok = ("< 0" in inv) or ("<0" in inv) or (">= 0" in inv) or (">=0" in inv)
    score = (tests_pass + sorted_ok + neg_ok) / 3
    print(f"  agentic: tests={'PASS' if tests_pass else 'FAIL'} sorted={sorted_ok} neg={neg_ok} "
          f"tools={tool_calls} score={score*100:.0f}%")
    shutil.rmtree(work, ignore_errors=True)
    return {"name": "agentic", "score": score, "tests_pass": tests_pass,
            "sorted_ok": sorted_ok, "neg_ok": neg_ok, "tool_calls": tool_calls, "log": log}

# ---------------------------------------------------------------- 3. needle in a haystack
WORDS = ("router expert cache tensor kernel pipeline latency throughput quantize vector "
         "matrix attention token window shard buffer stream offset scale gradient sample "
         "decode prefill adaptive placement resident fabric").split()
NEEDLE = "The maintenance door access code for sector 9 is 4471-KILO."


def bench_needle(label, ctx_tokens, depth=0.3):
    rnd = random.Random(ctx_tokens)
    n_words = int(ctx_tokens * 0.75)
    words = [rnd.choice(WORDS) for _ in range(n_words)]
    at = int(len(words) * depth)
    words.insert(at, NEEDLE)
    prompt = " ".join(words) + "\n\nQuestion: what is the maintenance door access code for sector 9? Answer with the code only."
    r = bc.chat([{"role": "user", "content": prompt}], max_tokens=48, temperature=0.0)
    ok = "4471" in (r["text"] or "")
    print(f"  needle@{ctx_tokens}: {'HIT' if ok else 'MISS'}  prompt={(r['usage'] or {}).get('prompt_tokens')}tok  "
          f"ttft={r['ttft_s'] or 0:.2f}s  tg={r['decode_tok_s'] or 0:.1f}t/s  -> {(r['text'] or '').strip()[:40]!r}")
    return {"name": "needle", "ctx": ctx_tokens, "hit": ok,
            "prompt_tokens": (r["usage"] or {}).get("prompt_tokens"),
            "ttft_s": r["ttft_s"], "tok_s": r["decode_tok_s"]}


def main(label="run", needles=(32000, 96000)):
    out = {"bench": "longhorizon", "label": label}
    out["state"] = bench_state(label)
    out["agentic"] = bench_agentic(label)
    out["needles"] = [bench_needle(label, n) for n in needles]
    tot = out["state"]["score"] * 0.45 + out["agentic"]["score"] * 0.35 + \
          (sum(n["hit"] for n in out["needles"]) / len(out["needles"])) * 0.20
    out["score"] = tot
    print(f"long-horizon composite: {tot*100:.0f}%")
    return out


if __name__ == "__main__":
    label = sys.argv[1] if len(sys.argv) > 1 else "run"
    res = main(label)
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    with open(os.path.join(HERE, "results", f"longhorizon-{label}.json"), "w") as f:
        json.dump(res, f, indent=1)
