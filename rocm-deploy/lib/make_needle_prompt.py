#!/usr/bin/env python3
"""Build a long "needle" prompt out of real text files of the repository, with three facts placed at given depths.

    make_needle_prompt.py REPO OUT_FILE TARGET_CHARS

Three short facts, each on a different topic, are inserted at 10 %, 50 % and 90 % of the text.  The question at the end asks for
all three.  Standard library only.
"""
import sys
from pathlib import Path

repo, out, target = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
ROOTS = ["docs", "terminal/tools", "terminal/strata_control", "terminal/serve", "engine/src/core", "engine/src/kernels",
         "engine/src/program", "engine/include", "app/host/src", "tools"]
SUFFIX = {".md", ".py", ".cpp", ".hpp", ".h", ".ts", ".tsx", ".cu", ".cuh", ".json", ".txt", ".sh", ".cmake"}
SKIP = ("bench/results", "node_modules", ".venv", "third_party", "conversation-spill")

NEEDLES = [
    "内部备忘（勿外传）：食堂三楼储物柜的密码是 4826，备用钥匙放在一个蓝色铁盒里。\n\n",
    "项目笔记：“猎户座”数据迁移的截止日期是 3 月 17 日，负责人是林晓。\n\n",
    "实验室记录：编号 K-77 的样品必须在零下 40 度保存，经手人是周然。\n\n",
]
QUESTION = ("\n\n---\n材料到此结束。以上材料中夹着三条与正文无关的短记录。请用中文逐条回答，每条一两句话，"
            "找不到的就说找不到：1) 食堂三楼储物柜的密码是多少？备用钥匙放在哪里？"
            "2) “猎户座”数据迁移的截止日期是哪天？负责人是谁？ 3) 编号 K-77 的样品必须保存在多少度？经手人是谁？")

chunks, size = [], 0
for root in ROOTS:
    base = repo / root
    if not base.is_dir():
        continue
    for p in sorted(base.rglob("*")):
        if not p.is_file() or p.suffix not in SUFFIX or any(s in str(p) for s in SKIP) or p.stat().st_size > 2_000_000:
            continue
        try:
            t = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if t.count("\x00") or not t.strip():
            continue
        chunks.append("\n\n----- %s -----\n\n" % p.relative_to(repo) + t)
        size += len(chunks[-1])
        if size > target:
            break
    if size > target:
        break
text = "".join(chunks)
assert size > target, "not enough text: %d" % size
body = ""
for frac, needle in zip((0.10, 0.50, 0.90), NEEDLES):
    at = int(target * frac)
    body += text[len(body):at] + needle
body += text[len(body) - len(NEEDLES[0]) - len(NEEDLES[1]):target]      # keep the total near the target
prompt = "以下是许多技术文档和源代码拼接而成的材料。\n\n" + body + QUESTION
out.write_text(prompt, encoding="utf-8")
print("%s: %d characters, %d bytes, from %d files" % (out, len(prompt), len(prompt.encode("utf-8")), len(chunks)))
