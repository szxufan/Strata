#!/usr/bin/env python3
"""gguf_header.py - the header of a GGUF file that is still being downloaded (slow_fetch.py writes pieces at their offsets).

    python3 gguf_header.py FILE --state STATE.json [--tensors] [--json OUT]

Reads the metadata and the tensor infos as far as the file's start is contiguous (the pieces finished, per the state file's
bitmap) and prints a summary: the metadata (arrays by type and count), the tensor count, and - with --tensors - every tensor
with its dimensions, type and offset.  Standard library only.
"""
import argparse
import collections
import json
import struct
import sys

TYPES = {0: "UINT8", 1: "INT8", 2: "UINT16", 3: "INT16", 4: "UINT32", 5: "INT32", 6: "FLOAT32", 7: "BOOL", 8: "STRING", 9: "ARRAY",
         10: "UINT64", 11: "INT64", 12: "FLOAT64"}
# ggml type ids and block geometry (elements per block, bytes per block): the table of the repository's tools/gguf_reader.py
GGML = {0: "F32", 1: "F16", 2: "Q4_0", 3: "Q4_1", 6: "Q5_0", 7: "Q5_1", 8: "Q8_0", 9: "Q8_1", 10: "Q2_K", 11: "Q3_K", 12: "Q4_K",
        13: "Q5_K", 14: "Q6_K", 15: "Q8_K", 16: "IQ2_XXS", 17: "IQ2_XS", 18: "IQ3_XXS", 19: "IQ1_S", 20: "IQ4_NL", 21: "IQ3_S",
        22: "IQ2_S", 23: "IQ4_XS", 24: "I8", 25: "I16", 26: "I32", 27: "I64", 28: "F64", 29: "IQ1_M", 30: "BF16", 39: "MXFP4",
        40: "NVFP4", 42: "Q2_0", 43: "F8_E4M3"}
BLK = {"F32": (1, 4), "F16": (1, 2), "BF16": (1, 2), "F64": (1, 8), "I8": (1, 1), "I16": (1, 2), "I32": (1, 4), "I64": (1, 8),
       "Q4_0": (32, 18), "Q4_1": (32, 20), "Q5_0": (32, 22), "Q5_1": (32, 24), "Q8_0": (32, 34), "Q8_1": (32, 36),
       "Q2_K": (256, 84), "Q3_K": (256, 110), "Q4_K": (256, 144), "Q5_K": (256, 176), "Q6_K": (256, 210), "Q8_K": (256, 292),
       "IQ2_XXS": (256, 66), "IQ2_XS": (256, 74), "IQ3_XXS": (256, 98), "IQ1_S": (256, 50), "IQ4_NL": (32, 18), "IQ3_S": (256, 110),
       "IQ2_S": (256, 82), "IQ4_XS": (256, 136), "IQ1_M": (256, 56), "Q2_0": (64, 18), "MXFP4": (32, 17), "NVFP4": (64, 36),
       "F8_E4M3": (1, 1)}

ap = argparse.ArgumentParser()
ap.add_argument("file")
ap.add_argument("--state", required=True)
ap.add_argument("--tensors", action="store_true")
ap.add_argument("--json")
a = ap.parse_args()

st = json.load(open(a.state, encoding="utf-8"))
piece, done = st["piece"], st["done"]
contig = 0
while contig < len(done) and done[contig] == "1":
    contig += 1
limit = min(contig * piece, st["size"])          # the bytes that are there, from the start
f = open(a.file, "rb")
pos = 0


class Hole(Exception):
    pass


def take(n, fmt=None):
    global pos
    if pos + n > limit:
        raise Hole(pos)
    b = f.read(n)
    pos += n
    return struct.unpack(fmt, b)[0] if fmt else b


u32 = lambda: take(4, "<I")
i64 = lambda: take(8, "<q")
u64 = lambda: take(8, "<Q")
f32 = lambda: take(4, "<f")
f64 = lambda: take(8, "<d")


def string():
    return take(u64()).decode("utf-8", "replace")


def value(t):
    if t == 4:
        return u32()
    if t == 5:
        return take(4, "<i")
    if t == 6:
        return f32()
    if t == 7:
        return bool(take(1)[0])
    if t == 8:
        return string()
    if t == 10:
        return u64()
    if t == 11:
        return i64()
    if t == 12:
        return f64()
    if t in (0, 1):
        return take(1)[0]
    if t in (2, 3):
        return take(2, "<H" if t == 2 else "<h")
    raise ValueError("metadata type %d" % t)


out = {"contiguous_bytes": limit, "metadata": {}, "arrays": {}, "tensors": [], "complete": False}
try:
    magic = take(4)
    assert magic == b"GGUF", magic
    out["version"] = u32()
    n_tensors, n_kv = u64(), u64()
    out["tensor_count"], out["kv_count"] = n_tensors, n_kv
    order = []
    for _ in range(n_kv):
        k, t = string(), u32()
        if t == 9:
            et, n = u32(), u64()
            skip = n * {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}.get(et, 0)
            if et == 8:                                  # strings: read them one by one (their lengths are in the file)
                first = None
                for i in range(n):
                    s = string()
                    if i == 0:
                        first = s[:60]
                    elif i == n - 1:
                        last = s[:60]
                out["arrays"][k] = {"type": "STRING", "count": n, "first": first, "last": last if n > 1 else None}
                order.append(k)
            else:
                if skip == 0:
                    raise ValueError("array type %d" % et)
                if pos + skip > limit:
                    raise Hole(pos)
                f.seek(skip, 1)
                pos += skip
                out["arrays"][k] = {"type": TYPES.get(et), "count": n}
                order.append(k)
        else:
            out["metadata"][k] = value(t)
            order.append(k)
    out["metadata_order"] = order
    out["metadata_end"] = pos
    tensors = []
    for _ in range(n_tensors):
        name, nd = string(), u32()
        dims = [u64() for _ in range(nd)]
        ty = u32()
        off = u64()
        n = 1
        for d in dims:
            n *= d
        blk, byt = BLK[GGML.get(ty)] if ty in GGML and GGML[ty] in BLK else (1, 1)
        nbytes = (n // blk) * byt
        tensors.append({"name": name, "dims": dims, "type": GGML.get(ty, str(ty)), "type_id": ty, "offset": off, "bytes": nbytes})
    out["tensors"] = tensors
    align = out["metadata"].get("general.alignment", 32)
    out["data_start"] = (pos + align - 1) // align * align
    out["complete"] = True
except Hole as h:
    out["stopped_at"] = h.args[0]
out["pos"] = pos

json.dump(out, open(a.json, "w", encoding="utf-8"), indent=1) if a.json else None
print("file: %s | contiguous from the start: %.1f MiB of %.1f MiB | header %s" % (
    a.file, limit / 2**20, st["size"] / 2**20, "COMPLETE" if out["complete"] else "incomplete, stopped at byte %d" % out.get("stopped_at", -1)))
print("version %s, %s tensors, %s metadata keys" % (out.get("version"), out.get("tensor_count"), out.get("kv_count")))
print("== metadata (scalars and strings)")
for k in out.get("metadata_order", []):
    if k in out["metadata"]:
        v = out["metadata"][k]
        print("  %-44s %s" % (k, (repr(v)[:110] if not isinstance(v, str) else v[:110])))
print("== arrays")
for k, v in out["arrays"].items():
    print("  %-44s %s" % (k, json.dumps(v, ensure_ascii=False)[:150]))
if out["tensors"]:
    kinds = collections.Counter()
    byname = collections.Counter()
    for t in out["tensors"]:
        kinds[t["type"]] += t["bytes"]
        stem = t["name"].split(".")[-2:] if t["name"].startswith("blk.") else [t["name"]]
        pat = ".".join(["blk.N"] + [stem[0]] + ([stem[1]] if len(stem) > 1 else []))
        byname[(pat, t["type"], tuple(t["dims"]))] += 1
    print("== tensors by type (GiB):", {k: round(v / 2**30, 3) for k, v in kinds.most_common()})
    print("== tensor patterns (pattern, type, dims) x count")
    for (pat, ty, dims), c in sorted(byname.items()):
        print("  %-46s %-7s %-22s x%d" % (pat, ty, str(list(dims)), c))
    special = [t for t in out["tensors"] if not t["name"].startswith("blk.") or t["name"].startswith("blk.40.")]
    print("== not in the 40 trunk layers:", [(t["name"], t["type"], t["dims"]) for t in special][:40])
    if a.tensors:
        for t in out["tensors"]:
            print("  %-48s %-7s %-20s off %d" % (t["name"], t["type"], str(t["dims"]), t["offset"]))
