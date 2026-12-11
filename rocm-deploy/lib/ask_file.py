#!/usr/bin/env python3
"""Send one chat request whose prompt is read from a file (too long for a command line) and show the answer with the engine's timings.

    ask_file.py --config FILE PROMPT_FILE [--thinking on|off] [--max N]

The API key is read from the config and never printed.  Standard library only.
"""
import argparse
import json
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
ap.add_argument("--config", default="strata-qwen4-35b-a3b-abliterated.json")
ap.add_argument("--url", default="http://127.0.0.1:8080")
ap.add_argument("--thinking", default="off")
ap.add_argument("--max", type=int, default=400)
ap.add_argument("prompt_file")
a = ap.parse_args()

cfg = json.loads((REPO / a.config).read_text(encoding="utf-8"))
key = cfg.get("api_key")
body = {"model": cfg.get("model_name"), "messages": [{"role": "user", "content": Path(a.prompt_file).read_text(encoding="utf-8")}],
        "max_tokens": a.max, "stream": False, "temperature": 0}
if a.thinking == "off":
    body["reasoning_effort"] = "none"
elif a.thinking == "on":
    body["reasoning_effort"] = "high"
req = urllib.request.Request(a.url + "/v1/chat/completions", data=json.dumps(body).encode("utf-8"), method="POST",
                             headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + key} if key else {})})
t0 = time.time()
with urllib.request.urlopen(req, timeout=3600) as r:
    ans = json.loads(r.read().decode("utf-8"))
took = time.time() - t0
if "error" in ans:
    print("ERROR:", json.dumps(ans["error"], ensure_ascii=False)[:1500])
    raise SystemExit(1)
msg = ans["choices"][0].get("message") or {}
print("model: %s | prompt tokens %s, new tokens %s, %.1f s wall" % (ans.get("model"), (ans.get("usage") or {}).get("prompt_tokens"),
                                                                 (ans.get("usage") or {}).get("completion_tokens"), took))
if msg.get("reasoning_content"):
    print("--- reasoning (%d chars): %s" % (len(msg["reasoning_content"]), msg["reasoning_content"][:600]))
print("--- answer:\n" + (msg.get("content") or ""))
t = ans.get("timings") or {}
if t:
    print("--- timings:", json.dumps({k: t[k] for k in list(t)[:16]}, ensure_ascii=False)[:800])
