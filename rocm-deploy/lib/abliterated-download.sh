#!/bin/bash
# The download of the abliterated Qwen4-35B-A3B GGUF, and what follows it by itself.
#
#   abliterated-download.sh            how the download is going
#   abliterated-download.sh start      start the download (it continues where it stopped) and the follow-up, if they do not run
#   abliterated-download.sh stop       stop both
#
# The download: slow_fetch.py fetches the file in 256 KiB pieces over parallel connections and writes each piece into the file as it
# arrives; the start of the file comes first.  When the last piece is there it checks the file's SHA-256 against the repository's
# listing and writes SHA256OK.  Which way the pieces travel is chosen by whether a proxy is set in $D/proxy.txt (one line,
# socks5h://HOST:PORT):
#   with the proxy:  huggingface.co itself, over the proxy, 24 connections
#   without:         the hf-mirror.com mirror, directly, 96 connections (this network gives one connection only a few kilobytes a
#                    second).  A file that was started one way continues the other way: the pieces do not depend on the way.
# The account's token is read by slow_fetch.py from ~/.cache/huggingface/token each time the signed address is asked for; it is in
# no file here and on no command line.
# The follow-up (finish-abliterated.sh, started with the download): waits for SHA256OK, prepares the model for the engine, writes
# its run config, creates its container (not started) and adds "abliterated" to strata-model.  After a reboot run "start" again.
set -u
# The paths come from ~/.config/strata-model/paths (KEY=VALUE lines; another file: STRATA_MODEL_PATHS).  A key the file does
# not set is the default under the home directory.  The keys: REPO, LIB, ABLITERATED_DIR, QWEN4_IQ3_DIR, QWEN4_STRATA_DIR
# (README.md).  The read comes first: the defaults below may use what the file set.
PATHS=${STRATA_MODEL_PATHS:-$HOME/.config/strata-model/paths}
[ -r "$PATHS" ] && . "$PATHS"
LIB=${LIB:-$HOME/.local/lib/strata-model}
D=${ABLITERATED_DIR:-$HOME/Qwen4-35B-A3B-abliterated-GGUF}               # the abliterated model folder
FILE=Qwen4-35B-A3B-abliterated-Mix-33G.gguf
SIZE=33102024960
SHA=3f21677a16d5177a5901701cd7f86680972b84541fdc41d906e1d90dd3538811     # the repository listing's LFS oid (2026-12-09)
REPO=orcarouter/Qwen4-35B-A3B-abliterated-GGUF
REV=b2a21ecd9c38ee6ce71a56015c21cadd74d0a40a
PROXY=""
[ -s "$D/proxy.txt" ] && PROXY=$(head -1 "$D/proxy.txt" | tr -d '[:space:]')
WORKERS_PROXY=${WORKERS_PROXY:-24}     # connections over the proxy (measured 2026-12-09: 24 gave 4-8 MB/s)
WORKERS_DIRECT=${WORKERS_DIRECT:-96}   # connections without one

alive() { [ -r "$1" ] && kill -0 "$(cat "$1")" 2>/dev/null; }

start_download() {
  if alive "$D/slow-fetch.pid"; then echo "the download already runs (pid $(cat "$D/slow-fetch.pid"))"; return; fi
  mkdir -p "$D"
  local args=(--repo "$REPO" --rev "$REV" --file "$FILE" --size "$SIZE" --sha256 "$SHA" --out "$D")
  if [ -n "$PROXY" ]; then
    echo "the way: huggingface.co over the proxy $PROXY, $WORKERS_PROXY connections"
    args+=(--proxy "$PROXY" --mirror https://huggingface.co --workers "$WORKERS_PROXY")
  else
    echo "the way: the hf-mirror.com mirror, directly, $WORKERS_DIRECT connections (no proxy in $D/proxy.txt)"
    args+=(--mirror https://hf-mirror.com --workers "$WORKERS_DIRECT")
  fi
  # exec: the subshell becomes the downloader, so no shell is left behind holding the caller's output (a pipe would wait for it)
  ( cd "$D" && exec setsid nohup python3 "$LIB/slow_fetch.py" "${args[@]}" > "$D/slow-fetch.out" 2>&1 < /dev/null ) > /dev/null 2>&1 &
  sleep 3
  echo "download started (pid $(cat "$D/slow-fetch.pid" 2>/dev/null))"
}
start_followup() {
  if alive "$D/finish-abliterated.pid"; then echo "the follow-up already waits (pid $(cat "$D/finish-abliterated.pid"))"; return; fi
  [ -f "$D/SHA256OK" ] && echo "note: the download is already verified; the follow-up runs its steps now"
  ( cd "$D" && exec setsid nohup bash "$LIB/finish-abliterated.sh" > "$D/finish-abliterated.out" 2>&1 < /dev/null ) > /dev/null 2>&1 &
  sleep 1
}
stop_one() {   # name pidfile
  if alive "$2"; then local p; p=$(cat "$2"); kill "$p"; for i in $(seq 1 90); do kill -0 "$p" 2>/dev/null || break; sleep 1; done; echo "$1 stopped"; fi
}

case "${1:-status}" in
  start) start_download; start_followup ;;
  stop) stop_one "the follow-up" "$D/finish-abliterated.pid"; stop_one "the download" "$D/slow-fetch.pid" ;;
  status|"")
    if alive "$D/slow-fetch.pid"; then
      p=$(cat "$D/slow-fetch.pid")
      if ps -o args= -p "$p" | grep -q -- '--proxy'; then way="over the proxy"; else way="directly"; fi
      echo "download: running ($way, pid $p, started $(ps -o lstart= -p "$p" | cut -c1-40), $(grep -c 'signed address' "$D/slow-fetch.log") address renewals in the log)"
      grep -E '^.{19} +[0-9.]+%' "$D/slow-fetch.log" 2>/dev/null | tail -1 | cut -c1-110
      [ -f "$D/SHA256OK" ] && echo "SHA-256: OK ($(cat "$D/SHA256OK"))"
    else
      if [ -f "$D/SHA256OK" ]; then echo "download: finished and verified ($(cat "$D/SHA256OK"))"
      elif [ -f "$D/SHA256BAD" ]; then echo "download: finished, but its SHA-256 does NOT match (see SHA256BAD)"
      elif [ -f "$D/slow-fetch.state.json" ]; then echo "download: stopped at $(python3 -c "import json; s = json.load(open('$D/slow-fetch.state.json')); print('%.2f%% (%d of %d pieces)' % (100.0 * s['pieces'] * s['piece'] / s['size'], s['pieces'], len(s['done'])))")"
      else echo "download: not started"; fi
      echo "the way it would take now: $([ -n "$PROXY" ] && echo "over the proxy $PROXY" || echo "directly, the hf-mirror.com mirror")"
    fi
    if alive "$D/finish-abliterated.pid"; then echo "follow-up: waiting/running (pid $(cat "$D/finish-abliterated.pid"))"; else echo "follow-up: not running"; fi
    tail -2 "$D/finish-abliterated.log" 2>/dev/null | cut -c1-150
    ;;
  *) echo "usage: $0 [start|stop|status]" >&2; exit 2 ;;
esac
