"""Minimal stdlib client for a Basalt (OpenAI-compatible) server."""
import json, os, time, urllib.request, urllib.error

BASE = "http://127.0.0.1:8080"
_KEYFILE = os.path.expanduser("~/.basalt-api-key")


def _headers(extra=None):
    h = {"Content-Type": "application/json"}
    try:
        key = open(_KEYFILE).read().strip()
        if key:
            h["Authorization"] = "Bearer " + key
    except OSError:
        pass
    if extra:
        h.update(extra)
    return h


def _post(path, body, timeout=3600):
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(body).encode(),
        headers=_headers(),
        method="POST",
    )
    return urllib.request.urlopen(req, timeout=timeout)


def get(path, timeout=30):
    with urllib.request.urlopen(urllib.request.Request(BASE + path, headers=_headers()),
                                timeout=timeout) as r:
        return json.load(r)


def slots():
    return get("/slots")


def idle_wait(limit=1800):
    """Block until the engine reports idle and generated==0."""
    t0 = time.time()
    while time.time() - t0 < limit:
        s = slots()
        s = s[0] if isinstance(s, list) else s
        if s.get("state") == "idle" and (s.get("generated") or 0) == 0:
            return True
        time.sleep(1.0)
    return False


def chat(messages, max_tokens=512, temperature=0.0, top_p=1.0, extra=None,
         stream=True, model=None, tools=None):
    """Return dict: text, reasoning, usage, ttft_s, decode_tok_s, wall_s, timings."""
    body = {
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "top_p": top_p,
        "stream": stream,
    }
    if stream:
        body["stream_options"] = {"include_usage": True}
    if model:
        body["model"] = model
    if tools:
        body["tools"] = tools
    if extra:
        body.update(extra)

    t0 = time.time()
    ttft = None
    text_parts, think_parts = [], []
    usage, timings = None, None
    tool_calls = {}

    if not stream:
        with _post("/v1/chat/completions", body) as r:
            d = json.load(r)
        msg = d["choices"][0]["message"]
        return {
            "text": msg.get("content") or "",
            "reasoning": msg.get("reasoning_content") or msg.get("reasoning") or "",
            "usage": d.get("usage"),
            "timings": d.get("timings"),
            "ttft_s": None,
            "decode_tok_s": None,
            "wall_s": time.time() - t0,
            "finish": d["choices"][0].get("finish_reason"),
            "tool_calls": msg.get("tool_calls"),
        }

    with _post("/v1/chat/completions", body) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload == "[DONE]":
                break
            try:
                d = json.loads(payload)
            except json.JSONDecodeError:
                continue
            if d.get("usage"):
                usage = d["usage"]
            if d.get("timings"):
                timings = d["timings"]
            for ch in d.get("choices") or []:
                delta = ch.get("delta") or {}
                c = delta.get("content")
                rc = delta.get("reasoning_content") or delta.get("reasoning")
                if c:
                    if ttft is None:
                        ttft = time.time() - t0
                    text_parts.append(c)
                if rc:
                    if ttft is None:
                        ttft = time.time() - t0
                    think_parts.append(rc)
                for tc in delta.get("tool_calls") or []:
                    idx = tc.get("index", 0)
                    slot = tool_calls.setdefault(idx, {"id": "", "type": "function",
                                                       "function": {"name": "", "arguments": ""}})
                    if tc.get("id"):
                        slot["id"] = tc["id"]
                    fn = tc.get("function") or {}
                    if fn.get("name"):
                        slot["function"]["name"] += fn["name"]
                    if fn.get("arguments"):
                        slot["function"]["arguments"] += fn["arguments"]

    wall = time.time() - t0
    text = "".join(text_parts)
    out_tok = (usage or {}).get("completion_tokens") or 0
    rate = None
    if isinstance(timings, dict):
        if timings.get("predicted_per_second"):
            rate = float(timings["predicted_per_second"])
        elif timings.get("predicted_ms"):
            rate = out_tok / (timings["predicted_ms"] / 1000.0)
    return {
        "text": text,
        "reasoning": "".join(think_parts),
        "usage": usage,
        "timings": timings,
        "ttft_s": ttft,
        "decode_tok_s": rate,
        "wall_s": wall,
        "generated": out_tok,
        "tool_calls": [tool_calls[i] for i in sorted(tool_calls)] or None,
    }
