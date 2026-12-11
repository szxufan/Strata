#!/usr/bin/env python3
"""Send one picture question to the Strata server (OpenAI form: an image_url part with a base64 PNG) and show the answer.

    ask_image.py [--config FILE] [--thinking on|off] [--max N] [QUESTION]

The picture is made here: four quadrants, red (top left), green (top right), blue (bottom left), yellow (bottom right), with a
black circle in the middle of one of them, so a right answer needs more than the corner colours.  Standard library only.
"""
import argparse
import base64
import json
import struct
import sys
import time
import urllib.request
import zlib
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
ap.add_argument("--thinking", default=None)
ap.add_argument("--max", type=int, default=600)
ap.add_argument("question", nargs="?", default="这张图分成四个色块。请按左上、右上、左下、右下的顺序说出每个色块的颜色，再说出黑色圆点在哪个色块里。")
a = ap.parse_args()

W = H = 256
rows = []
for y in range(H):
    row = bytearray([0])
    for x in range(W):
        left, top = x < W // 2, y < H // 2
        r, g, b = (220, 30, 30) if (left and top) else (30, 190, 60) if top else (30, 60, 220) if left else (240, 210, 20)
        if (x - 64) ** 2 + (y - 64) ** 2 < 28 ** 2:          # the black circle: the top-left quadrant's centre
            r = g = b = 0
        row += bytes((r, g, b))
    rows.append(bytes(row))
raw = b"".join(rows)


def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)


png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
url = "data:image/png;base64," + base64.b64encode(png).decode("ascii")

cfg = json.loads((REPO / a.config).read_text(encoding="utf-8"))
key = cfg.get("api_key")
body = {"model": cfg.get("model_name"), "max_tokens": a.max, "stream": False,
        "messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": url}}, {"type": "text", "text": a.question}]}]}
if a.thinking == "off":
    body["reasoning_effort"] = "none"
elif a.thinking == "on":
    body["reasoning_effort"] = "high"
req = urllib.request.Request(a.url + "/v1/chat/completions", data=json.dumps(body).encode("utf-8"), method="POST",
                             headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + key} if key else {})})
t0 = time.time()
try:
    with urllib.request.urlopen(req, timeout=3600) as r:
        ans = json.loads(r.read().decode("utf-8"))
except urllib.error.HTTPError as e:
    print("HTTP", e.code, e.read().decode("utf-8", "replace")[:1500])
    sys.exit(1)
if "error" in ans:
    print("ERROR:", json.dumps(ans["error"], ensure_ascii=False)[:1500])
    sys.exit(1)
msg = ans["choices"][0].get("message") or {}
print("model: %s | prompt tokens %s, new tokens %s, %.1f s wall" % (ans.get("model"), ans.get("usage", {}).get("prompt_tokens"),
      ans.get("usage", {}).get("completion_tokens"), time.time() - t0))
if msg.get("reasoning_content"):
    print("--- reasoning: %s" % msg["reasoning_content"][:800])
print("--- answer:\n" + (msg.get("content") or ""))
