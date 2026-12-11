#!/usr/bin/env python3
"""Send one chat request to the Strata server and show the answer with the engine's own timings.  Standard library only.

    ask.py [--config FILE] [--thinking on|off] [--max N] [--temp T] [--raw] [PROMPT]

The API key is read from the config (default: the Qwen4 one) and never printed.  --raw prints the JSON answer instead of its text.
"""
import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path


def setting(key, default):
    """A path from ~/.config/strata-model/paths (KEY=VALUE lines; the environment's STRATA_MODEL_PATHS names another file); the default
    when the file or the line is not there."""
    import os
    f = Path(os.environ.get("STRATA_MODEL_PATHS") or Path.home() / ".config" / "strata-model" / "paths")
    if f.is_file():
        for line in f.read_text(encoding="utf-8").splitlines():
            k, sep, v = line.strip().partition("=")
            if sep and k.strip() == key and v.strip():
                value = v.strip()
                if value[0] == "'":                                     # as in the shell: single quotes keep all, a bare
                    return Path(value[1:value.rfind("'")])              # $HOME or double quotes let it expand
                return Path(os.path.expandvars(value).replace('"', "")).expanduser()
    return Path(default)

REPO = setting("REPO", Path.home() / "Strata-rocm")
ap = argparse.ArgumentParser()
ap.add_argument("--config", default="strata-qwen4-35b-a3b.json")
ap.add_argument("--url", default="http://127.0.0.1:8080")
ap.add_argument("--thinking", default=None, help="on or off (default: the config's own)")
ap.add_argument("--effort", default=None, help="off, low, high, xhigh (Qwen4)")
ap.add_argument("--max", type=int, default=512)
ap.add_argument("--temp", type=float, default=None)
ap.add_argument("--raw", action="store_true")
ap.add_argument("--stream", action="store_true", help="stream and time the first token")
ap.add_argument("prompt", nargs="?", default="用三句话介绍一下你自己。")
a = ap.parse_args()

cfg = json.loads((REPO / a.config).read_text(encoding="utf-8"))
key = cfg.get("api_key")
model = cfg.get("model_name")


def call(body):
    req = urllib.request.Request(a.url + "/v1/chat/completions", data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + key} if key else {})})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=3600) as r:
        return json.loads(r.read().decode("utf-8")), time.time() - t0


body = {"model": model, "messages": [{"role": "user", "content": a.prompt}], "max_tokens": a.max, "stream": False}
if a.thinking == "off":
    body["reasoning_effort"] = "none"
elif a.thinking == "on":
    body["reasoning_effort"] = "high"
if a.effort:
    body["reasoning_effort"] = a.effort
if a.temp is not None:
    body["temperature"] = a.temp

if a.stream:
    body["stream"] = True
    body["stream_options"] = {"include_usage": True}
    req = urllib.request.Request(a.url + "/v1/chat/completions", data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + key} if key else {})})
    t0 = time.time()
    first = None
    text, reasoning, usage, n = [], [], None, 0
    with urllib.request.urlopen(req, timeout=3600) as r:
        for line in r:
            line = line.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            ch = json.loads(data)
            if ch.get("usage"):
                usage = ch["usage"]
            for c in ch.get("choices") or []:
                d = c.get("delta") or {}
                if d.get("reasoning_content"):
                    reasoning.append(d["reasoning_content"]); n += 1
                if d.get("content"):
                    text.append(d["content"]); n += 1
                if first is None and (d.get("content") or d.get("reasoning_content")):
                    first = time.time() - t0
    took = time.time() - t0
    print(f"first token {first:.2f} s, {n} pieces, {took:.1f} s, {n / took:.1f} pieces/s (wall clock)")
    if usage:
        print("usage:", json.dumps(usage, ensure_ascii=False)[:600])
    if reasoning:
        print("--- reasoning (%d chars): %s" % (len("".join(reasoning)), "".join(reasoning)[:1500]))
    print("--- answer:\n" + "".join(text))
    sys.exit(0)

ans, took = call(body)
if a.raw:
    print(json.dumps(ans, ensure_ascii=False, indent=1)[:6000])
    sys.exit(0)
if "error" in ans:
    print("ERROR:", json.dumps(ans["error"], ensure_ascii=False)[:1500])
    sys.exit(1)
ch = ans["choices"][0]
msg = ch.get("message") or {}
print("model: %s | %d prompt tokens, %d new tokens, %.1f s wall" % (ans.get("model"), ans.get("usage", {}).get("prompt_tokens", 0),
      ans.get("usage", {}).get("completion_tokens", 0), took))
if msg.get("reasoning_content"):
    print("--- reasoning (%d chars): %s" % (len(msg["reasoning_content"]), msg["reasoning_content"][:1800]))
print("--- answer:\n" + (msg.get("content") or ""))
t = ans.get("timings") or {}
if t:
    print("--- timings:", json.dumps({k: t[k] for k in list(t)[:14]}, ensure_ascii=False)[:700])
