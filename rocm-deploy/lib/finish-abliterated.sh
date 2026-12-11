#!/bin/bash
# What follows the download of the abliterated Qwen4-35B-A3B GGUF, by itself: wait until the file's SHA-256 is verified, prepare
# the model for the engine, write its run config and create its container (not started).  Nothing here stops or starts a serving
# container: "strata-model abliterated" switches to it when you want it.  Start it with abliterated-download.sh start.
set -u
# The paths come from ~/.config/strata-model/paths (KEY=VALUE lines; another file: STRATA_MODEL_PATHS).  A key the file does
# not set is the default under the home directory.  The keys: REPO, LIB, ABLITERATED_DIR, QWEN4_IQ3_DIR, QWEN4_STRATA_DIR
# (README.md).  The read comes first: the defaults below may use what the file set.
PATHS=${STRATA_MODEL_PATHS:-$HOME/.config/strata-model/paths}
[ -r "$PATHS" ] && . "$PATHS"
LIB=${LIB:-$HOME/.local/lib/strata-model}
D=${ABLITERATED_DIR:-$HOME/Qwen4-35B-A3B-abliterated-GGUF}               # the abliterated model folder
REPO=${REPO:-$HOME/Strata-rocm}
IMG=mixa3607/rocm-gfx906:7.14-complete
FILE=Qwen4-35B-A3B-abliterated-Mix-33G.gguf
PREP=$D/prepared
TRUNK=$PREP/trunk40-abliterated-mix-33g.gguf
PACKTAG=qwen4-abliterated-mix-33g
CFG=strata-qwen4-35b-a3b-abliterated.json
LOG=$D/finish-abliterated.log
echo $$ > "$D/finish-abliterated.pid"

say() { echo "$(date '+%F %H:%M:%S') $*" | tee -a "$LOG"; }
fail() { say "$*: see $D/prepare-abliterated.log and $D/finish-abliterated.log"; exit 1; }

say "waiting for the download (SHA256OK in $D)"
while [ ! -f "$D/SHA256OK" ]; do
  if [ -f "$D/SHA256BAD" ]; then say "the download finished, but its SHA-256 does not match the repository's: the file is not used"; exit 1; fi
  sleep 60
done
say "the download is verified ($(cat "$D/SHA256OK"))"

bash "$LIB/prepare-abliterated.sh" || fail "preparing the model failed"
[ -f "$PREP/mtp-rt/dense.bin" ] && [ -f "$D/mmproj-BF16.gguf" ] || fail "a prepared file is missing"

if [ ! -f "$REPO/$CFG" ]; then
  say "writing the run config $CFG"
  docker run --rm -i -u "$(id -u):$(id -g)" -e HOME=/tmp -e REPO="$REPO" -e PYTHONDONTWRITEBYTECODE=1 -v "$REPO:$REPO" -v "$D:$D" -w "$REPO/terminal" "$IMG" \
      "$REPO/.venv-906/bin/python" - < "$LIB/make_qwen4_config.py" \
      --out "$CFG" --model-name qwen4-35b-a3b-abliterated-mix-33g \
      --trunk "$TRUNK" --ple "$D/$FILE" --pack "packs/$PACKTAG" --profile "$PREP/expert-profile-40x256.bin" \
      --tokenizer "packs/$PACKTAG/tokenizer" --mtp-rt "$PREP/mtp-rt" \
      --vision-exe build-vision-v0228/bin/strata-vision --mmproj "$D/mmproj-BF16.gguf" --gpu 0 >> "$LOG" 2>&1 \
      || fail "writing the run config failed"
fi
[ -f "$REPO/$CFG" ] || fail "the run config was not written"
if ! docker container inspect strata-qwen4-abliterated >/dev/null 2>&1; then
  say "creating the container strata-qwen4-abliterated (not started)"
  MODEL_DIR="$D" bash "$LIB/create-container.sh" strata-qwen4-abliterated "$CFG" >> "$LOG" 2>&1 || fail "creating the container failed"
fi
say "done: the model is prepared and its container exists.  \"strata-model abliterated\" switches to it (it stops the serving model)."
