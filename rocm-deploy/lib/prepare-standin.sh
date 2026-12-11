#!/bin/bash
# Prepare the Unsloth UD-IQ3_XXS stand-in the way the installer does (terminal/setup.py, install_qwen4_gguf), without touching any file of the
# Flash-Next install: the 40-block trunk view, the pack (iq_pack --compat-bf16), the tokenizer, the uniform expert profile and the draft
# layer's runtime (the installer's BF16 route: mtp_fetch -> mtp_pack -> mtp_rt).  The tools run in a throwaway ROCm container as the user
# (the user who runs it), so every file written is the user's.  Each step is skipped when its output is already there.
set -u
# The paths come from ~/.config/strata-model/paths (KEY=VALUE lines; another file: STRATA_MODEL_PATHS).  A key the file does
# not set is the default under the home directory.  The keys: REPO, LIB, ABLITERATED_DIR, QWEN4_IQ3_DIR, QWEN4_STRATA_DIR
# (README.md).  The read comes first: the defaults below may use what the file set.
PATHS=${STRATA_MODEL_PATHS:-$HOME/.config/strata-model/paths}
[ -r "$PATHS" ] && . "$PATHS"
QWEN4_IQ3_DIR=${QWEN4_IQ3_DIR:-$HOME/Qwen4-35B-A3B-GGUF-IQ3_XXS}                # Unsloth UD-IQ3_XXS
OFF=${QWEN4_STRATA_DIR:-$HOME/Qwen4-35B-A3B-Strata}                       # the official download (tokenizer, draft layer)
REPO=${REPO:-$HOME/Strata-rocm}
SRC=$QWEN4_IQ3_DIR
PREP=$SRC/prepared
PACK=$REPO/packs/qwen4-ud-iq3_xxs
TRUNK=$PREP/trunk40-UD-IQ3_XXS.gguf
SHARD1=$SRC/Qwen4-35B-A3B-UD-IQ3_XXS-00001-of-00002.gguf
IMG=mixa3607/rocm-gfx906:7.14-complete
LOG=/tmp/qwen4-orca/prepare-standin.log
MTP_REPO=https://hf-mirror.com/Qwen/Qwen4-35B-A3B/resolve/849378c8db0d4537b7c6731738147378729d8920/
WORK=$PREP/mtp-bf16

mkdir -p "$PREP"
: > "$LOG"
say() { echo "$(date '+%H:%M:%S') $*" | tee -a "$LOG"; }
in_ct() {   # run a shell snippet in the throwaway container, as the user
  docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp/home -e PYTHONDONTWRITEBYTECODE=1 -e HF_ENDPOINT=https://hf-mirror.com \
    -v "$REPO:$REPO" -v "$SRC:$SRC" -v "$OFF:$OFF" -w "$REPO/terminal" "$IMG" bash -c "mkdir -p /tmp/home; $1" >> "$LOG" 2>&1
}
PY=$REPO/.venv-906/bin/python

if [ ! -s "$TRUNK" ] || [ "$TRUNK" -ot "$SHARD1" ]; then
  say "step 1/5 trunk view -> $TRUNK"
  rm -f "$TRUNK"
  in_ct "$PY tools/qwen4_split_gguf.py --gguf $SHARD1 --out $TRUNK" || { say "FAILED: trunk view"; tail -5 "$LOG" | cut -c1-300; exit 1; }
fi
say "trunk view: $(stat -c %s "$TRUNK") bytes"

if [ ! -f "$PACK/native_experts.txt" ] || [ ! -f "$PACK/tokenizer/vocab.json" ]; then
  say "step 2/5 pack -> $PACK"
  rm -rf "$PACK"
  in_ct "$PY tools/iq_pack.py --gguf $TRUNK --out $PACK --compat-bf16" || { say "FAILED: pack"; tail -5 "$LOG" | cut -c1-300; exit 1; }
fi
if [ ! -f "$PACK/tokenizer/vocab.json" ]; then          # the installer: the four HF tokenizer files, converted with strata_tokenizer.extract_hf
  say "step 3/5 tokenizer -> $PACK/tokenizer"
  in_ct "$PY -c \"import sys; from pathlib import Path; sys.path.insert(0, 'tools'); import strata_tokenizer; strata_tokenizer.extract_hf(Path('$OFF/tokenizer-hf'), Path('$PACK'), pre='qwen35')\"" \
    || { say "FAILED: tokenizer"; tail -5 "$LOG" | cut -c1-300; exit 1; }
else
  say "step 3/5 tokenizer: already in the pack"
fi
ls "$PACK/tokenizer" 2>&1 | tr '\n' ' ' | tee -a "$LOG"; echo

if [ ! -f "$PREP/expert-profile-40x256.bin" ]; then
  say "step 4/5 expert profile"
  in_ct "$PY -c \"from strata_control import qwen4_family; qwen4_family.write_uniform_profile('$PREP/expert-profile-40x256.bin')\"" \
    || { say "FAILED: profile"; tail -5 "$LOG" | cut -c1-300; exit 1; }
fi

if [ ! -f "$PREP/mtp-rt/dense.bin" ]; then
  say "step 5/5 draft layer (MTP) runtime -> $PREP/mtp-rt"
  mkdir -p "$WORK"
  in_ct "$PY tools/mtp_fetch.py fetch --out $WORK --repo $MTP_REPO"; rc=$?
  if [ $rc -ne 0 ]; then
    say "mtp_fetch exit $rc (5 offline, 6 too slow): the draft layer is left out; the model runs with --spec 2"
  else
    in_ct "$PY tools/mtp_pack.py --src $WORK --experts q8_0 --out $WORK/mtp-q8_0.gguf" || { say "FAILED: mtp_pack"; tail -5 "$LOG" | cut -c1-300; exit 1; }
    in_ct "$PY tools/mtp_rt.py --gguf $WORK/mtp-q8_0.gguf --out $PREP/mtp-rt" || { say "FAILED: mtp_rt"; tail -5 "$LOG" | cut -c1-300; exit 1; }
    rm -rf "$WORK"
  fi
fi
say "done"
df -h /home | tail -1 | tee -a "$LOG"
du -sh "$PREP" "$PACK" 2>/dev/null | tee -a "$LOG"
ls -la "$PREP" "$PREP/mtp-rt" 2>&1 | cut -c1-120 | tee -a "$LOG"
