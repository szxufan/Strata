#!/usr/bin/env python3
"""slow_fetch.py - one Hugging Face file, fetched in small parallel ranges over a path that gives a single connection only a few
kilobytes a second.

    python3 slow_fetch.py --repo R --rev REV --file F --size BYTES --sha256 HEX --out DIR [--workers 96] [--piece 262144]
                         [--proxy socks5h://HOST:PORT --mirror https://huggingface.co --workers 16]

How it works
  * The mirror's resolve address, asked with the account's token, answers with a signed address on the repository's CDN that is good
    for an hour.  The token is read from ~/.cache/huggingface/token at each ask and is never written anywhere.
  * Each worker keeps one connection to that CDN and asks for the next unfinished piece in file order, so the start of the file (the
    GGUF header) arrives first.  A piece is written at its offset only when it is whole; a restart repeats the pieces that were not.
  * The file is created at its full size (sparse) in DIR.  DIR/slow-fetch.log gets a line a minute, DIR/slow-fetch.state.json the
    finished pieces, DIR/slow-fetch.pid the process.  At the end the file's SHA-256 is compared with the repository's listing and
    DIR/SHA256OK (or DIR/SHA256BAD) is written.
  * --proxy: every connection is made through a SOCKS5 proxy (the proxy resolves the names: socks5h), and the resolve address is
    asked through it with curl (the token on curl's standard input).  Through a proxy, huggingface.co itself is the mirror.
Stop it with:  kill "$(cat DIR/slow-fetch.pid)"   - and start it again with the same command to continue.
"""
import argparse
import hashlib
import http.client
import json
import os
import signal
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--repo", required=True)
ap.add_argument("--rev", required=True)
ap.add_argument("--file", required=True)
ap.add_argument("--size", type=int, required=True)
ap.add_argument("--sha256", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--workers", type=int, default=96)
ap.add_argument("--piece", type=int, default=256 * 1024)
ap.add_argument("--mirror", default="https://hf-mirror.com")
ap.add_argument("--proxy", default="", help="socks5h://HOST:PORT: every connection and the resolve request go through it")
a = ap.parse_args()

SIZE, PIECE = a.size, a.piece
N = -(-SIZE // PIECE)
DATA = os.path.join(a.out, a.file)
STATE = os.path.join(a.out, "slow-fetch.state.json")
LOG = os.path.join(a.out, "slow-fetch.log")
PID = os.path.join(a.out, "slow-fetch.pid")
TOKEN_FILE = os.path.expanduser("~/.cache/huggingface/token")
RESOLVE = "%s/%s/resolve/%s/%s" % (a.mirror, a.repo, a.rev, urllib.parse.quote(a.file))

os.makedirs(a.out, exist_ok=True)
log_lock = threading.Lock()


def say(*parts):
    with log_lock:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + " ".join(str(p) for p in parts) + "\n")


# ---------------------------------------------------------------- the pieces
done = bytearray(N)                 # 1 when the piece is written
done_bytes = 0
lock = threading.Lock()
cursor = 0                          # the next piece to hand out
stop = False
wake = threading.Event()              # set by the signal handler and by the last worker to end: the main loop wakes at once
active = [0]                          # workers still running


def next_piece():
    global cursor
    with lock:
        while cursor < N and done[cursor]:
            cursor += 1
        if cursor >= N:
            return None
        i = cursor
        cursor += 1
        return i


def load_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError):
        return False
    if s.get("piece") != PIECE or s.get("size") != SIZE or len(s.get("done") or "") != N:
        return False
    global done, done_bytes
    done = bytearray(1 if ch == "1" else 0 for ch in s["done"])
    done_bytes = sum(done) * PIECE
    if done[-1]:
        done_bytes -= PIECE - (SIZE - (N - 1) * PIECE)
    return True


def save_state():
    with lock:
        text = "".join("1" if x else "0" for x in done)
        n = sum(done)
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"piece": PIECE, "size": SIZE, "done": text, "pieces": n}, f)
    os.replace(tmp, STATE)


if load_state():
    say("continuing: %d of %d pieces are there (%.1f MiB)" % (sum(done), N, done_bytes / 2**20))
else:
    say("starting: %d pieces of %d KiB, %d workers" % (N, PIECE // 1024, a.workers))
fd = os.open(DATA, os.O_RDWR | os.O_CREAT, 0o666)
os.ftruncate(fd, SIZE)

# ---------------------------------------------------------------- the signed address
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


opener = urllib.request.build_opener(NoRedirect)
url_lock = threading.Lock()
url_state = {"time": 0.0, "host": "", "path": "", "expires": 0.0}


def signed(force=False):
    """(host, path with query, expiry time) of the CDN address; asked again when it is older than 45 minutes."""
    with url_lock:
        if not force and url_state["time"] + 45 * 60 > time.time():
            return url_state["host"], url_state["path"], url_state["expires"]
        with open(TOKEN_FILE, "rb") as f:
            token = f.read().decode("utf-8", "replace").strip()
        if a.proxy:
            # curl asks through the proxy; the token is on curl's standard input (never on a command line)
            done = subprocess.run(["curl", "-s", "-x", a.proxy, "-H", "@-", "-I", "-m", "60", RESOLVE],
                                  input=("Authorization: Bearer " + token + "\n").encode("utf-8"), capture_output=True, timeout=90)
            head = done.stdout.decode("utf-8", "replace")
            loc = next((line.split(":", 1)[1].strip() for line in head.splitlines() if line.lower().startswith("location:")), "")
            status = next((line.strip() for line in head.splitlines() if line.startswith("HTTP/")), "no answer")
            if not loc:
                raise OSError("the resolve address did not redirect (%s)" % status[:40])
        else:
            req = urllib.request.Request(RESOLVE, headers={"Authorization": "Bearer " + token, "User-Agent": "strata-slow-fetch"})
            try:
                opener.open(req, timeout=60)
                raise OSError("the mirror did not redirect")
            except urllib.error.HTTPError as e:
                if e.code not in (301, 302, 303, 307, 308) or not e.headers.get("Location"):
                    raise OSError("the mirror answered HTTP %d" % e.code)
                loc = e.headers.get("Location")
        u = urllib.parse.urlsplit(loc)
        q = urllib.parse.parse_qs(u.query)
        exp = float((q.get("Expires") or q.get("expires") or ["0"])[0]) or time.time() + 3600
        url_state.update(time=time.time(), host=u.hostname, path=u.path + ("?" + u.query if u.query else ""), expires=exp)
        say("signed address on %s, good until %s" % (u.hostname, time.strftime("%H:%M:%S", time.localtime(exp)) if exp else "?"))
        return url_state["host"], url_state["path"], url_state["expires"]


# ---------------------------------------------------------------- the workers
def recv_exact(sock, n):
    data = bytearray()
    while len(data) < n:
        chunk = sock.recv(n - len(data))
        if not chunk:
            raise ConnectionError("the proxy closed the connection")
        data += chunk
    return bytes(data)


def socks_connect(proxy, host, port, timeout):
    """A connected socket to host:port through a SOCKS5 proxy with no authentication ("socks5h": the proxy resolves the name)."""
    scheme, _, rest = proxy.partition("://")
    if scheme not in ("socks5h", "socks5"):
        raise ValueError("%s is not a socks5 proxy" % proxy)
    phost, _, pport = rest.rpartition(":")
    sock = socket.create_connection((phost.strip("[]"), int(pport)), timeout=timeout)
    try:
        sock.settimeout(timeout)
        sock.sendall(b"\x05\x01\x00")                         # version 5, one method: no authentication
        if recv_exact(sock, 2) != b"\x05\x00":
            raise ConnectionError("the proxy did not accept a connection without authentication")
        name = host.encode("idna")
        sock.sendall(b"\x05\x01\x00\x03" + bytes([len(name)]) + name + struct.pack(">H", port))
        reply = recv_exact(sock, 4)
        if reply[1] != 0:
            raise ConnectionError("the proxy could not connect to %s (reply %d)" % (host, reply[1]))
        if reply[3] == 1:
            recv_exact(sock, 4)
        elif reply[3] == 4:
            recv_exact(sock, 16)
        else:
            recv_exact(sock, recv_exact(sock, 1)[0])
        recv_exact(sock, 2)
        return sock
    except Exception:
        sock.close()
        raise


def new_connection(host):
    """An HTTPS connection to the CDN host, through the proxy when there is one."""
    conn = http.client.HTTPSConnection(host, timeout=40)
    if a.proxy:
        raw = socks_connect(a.proxy, host, 443, 40)
        try:
            conn.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=host)
        except Exception:
            raw.close()
            conn.close()
            raise
    return conn


def worker(wid):
    global done_bytes
    conn = None
    host = path = None
    exp = 0.0
    fails = 0
    while not stop:
        idx = next_piece()
        if idx is None:
            return
        start = idx * PIECE
        end = min(start + PIECE, SIZE) - 1
        data = bytearray()
        while True:
            if stop:
                return
            try:
                if conn is None or time.time() > exp - 240:
                    if conn is not None:
                        conn.close()
                    host, path, exp = signed()
                    conn = new_connection(host)
                first = start + len(data)
                conn.request("GET", path, headers={"Host": host, "Range": "bytes=%d-%d" % (first, end),
                                                   "User-Agent": "strata-slow-fetch", "Connection": "keep-alive"})
                resp = conn.getresponse()
                if resp.status == 403:                               # the signed address expired: ask for another
                    raise ConnectionError("403 from the CDN (the signed address expired)")
                if resp.status != 206:
                    raise ConnectionError("HTTP %d for a range request" % resp.status)
                want = end - first + 1
                got = 0
                while got < want:
                    chunk = resp.read(min(32768, want - got))
                    if not chunk:
                        raise ConnectionError("the answer ended early")
                    data += chunk
                    got += len(chunk)
                fails = 0
                break
            except (OSError, ValueError, http.client.HTTPException, socket.timeout) as e:
                try:
                    if conn is not None:
                        conn.close()
                except Exception:
                    pass
                conn = None
                if "403" in str(e):                                 # the signed address is no good: the next try asks for another
                    with url_lock:
                        url_state["time"] = 0.0
                fails += 1
                if fails == 1 or fails % 20 == 0:
                    say("worker %d: piece %d failed (%s: %s), retrying" % (wid, idx, type(e).__name__, str(e)[:80]))
                time.sleep(min(30, fails))
        os.pwrite(fd, bytes(data), start)
        with lock:
            done[idx] = 1
            done_bytes += len(data)


def stop_all(signum, frame):
    global stop
    stop = True
    wake.set()
    say("stopping on signal %d" % signum)


signal.signal(signal.SIGTERM, stop_all)
signal.signal(signal.SIGINT, stop_all)
with open(PID, "w") as f:
    f.write(str(os.getpid()) + "\n")

def run_worker(wid):
    try:
        worker(wid)
    finally:
        # the last worker to end wakes the main loop, so the last piece does not wait for the next minute
        with lock:
            active[0] -= 1
            last = active[0] == 0
        if last:
            wake.set()


active[0] = a.workers
threads = [threading.Thread(target=run_worker, args=(i,), daemon=True) for i in range(a.workers)]
last_bytes, last_save = done_bytes, time.time()
for t in threads:
    t.start()
while True:
    wake.wait(60)
    wake.clear()
    if stop:
        break
    with lock:
        now_bytes = done_bytes
        ended = active[0] == 0
    rate = (now_bytes - last_bytes) / max(1.0, time.time() - last_save)
    left = SIZE - now_bytes
    say("%6.2f%%  %8.1f of %.1f MiB  %6.1f KB/s  eta %s" % (
        100.0 * now_bytes / SIZE, now_bytes / 2**20, SIZE / 2**20, rate / 1000,
        ("%.1f h" % (left / rate / 3600)) if rate > 0 else "-"))
    last_bytes, last_save = now_bytes, time.time()
    save_state()
    if ended:
        break
save_state()
if stop:
    say("stopped: %.1f MiB are there" % (done_bytes / 2**20))
    sys.exit(0)
if sum(done) < N:
    say("ended with %d pieces missing" % (N - sum(done)))
    sys.exit(1)
os.fsync(fd)
say("every piece is there: checking the SHA-256")
h = hashlib.sha256()
with open(DATA, "rb") as f:
    while True:
        b = f.read(16 << 20)
        if not b:
            break
        h.update(b)
got = h.hexdigest()
ok = got == a.sha256.lower()
say("SHA-256 %s: %s" % ("OK" if ok else "MISMATCH", got))
with open(os.path.join(a.out, "SHA256OK" if ok else "SHA256BAD"), "w") as f:
    f.write(got + "\n")
sys.exit(0 if ok else 2)
