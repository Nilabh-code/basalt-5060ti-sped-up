"""Render results/*.json into docs/RESULTS.md tables."""
import glob, json, os

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "results")
OUT = os.path.join(os.path.dirname(HERE), "docs", "RESULTS.md")


def load(name):
    p = os.path.join(RES, name)
    return json.load(open(p)) if os.path.exists(p) else None


def main():
    lines = ["# Basalt on the RTX 5060 Ti 16 GB - measured results", "",
             "All numbers from `bench/` on the same machine: RTX 5060 Ti 16 GB, i5-13400F, 30 GB RAM,",
             "Ubuntu 26.04, Basalt 0.7.1, Qwen4-35B-A3B NVFP4 (uncensored repack) at ctx 262144.", ""]

    # ---- sweep table
    sweep = load("sweep-summary.json")
    if sweep:
        lines += ["## Flag sweep (tg = decode tok/s, pp = prefill tok/s)", "",
                  "| config | experts in VRAM | VRAM free MiB | tg @1k | tg @16k | pp @16k | coding (2) |",
                  "|---|---:|---:|---:|---:|---:|---:|"]
        for r in sweep:
            t = {x["ctx_target"]: x for x in r["throughput"]}
            a, b = t.get(1024, {}), t.get(16384, {})
            lines.append(
                f"| `{r['config']}` | {r['engine'].get('expert_slots')} | {r['engine'].get('vram_free_mib')} "
                f"| {a.get('tg_tok_s') or 0:.0f} | {b.get('tg_tok_s') or 0:.0f} "
                f"| {b.get('pp_tok_s') or 0:.0f} | {r['coding']['pass']}/{r['coding']['n']} |")
        lines.append("")

    # ---- fixed-work load A/B (merged over rounds)
    ab = []
    for name in ("load-ab-round1.json", "load-ab.json"):
        d = load(name)
        if d:
            ab.extend(d)
    if ab:
        seen, rows = set(), []
        for r in ab:                       # last sample per config wins
            if r.get("failed") or r["config"] in seen:
                continue
            seen.add(r["config"])
            rows.append(r)
        if rows:
            base = next((r for r in rows if r["config"] == "base"), None)
            lines += ["## Fixed-work load test (10 x 256 tokens at ~12k context)", "",
                      "Same prompt, same token count, one wall-clock number per sample.",
                      "", "| config | experts in VRAM | VRAM free MiB | tok/s (median of 2) | samples | vs base |",
                      "|---|---:|---:|---:|---|---:|"]
            for r in rows:
                delta = ""
                if base and base["tok_s"]:
                    delta = f"{(r['tok_s']/base['tok_s']-1)*100:+.0f}%"
                lines.append(f"| `{r['config']}` | {r['expert_slots']} | {r['vram_free']} | "
                             f"**{r['tok_s']:.1f}** | {r['tok_s_all']} | {delta} |")
            lines.append("")

    # ---- full runs
    for fname, title in (("throughput-baseline-uncensored.json", "Throughput - baseline config"),
                         ("throughput-tuned.json", "Throughput - tuned config")):
        d = load(fname)
        if not d:
            continue
        lines += [f"## {title}", "",
                  "| ctx (target) | prompt tokens | prefill tok/s | TTFT s | decode tok/s | gen tokens |",
                  "|---:|---:|---:|---:|---:|---:|"]
        for r in d["rows"]:
            lines.append(f"| {r['ctx_target']} | {r['prompt_tokens']} | {r['pp_tok_s'] or 0:.0f} "
                         f"| {r['ttft_s'] or 0:.2f} | {r['tg_tok_s'] or 0:.1f} | {r['gen_tokens']} |")
        lines.append("")

    for fname, title in (("coding-baseline-uncensored.json", "Coding - baseline config"),
                         ("coding-tuned.json", "Coding - tuned config")):
        d = load(fname)
        if not d:
            continue
        fails = [r["id"] for r in d["rows"] if not r["pass"]]
        lines += [f"## {title}", "",
                  f"{d['pass']}/{d['n']} tasks pass ({d['pass_rate']*100:.0f}%), "
                  f"avg {d['tok_s_avg']:.1f} tok/s. Failing: {', '.join(fails) or 'none'}", ""]

    for fname, title in (("longhorizon-baseline-uncensored.json", "Long-horizon - baseline config"),
                         ("longhorizon-tuned.json", "Long-horizon - tuned config")):
        d = load(fname)
        if not d:
            continue
        n = d["needles"]
        lines += [f"## {title}", "",
                  "| test | result |", "|---|---|",
                  f"| 14-turn fact recall | {d['state']['score']*100:.0f}% "
                  f"({sum(d['state']['checks'].values())}/{len(d['state']['checks'])} facts) |",
                  f"| agentic tool-loop task | {d['agentic']['score']*100:.0f}% "
                  f"(tests {'pass' if d['agentic']['tests_pass'] else 'fail'}, "
                  f"{d['agentic']['tool_calls']} tool calls) |"]
        for x in n:
            lines.append(f"| needle @{x['ctx']} ({(x['prompt_tokens'] or 0)} tok) | "
                         f"{'hit' if x['hit'] else 'miss'} |")
        lines += ["", f"Composite: **{d['score']*100:.0f}%**", ""]

    open(OUT, "w").write("\n".join(lines) + "\n")
    print(f"wrote {OUT} ({len(lines)} lines)")


if __name__ == "__main__":
    main()
