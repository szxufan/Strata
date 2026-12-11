#!/bin/bash
# A Qwen4 config tried for a moment in a temporary container (removed when it stops; not in strata-model).
#
#   temp-model.sh start CONFIG   stop whichever model container runs, start CONFIG's temporary container, wait until it is loaded
#   temp-model.sh stop           stop the temporary container
#   temp-model.sh info           the engine's slot, expert-cache and free-VRAM lines of the temporary container
set -u
# The paths come from ~/.config/strata-model/paths (KEY=VALUE lines; another file: STRATA_MODEL_PATHS).  A key the file does
# not set is the default under the home directory.  The keys: REPO, LIB, ABLITERATED_DIR, QWEN4_IQ3_DIR, QWEN4_STRATA_DIR
# (README.md).  The read comes first: the defaults below may use what the file set.
PATHS=${STRATA_MODEL_PATHS:-$HOME/.config/strata-model/paths}
[ -r "$PATHS" ] && . "$PATHS"
LIB=${LIB:-$HOME/.local/lib/strata-model}
REPO=${REPO:-$HOME/Strata-rocm}
D=${ABLITERATED_DIR:-$HOME/Qwen4-35B-A3B-abliterated-GGUF}               # the abliterated model folder
NAME=strata-qwen4-temp
MODEL_DIR=${MODEL_DIR:-$D}
alive() { [ -r "$1" ] && kill -0 "$(cat "$1")" 2>/dev/null; }

case "${1:-}" in
  start)
    CONFIG=${2:?config}
    for c in strata strata-qwen4 strata-qwen4-2gpu strata-qwen4-abliterated strata-qwen4-abliterated-1m strata-qwen4-abliterated-1m-2gpu; do
      [ "$(docker inspect "$c" --format '{{.State.Status}}' 2>/dev/null | tr -d '[:space:]')" = running ] && { echo "stopping $c"; docker stop -t 120 "$c" >/dev/null; }
    done
    MODEL_DIR="$MODEL_DIR" bash "$LIB/create-container.sh" "$NAME" "$CONFIG" --temporary >/dev/null || exit 1
    rm -f "$REPO/$(basename "${CONFIG%.json}").log"
    docker start "$NAME" >/dev/null || { echo "could not start $NAME"; exit 1; }
    for i in $(seq 1 240); do
      h=$(curl -s -m 3 http://127.0.0.1:8080/health 2>/dev/null)
      [ "${h#*\"loaded\": true}" != "$h" ] && { echo "loaded after $((i * 5)) s: $(echo "$h" | cut -c1-200)"; exit 0; }
      [ "$(docker inspect "$NAME" --format '{{.State.Status}}' 2>/dev/null | tr -d '[:space:]')" = running ] || break
      sleep 5
    done
    echo "the temporary container is not serving:"; docker logs --tail 25 "$NAME" 2>&1 | cut -c1-240; exit 1 ;;
  stop)
    docker stop -t 120 "$NAME" >/dev/null 2>&1; docker rm -f "$NAME" >/dev/null 2>&1
    [ -d "$REPO/conversation-spill" ] && find "$REPO/conversation-spill" -maxdepth 1 -mindepth 1 -type d -empty -delete 2>/dev/null
    echo "the temporary container is gone" ;;
  info)
    L=$REPO/$(basename "${2:?config}" .json).log
    grep -n -i -E 'batch|slot [0-9]|slots\(|every expert|of the experts|expert cache [0-9]+ slots|VRAM free|were free|layer split: (CUDA[01] runs|layers)|draft|WARNING|session is up' "$L" | grep -v -i -E 'expert-pool|CPU pool|cache slots \(' | cut -c1-250 ;;
  *) echo "usage: $0 start CONFIG | stop | info CONFIG" >&2; exit 2 ;;
esac
