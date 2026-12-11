"""Black-and-white PDFs in a cloud session (owner, 11-12: "Ja, uploadadres"): no model, no credit.

  python cloud/zw.py --shard 0 --of 3 [--workers N] [--limit 1] [--base "$PDF_BASE"]      # ZW_SECRET in the environment

The PDFs of zw_works.tsv (works whose transcription is complete; the biggest first) are made 1-bit by
PRDL/scripts/pdf_zw.py, the same code as on the server (do not change it): grayscale, 300 dpi at the most, a local
threshold (Sauvola), CCITT G4; the title pages (the fourth column) stay in colour; pages, page sizes and the text layer
stay as they were, and that is checked before anything is sent. Each shard takes every N-th PDF of the list. Per PDF:
ask the server whether it is still to do, download it from $PDF_BASE, convert it, and send it to the upload address
($ZW_URL, default https://calvintomoor.com/api/zw/) with its sha256. The server checks it again against its original
before it takes its place. A PDF that is not smaller, too slow (5 s a page, 10 minutes at the least), too big for the
upload (95 MB) or fails is told to the server as a note and not sent. A stopped run just starts again: the server
knows what it has. Nothing is pushed to git.
"""
import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "PRDL" / "scripts"))
import pdf_zw  # noqa: E402
import pymupdf  # noqa: E402

LIST = ROOT / "zw_works.tsv"
WORK = Path(os.environ.get("ZW_WORK", "/tmp/zw_work"))
URL = os.environ.get("ZW_URL", "https://calvintomoor.com/api/zw/")
UA = "digitalrivet-transcriptie/1.0"    # Cloudflare refuses Python's own User-Agent
MAX_BYTES = 95_000_000                  # the receiver's limit (Cloudflare takes 100 MB a request)
DPI = 300


def call(method, name, secret, data=None, headers=None, timeout=60):
    """(status, JSON) of a call to the upload address; network trouble is retried, an HTTP answer is returned."""
    h = {"Authorization": "Bearer " + secret, "User-Agent": UA}
    h.update(headers or {})
    url = URL.rstrip("/") + "/" + urllib.parse.quote(name)
    for attempt in range(5):
        if hasattr(data, "seek"):
            data.seek(0)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, method=method, headers=h),
                                        timeout=timeout) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            if e.code not in (502, 503, 504, 520, 521, 522, 523, 524):
                try:
                    return e.code, json.loads(e.read() or b"{}")
                except ValueError:
                    return e.code, {}
        except (urllib.error.URLError, OSError, TimeoutError):
            pass
        time.sleep(30 * (attempt + 1))
    return 0, {"error": "geen verbinding"}


def note(name, secret, status):
    call("POST", name, secret, json.dumps({"status": status}).encode(), {"Content-Type": "application/json"})


def fetch(url, to):
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=120) as r, open(to, "wb") as f:
                while True:
                    block = r.read(1 << 20)
                    if not block:
                        return
                    f.write(block)
        except (urllib.error.URLError, OSError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(30)


def one(name, titles, base, secret, send):
    """One PDF: (name, pages, MB before, MB after, seconds, what happened)."""
    t = time.time()
    code, said = call("GET", name, secret)
    if code in (200, 410):
        return [name, 0, 0, 0, 0, "overgeslagen: %s" % said.get("state", code)]
    if code != 404:
        return [name, 0, 0, 0, 0, "fout: de server gaf %s %s" % (code, said)]
    WORK.mkdir(parents=True, exist_ok=True)
    src, part = WORK / name, WORK / (name[:-4] + ".zw.pdf")
    pages, old, new = 0, 0, 0
    try:
        fetch(base.rstrip("/") + "/" + urllib.parse.quote(name), src)
        old = src.stat().st_size
        with pymupdf.open(src) as doc:
            pages = doc.page_count
            before = pdf_zw.fingerprint(doc)
            whites = {}
            pdf_zw.convert(doc, DPI, whites=whites, skip=titles)
            doc.save(part, garbage=3, deflate=True)
        with pymupdf.open(part) as doc:
            if pdf_zw.fingerprint(doc) != before:
                raise ValueError("pages, sizes or text differ after converting")
            pdf_zw.same_look(doc, whites)
        new = part.stat().st_size
        if new >= old:
            status = "niet kleiner, origineel gehouden"
            if send:
                note(name, secret, status)
        elif new > MAX_BYTES:
            status = "te groot voor de upload (%.0f MB): voor de server" % (new / 2**20)
            if send:
                note(name, secret, status)
        elif not send:
            status = "klaar, niet verstuurd (--dry)"
        else:
            sha = hashlib.sha256()
            with open(part, "rb") as f:
                for block in iter(lambda: f.read(1 << 20), b""):
                    sha.update(block)
            for wait in range(36):   # a full inbox (507): wait for the server's import, at most six hours
                with open(part, "rb") as f:
                    code, said = call("PUT", name, secret, f, {"Content-Length": str(new), "X-Sha256": sha.hexdigest(),
                                                              "Content-Type": "application/pdf"}, timeout=900)
                if code != 507:
                    break
                time.sleep(600)
            status = "verstuurd" if code == 201 else "fout bij versturen: %s %s" % (code, said.get("error", ""))
    except Exception as e:
        status = "fout: %s" % str(e)[:200]
        if send:
            note(name, secret, status)
    finally:
        for f in (src, part):
            f.unlink(missing_ok=True)
    return [name, pages, round(old / 2**20, 1), round(new / 2**20, 1), round(time.time() - t), status]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--shard", type=int, required=True)
    ap.add_argument("--of", type=int, required=True)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--limit", type=int)
    ap.add_argument("--base", default=os.environ.get("PDF_BASE", ""))
    ap.add_argument("--dry", action="store_true", help="convert and check, but send nothing")
    a = ap.parse_args()
    secret = os.environ.get("ZW_SECRET", "")
    if not a.base:
        sys.exit("give --base or PDF_BASE")
    if not secret:
        sys.exit("ZW_SECRET ontbreekt: de eigenaar zet hem in de omgeving van deze cloudsessie")
    rows = [line.split("\t") for line in LIST.read_text(encoding="utf-8").splitlines() if line.strip()]
    mine = rows[a.shard::a.of]
    if a.limit:
        mine = mine[: a.limit]
    print("shard %d/%d: %d PDF's, %.1f GB" % (a.shard, a.of, len(mine), sum(float(r[1]) for r in mine) / 1024), flush=True)
    jobs = [(r[0], {int(t) for t in (r[3] if len(r) > 3 else "").split(",") if t.strip().isdigit()}, a.base, secret,
             not a.dry) for r in mine]
    pages = {r[0]: int(r[2] or 0) for r in mine}
    count = {}

    def show(row):
        kind = row[5].split(":")[0].split(",")[0]
        count[kind] = count.get(kind, 0) + 1
        print("%s  %d p  %.0f -> %.0f MB  %d s  %s" % (row[0][:60], row[1], row[2], row[3], row[4], row[5]), flush=True)

    def late(job, seconds):
        status = "niet af binnen %d s, origineel gehouden" % seconds
        if not a.dry:
            note(job[0], secret, status)
        for f in (WORK / job[0], WORK / (job[0][:-4] + ".zw.pdf")):
            f.unlink(missing_ok=True)
        return [job[0], pages[job[0]], 0, 0, seconds, status]

    left = pdf_zw.each_result(one, jobs, a.workers, show,
                              limit=lambda job: pdf_zw.limit_for(pages[job[0]], 5.0, 600), late=late)
    print("done: %s%s" % (", ".join("%s %d" % kv for kv in sorted(count.items())),
                          "; %d niet gedaan (start opnieuw)" % left if left else ""), flush=True)


if __name__ == "__main__":
    main()
