#!/bin/bash
# Prepare the abliterated Qwen4-35B-A3B GGUF for the engine the way the installer prepares Unsloth's files: the 40-block trunk view
# (tools/qwen4_split_gguf.py: the file's own MTP block blk.40 and its n-gram table are left out of it), the pack (tools/iq_pack.py
# --compat-bf16), the uniform expert profile and the draft layer's runtime.
#
# The file is one GGUF that holds everything: 40 trunk layers, the MTP head (blk.40, Q5_K) and the 11.5 GB n-gram table
# (per_layer_token_embd.weight, IQ4_NL).  Its tensor names and metadata are those of Unsloth's two-shard files (checked with
# tools/qwen4_intake.py on 2026-12-09: no blockers), so the same tools apply.  The engine reads the n-gram table from the original
# file (--ple-gguf), so that file stays where it is.
#
# The draft layer's runtime is the one the installer's BF16 route built for the IQ3_XXS stand-in (the drafter's weights come from
# the official Qwen repository, not from the model file, so it serves this file too): it is copied, not linked, so this install does
# not depend on the other folder.  The file's own MTP head is Q5_K, which tools/mtp_qwen4_rt.py does not read (it takes the Q8_0
# sidecar), so it is not used.
#
# The tools run in a throwaway ROCm container as the user (the user who runs it).  Each step is skipped when its output is already there.
set -u
# The paths come from ~/.config/strata-model/paths (KEY=VALUE lines; another file: STRATA_MODEL_PATHS).  A key the file does
# not set is the default under the home directory.  The keys: REPO, LIB, ABLITERATED_DIR, QWEN4_IQ3_DIR, QWEN4_STRATA_DIR
# (README.md).  The read comes first: the defaults below may use what the file set.
PATHS=${STRATA_MODEL_PATHS:-$HOME/.config/strata-model/paths}
[ -r "$PATHS" ] && . "$PATHS"
D=${ABLITERATED_DIR:-$HOME/Qwen4-35B-A3B-abliterated-GGUF}               # the abliterated model folder
REPO=${REPO:-$HOME/Strata-rocm}
QWEN4_IQ3_DIR=${QWEN4_IQ3_DIR:-$HOME/Qwen4-35B-A3B-GGUF-IQ3_XXS}   # Unsloth UD-IQ3_XXS: the draft layer and the picture encoder
FILE=Qwen4-35B-A3B-abliterated-Mix-33G.gguf
SRC=$D/$FILE
PREP=$D/prepared
TRUNK=$PREP/trunk40-abliterated-mix-33g.gguf
PACK=$REPO/packs/qwen4-abliterated-mix-33g
MTP_FROM=$QWEN4_IQ3_DIR/prepared/mtp-rt
MMPROJ_FROM=$QWEN4_IQ3_DIR/mmproj-BF16.gguf      # Unsloth's picture encoder (the official one; this file has none)
IMG=mixa3607/rocm-gfx906:7.14-complete
LOG=$D/prepare-abliterated.log
PY=$REPO/.venv-906/bin/python

mkdir -p "$PREP"
: > "$LOG"
say() { echo "$(date '+%F %H:%M:%S') $*" | tee -a "$LOG"; }
in_ct() {   # run a shell snippet in the throwaway container, as the user
  docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp/home -e PYTHONDONTWRITEBYTECODE=1 \
    -v "$REPO:$REPO" -v "$D:$D" -w "$REPO/terminal" "$IMG" bash -c "mkdir -p /tmp/home; $1" >> "$LOG" 2>&1
}

[ -f "$D/SHA256OK" ] || { say "the download is not verified yet (no SHA256OK in $D): not preparing"; exit 1; }
if [ ! -s "$TRUNK" ] || [ "$TRUNK" -ot "$SRC" ]; then
  say "step 1/4 trunk view -> $TRUNK"
  rm -f "$TRUNK"
  in_ct "$PY tools/qwen4_split_gguf.py --gguf $SRC --out $TRUNK" || { say "FAILED: trunk view"; tail -5 "$LOG" | cut -c1-300; exit 1; }
fi
say "trunk view: $(stat -c %s "$TRUNK") bytes"
if [ ! -f "$PACK/native_experts.txt" ] || [ ! -f "$PACK/tokenizer/vocab.json" ]; then
  say "step 2/4 pack -> $PACK"
  rm -rf "$PACK"
  in_ct "$PY tools/iq_pack.py --gguf $TRUNK --out $PACK --compat-bf16" || { say "FAILED: pack"; tail -5 "$LOG" | cut -c1-300; exit 1; }
fi
ls "$PACK/tokenizer" 2>/dev/null | tr '\n' ' ' | tee -a "$LOG"; echo
say "step 3/4 expert profile"
[ -f "$PREP/expert-profile-40x256.bin" ] || in_ct "$PY -c \"from strata_control import qwen4_family; qwen4_family.write_uniform_profile('$PREP/expert-profile-40x256.bin')\"" \
  || { say "FAILED: profile"; tail -5 "$LOG" | cut -c1-300; exit 1; }
say "step 4/4 draft layer runtime and picture encoder"
[ -f "$PREP/mtp-rt/dense.bin" ] || { rm -rf "$PREP/mtp-rt"; cp -r "$MTP_FROM" "$PREP/mtp-rt" || { say "FAILED: copying the draft layer"; exit 1; }; }
[ -f "$D/mmproj-BF16.gguf" ] || cp "$MMPROJ_FROM" "$D/mmproj-BF16.gguf" || { say "FAILED: copying the picture encoder"; exit 1; }
say "done"
df -h /home | tail -1 | tee -a "$LOG"
du -sh "$PREP" "$PACK" 2>/dev/null | tee -a "$LOG"
