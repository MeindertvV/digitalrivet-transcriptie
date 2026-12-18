"""The worker: does the work orders of the server's desk on any machine (owner, 11-12: "Zorg dus dat ik met een
claude cloud sessie ook kan werken of met mijn eigen gehuurde vm").

One file, standard library only, so a machine needs nothing else to begin: a Claude cloud session finds it in the
repo digitalrivet-transcriptie, a rented VM fetches it from the desk itself:

  curl -fsS -H "Authorization: Bearer $WERK_SECRET" https://calvintomoor.com/api/werk/werker.py -o werker.py
  python3 werker.py --taken zwartwit,edities --blijf

Per order: the code of the commit the order names (fetched from the desk once and kept, its pip requirements
installed once), the input (a public PDF checked against its sha256, or the order's package), then
`python ops/cloud/werk.py doe <taak>` of that code, while the order is kept alive at the desk every five minutes. Its
output goes back as one tar.gz with its sha256; the server checks it before anything is put in the live data. An order
that cannot be done is reported with the reason (exit code 3 of werk.py doe: "niet ...", never to be tried again).

  --taken a,b      which tasks, in this order of preference (default: all that this machine can do)
  --blijf          with nothing to do, ask again every five minutes (else stop)
  --parallel N     N orders at a time (default 1; a big PDF or edition takes a GB or two)
  --max N          stop after N orders
  --werker NAME    the name the desk keeps (default: the host's)
  --map DIR        where the code and the orders go (default ~/.cache/werk)

WERK_SECRET (or the older ZW_SECRET) is the desk's key; WERK_URL the desk (default https://calvintomoor.com/api/werk/).
Tasks that ask a model (herlezen, proef_ocr) go through the `claude` of this machine's subscription, with Haiku only:
without `claude` on the PATH they are not asked for.
"""

import argparse
import hashlib
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

URL = os.environ.get("WERK_URL", "https://calvintomoor.com/api/werk/")
UA = "digitalrivet-werker/1.0"      # Cloudflare refuses Python's own User-Agent
ALL = ["edities", "zwartwit", "proef_ocr", "herlezen"]
MODEL_TASKS = {"proef_ocr", "herlezen"}
KEEP_ALIVE = 300
RETRY = (502, 503, 504, 520, 521, 522, 523, 524)
lock = threading.Lock()


def say(*args):
    with lock:
        print(time.strftime("%H:%M:%S"), *args, flush=True)


class Desk:
    def __init__(self, url, secret):
        self.url = url.rstrip("/") + "/"
        self.secret = secret

    def call(self, method, path, data=None, headers=None, timeout=120, to=None):
        """(status, JSON or bytes); network trouble and a busy Cloudflare are tried again, any other answer returned.
        With to=: the body is streamed into that file."""
        h = {"Authorization": "Bearer " + self.secret, "User-Agent": UA}
        h.update(headers or {})
        for attempt in range(6):
            if hasattr(data, "seek"):
                data.seek(0)
            try:
                req = urllib.request.Request(self.url + path, data=data, method=method, headers=h)
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    if to is not None:
                        with open(to, "wb") as f:
                            shutil.copyfileobj(r, f, 1 << 20)
                        return r.status, None
                    body = r.read()
                    kind = r.headers.get("Content-Type", "")
                    return r.status, (json.loads(body or b"{}") if "json" in kind else body)
            except urllib.error.HTTPError as e:
                if e.code not in RETRY:
                    try:
                        return e.code, json.loads(e.read() or b"{}")
                    except ValueError:
                        return e.code, {}
            except (urllib.error.URLError, OSError, TimeoutError):
                pass
            time.sleep(min(300, 20 * (attempt + 1)))
        return 0, {"error": "geen verbinding met het loket"}

    def post(self, path, body):
        return self.call("POST", path, json.dumps(body).encode(), {"Content-Type": "application/json"})


def fetch(url, to: Path, sha=None):
    """A public file (a PDF) into to, checked against its sha256."""
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            h = hashlib.sha256()
            with urllib.request.urlopen(req, timeout=300) as r, open(to, "wb") as f:
                for block in iter(lambda: r.read(1 << 20), b""):
                    h.update(block)
                    f.write(block)
            if sha and h.hexdigest() != sha:
                raise ValueError("invoer veranderd: de sha256 van %s klopt niet" % to.name)
            return
        except (urllib.error.URLError, OSError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(30)


def unpack(blob_or_file, into: Path):
    into.mkdir(parents=True, exist_ok=True)
    src = tarfile.open(fileobj=io.BytesIO(blob_or_file)) if isinstance(blob_or_file, bytes) else tarfile.open(blob_or_file)
    with src as t:
        t.extractall(into, filter="data")


def code_for(desk: Desk, commit, home: Path):
    """The folder with the code of commit, fetched once; its requirements installed once per version of that list."""
    d = home / "code" / commit
    if not (d / ".klaar").exists():
        tmp = home / "code" / (commit + ".tar.gz")
        tmp.parent.mkdir(parents=True, exist_ok=True)
        code, said = desk.call("GET", "code/%s.tar.gz" % commit, to=tmp, timeout=600)
        if code != 200:
            raise RuntimeError("de code van %s niet gekregen: %s %s" % (commit, code, said))
        shutil.rmtree(d, ignore_errors=True)
        unpack(tmp, d)
        tmp.unlink()
        (d / ".klaar").touch()
        for old in sorted((home / "code").iterdir(), key=lambda p: p.stat().st_mtime)[:-6]:   # keep the last few
            if old.is_dir() and old != d:
                shutil.rmtree(old, ignore_errors=True)
    req = d / "ops" / "cloud" / "werk_requirements.txt"
    if req.exists():
        mark = home / ("pip-" + hashlib.sha256(req.read_bytes()).hexdigest()[:16])
        if not mark.exists():
            say("pip install -r", req.name)
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", str(req)], check=True)
            mark.touch()
    return d


def keep_alive(desk, task, bon, token, stop: threading.Event):
    while not stop.wait(KEEP_ALIVE):
        code, said = desk.post("%s/%s/nog" % (task, bon), {"token": token})
        if code == 409:
            say(task, bon, "het loket gaf de bon aan een ander")
            return


def pack(folder: Path) -> Path:
    out = folder.with_name(folder.name + ".tar.gz")
    with tarfile.open(out, "w:gz") as t:
        for p in sorted(folder.rglob("*")):
            if p.is_file():
                t.add(p, arcname=str(p.relative_to(folder)))
    return out


def one(desk: Desk, order, home: Path):
    """Do one order; returns what happened, in a few words."""
    task, bon, token = order["taak"], order["bon"], order["token"]
    work = home / "bonnen" / ("%s-%s" % (task, bon))
    shutil.rmtree(work, ignore_errors=True)
    inp, out = work / "in", work / "uit"
    inp.mkdir(parents=True)
    out.mkdir()
    stop = threading.Event()
    threading.Thread(target=keep_alive, args=(desk, task, bon, token, stop), daemon=True).start()
    t0 = time.time()
    try:
        code_dir = code_for(desk, order["commit"], home)
        for item in order.get("invoer", []):
            if item.get("pakket"):
                pk = work / "pakket.tar.gz"
                code, said = desk.call("GET", "%s/%s/pakket" % (task, bon), to=pk, timeout=600)
                if code != 200:
                    raise RuntimeError("pakket niet gekregen: %s %s" % (code, said))
                unpack(pk, inp)
                pk.unlink()
            else:
                to = inp / item["pad"]
                to.parent.mkdir(parents=True, exist_ok=True)
                fetch(item["url"], to, item.get("sha256"))
        (work / "bon.json").write_text(json.dumps(order), encoding="utf-8")
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", WERK_DOE="1")
        env.pop("ANTHROPIC_API_KEY", None)        # a model only through the subscription (CLAUDE.md: tegoed)
        p = subprocess.run([sys.executable, "ops/cloud/werk.py", "doe", task, "--bon", str(work / "bon.json"),
                            "--in", str(inp), "--uit", str(out)], cwd=code_dir, env=env, capture_output=True,
                           text=True, timeout=int(order.get("max_seconden", 6 * 3600)))
        last = ((p.stdout or "").strip().splitlines() or [""])[-1][:400]
        if p.returncode != 0:
            why = last if p.returncode == 3 else "fout (%d): %s" % (p.returncode, ((p.stderr or "").strip().splitlines()
                                                                                 or [last])[-1][:300])
            desk.post("%s/%s/melding" % (task, bon), {"token": token, "status": why})
            return "gemeld: " + why
        tgz = pack(out)
        sha = hashlib.sha256(tgz.read_bytes()).hexdigest()
        n = tgz.stat().st_size
        for _ in range(36):                       # binnen full (507): wait for the server, at most six hours
            with open(tgz, "rb") as f:
                code, said = desk.call("PUT", "%s/%s" % (task, bon), f, {
                    "X-Token": token, "X-Sha256": sha, "Content-Length": str(n),
                    "Content-Type": "application/gzip"}, timeout=900)
            if code != 507:
                break
            desk.post("%s/%s/nog" % (task, bon), {"token": token})
            time.sleep(600)
        if code != 201:
            why = said.get("error", "") if isinstance(said, dict) else ""
            if code == 413:      # too big for the desk: the server's own job does it
                desk.post("%s/%s/melding" % (task, bon), {"token": token, "status": "lokaal: resultaat te groot (%s)" % why})
            elif code not in (0, 409):
                desk.post("%s/%s/melding" % (task, bon), {"token": token, "status": "fout bij versturen: %s %s" % (code, why)})
            return "niet verstuurd: %s %s" % (code, why)
        return "verstuurd (%.1f MB, %d s)%s" % (n / 2**20, time.time() - t0, ": " + last if last else "")
    except subprocess.TimeoutExpired:
        desk.post("%s/%s/melding" % (task, bon), {"token": token, "status": "fout: niet af binnen de tijd"})
        return "te lang: gemeld"
    except Exception as e:
        desk.post("%s/%s/melding" % (task, bon), {"token": token, "status": "fout: %s" % str(e)[:300]})
        return "fout: %s" % str(e)[:300]
    finally:
        stop.set()
        shutil.rmtree(work, ignore_errors=True)
        (work.with_name(work.name + ".tar.gz")).unlink(missing_ok=True)


def able():
    """The tasks this machine can do: a model task only with the subscription's claude."""
    return [t for t in ALL if t not in MODEL_TASKS or shutil.which(os.environ.get("CLAUDE_CLI", "claude"))]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--taken", help="comma-separated, in order of preference (default: all this machine can do)")
    ap.add_argument("--blijf", action="store_true", help="with nothing to do, ask again every five minutes")
    ap.add_argument("--parallel", type=int, default=1)
    ap.add_argument("--max", type=int, default=0)
    ap.add_argument("--werker", default=socket.gethostname().split(".")[0][:40] or "werker")
    ap.add_argument("--map", type=Path, default=Path(os.environ.get("WERK_MAP", Path.home() / ".cache" / "werk")))
    ap.add_argument("--url", default=URL)
    a = ap.parse_args()
    secret = os.environ.get("WERK_SECRET") or os.environ.get("ZW_SECRET", "")
    if not secret:
        sys.exit("WERK_SECRET ontbreekt: de eigenaar zet hem in de omgeving (cloudsessie: de omgeving; VM: ~/.werk.env)")
    can = able()
    wanted = [t for t in (a.taken.split(",") if a.taken else can) if t]
    for t in wanted:
        if t in MODEL_TASKS and t not in can:
            sys.exit("%s vraagt een model: alleen met `claude` van het abonnement op het PATH (claude login)" % t)
    worker = "".join(c if c.isalnum() or c in "_.-" else "-" for c in a.werker)[:60]
    desk = Desk(a.url, secret)
    say("werker %s, taken %s, %d tegelijk, loket %s" % (worker, ",".join(wanted), a.parallel, desk.url))
    done = {"n": 0}
    counts = {}

    def loop(slot):
        while True:
            with lock:
                if a.max and done["n"] >= a.max:
                    return
                done["n"] += 1
            code, order = desk.call("GET", "volgende?taken=%s&werker=%s-%d" % (
                urllib.parse.quote(",".join(wanted)), worker, slot))
            if code == 204 or (code == 200 and not isinstance(order, dict)):
                with lock:
                    done["n"] -= 1
                if not a.blijf:
                    return
                time.sleep(300)
                continue
            if code != 200:
                say("het loket gaf %s %s" % (code, order))
                with lock:
                    done["n"] -= 1
                if code in (0, 401) and not a.blijf:
                    return
                time.sleep(300)
                continue
            said = one(desk, order, a.map)
            kind = said.split(" ")[0].rstrip(":")
            with lock:
                counts[kind] = counts.get(kind, 0) + 1
            say(order["taak"], order["bon"][:70], said)

    threads = [threading.Thread(target=loop, args=(i,)) for i in range(max(1, a.parallel))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    say("klaar: %s" % (", ".join("%s %d" % kv for kv in sorted(counts.items())) or "niets te doen"))


if __name__ == "__main__":
    main()
