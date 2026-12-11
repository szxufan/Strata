#!/bin/bash
# Create a Qwen4-35B-A3B service container: the same image, devices, groups, limits and repository mount as the Flash-Next container
# "strata", plus the Qwen4 model folder, and a config of this repository's root.
#
#   create-container.sh [NAME] [CONFIG] [--temporary]
#
# NAME and CONFIG default to strata-qwen4 and strata-qwen4-35b-a3b.json.  A permanent container comes back after a reboot
# (restart policy unless-stopped); a --temporary one is removed when it stops (for a test).  An existing container of the name is
# never replaced.  Both models' containers share port 8080 and the two graphics cards: one runs at a time (strata-model).
set -eu
NAME=${1:-strata-qwen4}
CONFIG=${2:-strata-qwen4-35b-a3b.json}
TEMP=${3:-}
# the model folder the container mounts: the environment's MODEL_DIR, else the UD-IQ3_XXS folder of the 2026-12-07 test
# The paths come from ~/.config/strata-model/paths (KEY=VALUE lines; another file: STRATA_MODEL_PATHS).  A key the file does
# not set is the default under the home directory.  The keys: REPO, LIB, ABLITERATED_DIR, QWEN4_IQ3_DIR, QWEN4_STRATA_DIR
# (README.md).  The read comes first: the defaults below may use what the file set.
PATHS=${STRATA_MODEL_PATHS:-$HOME/.config/strata-model/paths}
[ -r "$PATHS" ] && . "$PATHS"
REPO=${REPO:-$HOME/Strata-rocm}
QWEN4_IQ3_DIR=${QWEN4_IQ3_DIR:-$HOME/Qwen4-35B-A3B-GGUF-IQ3_XXS}                # Unsloth UD-IQ3_XXS
MODEL_DIR=${MODEL_DIR:-$QWEN4_IQ3_DIR}
if docker container inspect "$NAME" >/dev/null 2>&1; then
  echo "container $NAME already exists: not replaced"; exit 1
fi
RESTART="--restart unless-stopped"
[ "$TEMP" = "--temporary" ] && RESTART="--rm"
# shellcheck disable=SC2086
docker create --name "$NAME" $RESTART \
  --network host --ipc host \
  --device /dev/kfd --device /dev/dri \
  --group-add 44 --group-add 991 \
  --ulimit memlock=-1 \
  --security-opt label=disable \
  -e PATH=/opt/rocm/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
  -e ROCM_BUILD=7.14.0-gfx906+20260802001858 -e ROCM_PATH=/opt/rocm \
  -v "$REPO:$REPO" \
  -v "$MODEL_DIR:$MODEL_DIR" \
  -w "$REPO" \
  mixa3607/rocm-gfx906:7.14-complete \
  .venv-906/bin/python -m terminal.serve.server --engine strata --config "$CONFIG" --port 8080 >/dev/null
docker ps -a --filter "name=^$NAME\$" --format '{{.Names}}  {{.Image}}  {{.Status}}'
docker inspect "$NAME" --format "restart policy: {{.HostConfig.RestartPolicy.Name}}"
docker inspect "$NAME" --format "{{join .Config.Cmd \" \"}}" | sed "s/^.*--config /config: /"
