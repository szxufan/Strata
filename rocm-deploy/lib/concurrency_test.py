#!/usr/bin/env python3
"""N chat requests sent at the same moment: the total throughput and what each request gets.  Standard library only.

    concurrency_test.py --config FILE [--clients N] [--tokens 400] [--runs 1] [--prompt-file FILE]

Every client streams one request (thinking off, a short prompt) and notes its first-token time and its end.  Reported per run:
the wall time from the launch to the last answer, the output tokens of all requests over that time (the aggregate), and each
request's own decode speed (its tokens over the time from its first token to its end).  The API key is never printed.
"""
import argparse
import json
import statistics
import sys
import threading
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
ap.add_argument("--config", required=True)
ap.add_argument("--url", default="http://127.0.0.1:8080")
ap.add_argument("--clients", type=int, default=4)
ap.add_argument("--tokens", type=int, default=400)
ap.add_argument("--runs", type=int, default=2)
ap.add_argument("--prompt-file", help="the prompt to send (default: a short question)")
ap.add_argument("--max-prompt-tokens", type=int, default=0, help="cut a long prompt file to about this many tokens (3 chars each)")
a = ap.parse_args()

cfg = json.loads((REPO / a.config).read_text(encoding="utf-8"))
key = cfg.get("api_key")
if a.prompt_file:
    prompt = Path(a.prompt_file).read_text(encoding="utf-8")
    if a.max_prompt_tokens:
        prompt = prompt[: a.max_prompt_tokens * 3]
else:
    prompt = "写一篇约 600 字的短文，介绍显存、内存和硬盘三者的区别，分点说明。"

results = []


def one(i, barrier, t0, out):
    body = {"model": cfg.get("model_name"), "messages": [{"role": "user", "content": prompt}], "max_tokens": a.tokens,
            "stream": True, "temperature": 0, "reasoning_effort": "none", "stream_options": {"include_usage": True}}
    req = urllib.request.Request(a.url + "/v1/chat/completions", data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + key} if key else {})})
    barrier.wait()
    sent = time.time()
    first = None
    n = 0
    usage = None
    err = None
    try:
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
                    if d.get("content"):
                        n += 1
                        if first is None:
                            first = time.time()
    except Exception as e:                                  # noqa: BLE001
        err = "%s: %s" % (type(e).__name__, str(e)[:160])
    out[i] = {"ttft": (first - sent) if first else None, "tokens": (usage or {}).get("completion_tokens", n), "end": time.time() - t0,
              "decode": (n / (time.time() - first)) if first else None, "prompt": (usage or {}).get("prompt_tokens"), "err": err}


for run in range(1, a.runs + 1):
    out = [None] * a.clients
    barrier = threading.Barrier(a.clients)
    t0 = time.time()
    threads = [threading.Thread(target=one, args=(i, barrier, t0, out)) for i in range(a.clients)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    wall = max(o["end"] for o in out)
    errs = [o["err"] for o in out if o["err"]]
    if errs:
        print("run %d: %d of %d requests failed; first error: %s" % (run, len(errs), a.clients, errs[0]))
        if len(errs) == a.clients:
            sys.exit(1)
    ok = [o for o in out if not o["err"]]
    total = sum(o["tokens"] for o in ok)
    dec = [o["decode"] for o in ok if o["decode"]]
    ttft = [o["ttft"] for o in ok if o["ttft"] is not None]
    r = {"clients": a.clients, "tokens": total, "wall": wall, "agg": total / wall,
         "decode_med": statistics.median(dec) if dec else 0, "decode_min": min(dec) if dec else 0, "decode_max": max(dec) if dec else 0,
         "ttft_med": statistics.median(ttft) if ttft else 0, "ttft_max": max(ttft) if ttft else 0}
    results.append(r)
    print("run %d: %2d requests, %5d output tokens in %6.1f s -> aggregate %6.1f tok/s | per request: median %5.1f (%.1f-%.1f) tok/s | "
          "first token: median %.2f s, max %.2f s" % (run, len(ok), total, wall, r["agg"], r["decode_med"], r["decode_min"], r["decode_max"],
                                                     r["ttft_med"], r["ttft_max"]), flush=True)
if len(results) > 1:
    print("median of %d runs: aggregate %.1f tok/s, per request %.1f tok/s, first token %.2f s" % (
        len(results), statistics.median(r["agg"] for r in results), statistics.median(r["decode_med"] for r in results),
        statistics.median(r["ttft_med"] for r in results)))
