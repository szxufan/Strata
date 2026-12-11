#!/usr/bin/env python3
"""Write a Qwen4-35B-A3B GGUF run config the way the installer writes one (terminal/setup.py, install_qwen4_gguf), for this machine's gfx906 build.

Run from terminal/ with the server's Python.  The API key, host and port are copied from the existing config (--like); the key is never
printed.  The existing config is only read.
"""
import argparse
import json
import sys
from pathlib import Path

import os

REPO = Path(os.environ.get("REPO") or Path.home() / "Strata-rocm")   # the caller passes REPO (finish-abliterated.sh)

ap = argparse.ArgumentParser()
ap.add_argument("--out", required=True, help="the new config, as a name in the repository's root")
ap.add_argument("--like", default="strata-orca-iq3_xxs.json", help="the existing config whose api_key / host / port are reused (read only)")
ap.add_argument("--exe", default="build-906-q4lite/strata")
ap.add_argument("--trunk", required=True, help="the 40-block trunk view (--native and --native-dense-gguf)")
ap.add_argument("--ple", required=True, help="the file that holds the n-gram table (--ple-gguf)")
ap.add_argument("--pack", required=True)
ap.add_argument("--profile", required=True, help="the uniform 40 x 256 expert profile")
ap.add_argument("--tokenizer", required=True)
ap.add_argument("--mtp-rt", help="the draft layer's runtime folder (none: the model runs with --spec 2)")
ap.add_argument("--spec-k", type=int, default=3)
ap.add_argument("--model-name", default="qwen3.8-flash-next",
                help="the name the clients see; every model here answers to qwen3.8-flash-next, so a client's setting survives a switch")
ap.add_argument("--ctx", type=int, default=131072)
ap.add_argument("--kv", default="int8")
ap.add_argument("--gpu", default="0", help="the engine's --gpu list")
ap.add_argument("--layer-split", help="the engine's --layer-split value (only with several GPUs)")
ap.add_argument("--extra", action="append", default=[], help="one more engine argument, as written")
ap.add_argument("--vision-exe", help="the picture reader program (strata-vision, on the CPU): with --mmproj it turns pictures on")
ap.add_argument("--mmproj", help="the picture encoder file (mmproj-BF16.gguf)")
ap.add_argument("--vision-threads", type=int, default=12, help="the reader's threads (the installer's rule: one per physical core)")
ap.add_argument("--dry-run", action="store_true", help="print the engine's final arguments and write nothing")
a = ap.parse_args()

from strata_control import qwen4_family  # noqa: E402
sys.path.insert(0, "serve")
import qwen4_kind  # noqa: E402

old = json.loads((REPO / a.like).read_text(encoding="utf-8"))

# the installer's argument list: --pack, --native, --native-dense-gguf, --ple-gguf, --expert-profile, GGUF_RUN_ARGS, --kv, --spec 2, --max-context
mmproj = a.mmproj if (a.mmproj and a.vision_exe) else None            # as the installer: the section names the reader, the engine gets --vision
args = qwen4_family.gguf_engine_args(a.trunk, a.ple, pack=a.pack, profile=a.profile, vision=mmproj, loop=None, ctx=a.ctx, kv=a.kv, backend=None)
args += ["--gpu", a.gpu]
if a.layer_split:
    args += ["--layer-split", a.layer_split]
args += a.extra

build = qwen4_family.build_of_model_name(a.model_name)          # None for a name of the user's own
cfg = {"exe": a.exe, "args": args, "cwd": ".", "tokenizer": a.tokenizer, "model_name": a.model_name, "arch": qwen4_kind.ARCH,
       "log": Path(a.out).stem + ".log", "port": old.get("port", 8080),
       # "drafting" is the generic drafter's switch: "off" for a name the server knows (the draft layer then comes from the qwen4_mtp key, as the
       # installer writes it); "auto" for a name of the user's own, because "off" makes the generic step take every --mtp option out of the arguments
       "drafting": "off" if qwen4_family.is_gguf_build(build) else "auto",
       **qwen4_family.effort_keys(qwen4_family.DEFAULT_EFFORT)}
if a.mtp_rt:
    if qwen4_family.is_gguf_build(build):
        # the installer's keys: the server turns them into --mtp <rt> --spec K --spec-min-p 0.5 at the start
        cfg[qwen4_family.MTP_CONFIG_KEY] = a.mtp_rt
        cfg[qwen4_family.MTP_MODE_KEY] = "auto"
        cfg[qwen4_family.MTP_SPEC_CONFIG_KEY] = a.spec_k
    else:
        # a name the server does not know: it leaves the draft layer out for a build it cannot place, so the flags go into the arguments
        i = args.index("--spec")
        del args[i:i + 2]
        args += qwen4_family.mtp_engine_args(a.mtp_rt, "on", gguf=True, spec_k=a.spec_k)
if mmproj:
    cfg["vision"] = {"exe": a.vision_exe, "mmproj": mmproj, "model": a.trunk, "gpu": False, "max_tokens": 300, "threads": a.vision_threads}
cfg["host"] = old.get("host", "127.0.0.1")
cfg["api_key"] = old["api_key"]

import serve.server as S  # noqa: E402  (the server's own argument builder: what the engine will really be given)
exe = str(REPO / a.exe)
final = S.engine_args(cfg, exe, announce=False)
env = S.child_env(cfg)
hidden = {k: ("<set, %d characters>" % len(str(v))) if k == "api_key" else v for k, v in cfg.items()}
print(json.dumps(hidden, indent=1))
print("ENGINE ARGV:", " ".join(final))
print("ENV (GPU / Strata):", {k: v for k, v in env.items() if k.startswith(("HIP_", "CUDA_", "ROCR_", "STRATA_"))})
if a.dry_run:
    sys.exit(0)
out = REPO / a.out
if out.exists():
    sys.exit(f"{out} already exists: not overwritten")
out.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
print("wrote", out)
