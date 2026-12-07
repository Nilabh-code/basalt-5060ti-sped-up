"""Stress the draft-head crash path: long prompts + tools + streaming, repeated."""
import json, os, random, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import basalt_client as bc

TOOLS = [{"type": "function", "function": {"name": "read_file", "description": "read",
          "parameters": {"type": "object", "properties": {"path": {"type": "string"}},
                         "required": ["path"]}}}]


def long_prompt(n_tokens, seed):
    rnd = random.Random(seed)
    body = " ".join(rnd.choice(["alpha", "beta", "gamma", "delta", "kernel", "token", "cache",
                                "expert", "window", "buffer"] ) for _ in range(int(n_tokens * 0.75)))
    return ("Here are project notes, then a question.\n\n" + body +
            "\n\nQuestion: list the three most repeated words.")


def main(label, ctx=32000, reps=6):
    ok = err = 0
    for i in range(reps):
        msgs = [{"role": "user", "content": long_prompt(ctx, 100 + i)}]
        t0 = time.time()
        try:
            r = bc.chat(msgs, max_tokens=192, temperature=0.0, tools=TOOLS)
            txt = (r["text"] or "") + json.dumps(r.get("tool_calls") or "")
            bad = not txt.strip()
            print(f"  [{i+1}/{reps}] {'EMPTY' if bad else 'ok'} {r['generated']}tok "
                  f"{r['decode_tok_s'] or 0:.0f}t/s {time.time()-t0:.1f}s", flush=True)
            ok += 0 if bad else 1
            err += 1 if bad else 0
        except Exception as e:
            print(f"  [{i+1}/{reps}] FAIL {type(e).__name__}: {str(e)[:120]}", flush=True)
            err += 1
    print(f"{label}: {ok} ok, {err} failed")
    return {"label": label, "ok": ok, "failed": err}


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "run",
         int(sys.argv[2]) if len(sys.argv) > 2 else 32000,
         int(sys.argv[3]) if len(sys.argv) > 3 else 6)
