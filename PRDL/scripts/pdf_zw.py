"""Shrink the PDFs of fully transcribed works: every scan to 1-bit black/white (CCITT G4).

Only works whose transcription is complete: backend/data/<work>/book.json exists and
transcription/audit.py finds nothing missing (no pilot, gaps, failed pages). The title page (type="title" in book.xml) stays in colour. Per scan image:
grayscale, downscaled (area average) to --dpi when it is finer, then a local threshold (Sauvola,
so stains and bleed-through stay white) and stored as G4 in place of the old image stream. The
page content, page sizes and the hidden text layer are not touched, so the reader's line boxes
still fit. The new file must have the same pages, page sizes and words per page as the old one;
only then does it replace the original (common.paths.PDF_DIR: E:/PRDL_pdfs on the PC, /data/prdl/pdfs
on the server). The size at the end of the key in
pdf_boxes.json is then set to the new size, so the reader does not pair the lines all over again.
Per file one line in pdf_zw.log.csv; a file that is in there as ok is skipped next time.

  python pdf_zw.py --dpi 300                              # all transcribed works, 6 at a time
  python pdf_zw.py --dpi 300 --limit 10
  python pdf_zw.py --dpi 300 W01206_Calvin_….pdf
  python pdf_zw.py --pilot W01206_Calvin_….pdf --pages 1,12,40   # 300 and 200 side by side, replaces nothing
"""

import argparse
import csv
import io
import json
import os
import re
import sys
import time
import multiprocessing
import multiprocessing.connection
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image, TiffImagePlugin

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.join(os.path.dirname(os.path.dirname(HERE)), "backend")
sys.path.insert(0, BACKEND)
from common.paths import DATA as _DATA, PDF_DIR as _PDF_DIR, refuse_foreign, titlepages  # noqa: E402
from transcription import audit  # noqa: E402

LOG = os.path.join(HERE, "pdf_zw.log.csv")
PILOT = os.path.join(os.path.dirname(HERE), "pilot_zw")
PDF_DIR = str(_PDF_DIR)  # E:/PRDL_pdfs on the PC, frontend/pdfs (-> /data/prdl/pdfs) on the server
DATA = str(_DATA)
MIN_PX = 100       # smaller images (ornaments, a stray mark) stay as they are
SAUVOLA_K = 0.2


def candidates():
    """The works with a book.json and a PDF (cheap; whether the transcription is complete is
    left to complete(), per work)."""
    return [root.name + ".pdf" for root in sorted(Path(DATA).iterdir())
            if (root / "book.json").is_file() and os.path.isfile(os.path.join(PDF_DIR, root.name + ".pdf"))]


def complete(name):
    """True when audit.py finds nothing missing in the transcription."""
    return audit.analyse(Path(DATA) / name[:-4]) is None


def sauvola(g, dpi):
    """1-bit (True = white) of a grayscale array, with a window of about a twelfth of an inch."""
    w = max(15, round(dpi / 12) | 1)
    f = g.astype(np.float64)
    pad = w // 2
    p = np.pad(f, pad + 1, mode="reflect")
    s = p.cumsum(0).cumsum(1)
    s2 = (p * p).cumsum(0).cumsum(1)
    h, wd = f.shape

    def box(t):
        return t[w:w + h, w:w + wd] - t[:h, w:w + wd] - t[w:w + h, :wd] + t[:h, :wd]
    n = w * w
    mean = box(s) / n
    std = np.sqrt(np.maximum(box(s2) / n - mean * mean, 0))
    return f > mean * (1 + SAUVOLA_K * (std / 128 - 1))


def g4(bw):
    """CCITT G4 bytes of a 1-bit image, as one strip."""
    buf = io.BytesIO()
    info = TiffImagePlugin.ImageFileDirectory_v2()
    info[278] = bw.height  # RowsPerStrip: all in one
    bw.save(buf, "TIFF", compression="group4", tiffinfo=info)
    t = Image.open(io.BytesIO(buf.getvalue()))
    off, cnt = t.tag_v2[273], t.tag_v2[279]
    off, cnt = (off[0], cnt[0]) if isinstance(off, tuple) else (off, cnt)
    return buf.getvalue()[off:off + cnt]


def own_dpi(i):
    return i["width"] / max((i["bbox"][2] - i["bbox"][0]) / 72, 1e-6)


def threshold(im, own, dpi):
    """Grayscale PIL image at own dpi -> 1-bit at no more than dpi."""
    if own > dpi * 1.05:
        f = dpi / own
        im = im.resize((max(1, round(im.width * f)), max(1, round(im.height * f))), Image.BOX)
        own = dpi
    return Image.fromarray(sauvola(np.asarray(im), own)).convert("1")


def to_bw(doc, xref, info, dpi):
    """One plain scan image as 1-bit PIL image, or None if it is to be left alone."""
    pix = pymupdf.Pixmap(doc, xref)
    if pix.n == 1 and doc.xref_get_key(xref, "BitsPerComponent")[1] == "1":
        return None
    if pix.n != 1 or pix.alpha:
        pix = pymupdf.Pixmap(pymupdf.csGRAY, pix)
    return threshold(Image.frombytes("L", (pix.width, pix.height), pix.samples), own_dpi(info), dpi)


def layered_bw(page, scans, dpi):
    """A page made of stacked layers (Internet Archive: a coarse background plus a sharp foreground
    with a mask): the page as it looks, rendered over the scans' area, as 1-bit."""
    clip = pymupdf.Rect(scans[0]["bbox"])
    for i in scans[1:]:
        clip |= pymupdf.Rect(i["bbox"])
    own = min(max(own_dpi(i) for i in scans), 600)
    pix = page.get_pixmap(dpi=round(min(own, dpi * 1.05)), clip=clip, colorspace=pymupdf.csGRAY, alpha=False)
    return threshold(Image.frombytes("L", (pix.width, pix.height), pix.samples), pix.xres or own, dpi)


def put_g4(doc, xref, bw):
    doc.update_stream(xref, g4(bw), compress=0)
    for k, v in (("Filter", "/CCITTFaxDecode"),
                 # Pillow's G4 TIFF is WhiteIsZero: a 1 bit is black
                 ("DecodeParms", "<</K -1/Columns %d/Rows %d/BlackIs1 true>>" % (bw.width, bw.height)),
                 ("Width", str(bw.width)), ("Height", str(bw.height)), ("BitsPerComponent", "1"),
                 ("ColorSpace", "/DeviceGray"), ("Decode", "null"), ("Interpolate", "null"),
                 ("Mask", "null"), ("SMask", "null"), ("ImageMask", "null")):
        doc.xref_set_key(xref, k, v)


def put_nothing(doc, xref):
    """A 1x1 stencil that paints nothing, in place of a layer that is now in the other image."""
    doc.update_stream(xref, b"\xff", compress=0)
    for k, v in (("Filter", "null"), ("DecodeParms", "null"), ("Width", "1"), ("Height", "1"),
                 ("BitsPerComponent", "1"), ("ImageMask", "true"), ("ColorSpace", "null"),
                 ("Decode", "null"), ("Mask", "null"), ("SMask", "null")):
        doc.xref_set_key(xref, k, v)


def page_scans(page):
    """The images that make up the scan: at least MIN_PX and a fifth of the page."""
    area = page.rect.width * page.rect.height
    return [i for i in page.get_image_info(xrefs=True)
            if i["xref"] and i["width"] >= MIN_PX and i["height"] >= MIN_PX
            and (i["bbox"][2] - i["bbox"][0]) * (i["bbox"][3] - i["bbox"][1]) > area / 5]


def white(im):
    """Share of white in a PIL image (any mode)."""
    return float(np.asarray(im.convert("L")).mean()) / 255


def title_pages(name):
    """The scan numbers of the title page(s) of a work: kept in colour. The pages book.xml calls
    type="title", and the page the titelpagina skill typeset (work/source.json)."""
    root = Path(DATA) / name[:-4]
    found = set()
    try:
        head = (root / "book.xml").read_text(encoding="utf-8")
        found |= {int(n) for n in re.findall(r'<page\b[^>]*\btype="title"[^>]*\bn="(\d+)"', head)}
        found |= {int(n) for n in re.findall(r'<page\b[^>]*\bn="(\d+)"[^>]*\btype="title"', head)}
    except OSError:
        pass
    for src in titlepages(root.parent.parent.parent).glob(name[:-4] + "/work/source.json"):   # beside the checkout of DATA
        try:
            found.add(int(json.loads(src.read_text(encoding="utf-8")).get("page") or 0))
        except (OSError, ValueError):
            pass
    found.discard(0)
    return found


def convert(doc, dpi, pages=None, keep=None, whites=None, skip=()):
    """Every scan in doc (or on those pages) to G4, in place. Returns the pages converted.
    keep: a dict that gets {page number: 1-bit image}, for the pilot.
    whites: a dict that gets {page number: (area, share of white in the 1-bit image)}, for the check,
    for the pages where one image was converted."""
    seen, n = set(), 0
    for page in doc if pages is None else (doc[p - 1] for p in pages):
        if page.number + 1 in skip:  # title page: stays in colour
            continue
        scans = [i for i in page_scans(page) if i["xref"] not in seen]
        if not scans:
            continue
        seen |= {i["xref"] for i in scans}
        masked = any(doc.xref_get_key(i["xref"], k)[0] != "null" for i in scans for k in ("Mask", "SMask"))
        done = []  # (bbox, 1-bit image) of what was converted on this page
        if not masked:
            # one image, or images side by side / on top of each other without a mask (a 1-bit
            # text page with a picture over it): each on its own; an image that is 1-bit already stays
            for i in scans:
                bw = to_bw(doc, i["xref"], i, dpi)
                if bw is not None:
                    put_g4(doc, i["xref"], bw)
                    done.append((i["bbox"], bw))
        else:
            first = max(scans, key=lambda i: i["width"] * i["height"])
            # the kept image must cover the area that was rendered (a layer at a lower resolution
            # can be a few hundredths of a point off: that is rounding, not a different area)
            if any(abs(a - b) > 1 for i in scans for a, b in zip(i["bbox"], first["bbox"])):
                raise ValueError("layers on page %d do not line up" % (page.number + 1))
            bw = layered_bw(page, scans, dpi)
            for i in scans:
                if i is not first:
                    put_nothing(doc, i["xref"])
            put_g4(doc, first["xref"], bw)
            done.append((first["bbox"], bw))
        if not done:
            continue
        if keep is not None:
            keep[page.number + 1] = done[-1][1]
        if whites is not None and len(done) == 1:
            whites[page.number + 1] = (done[0][0], white(done[0][1]))
        n += 1
    return n


def fingerprint(doc):
    return [(tuple(round(v, 2) for v in p.rect), p.rotation, len(p.get_text("words"))) for p in doc]


def same_look(doc, whites):
    """The converted pages, rendered, are about as white as the 1-bit images (not inverted).
    A few pages spread over the book are enough."""
    nums = sorted(whites)
    for p in nums[::max(1, len(nums) // 5)]:
        page = doc[p - 1]
        area, expected = whites[p]
        pix = page.get_pixmap(dpi=36, clip=pymupdf.Rect(area) & page.rect, colorspace=pymupdf.csGRAY)
        got = white(Image.frombytes("L", (pix.width, pix.height), pix.samples))
        if abs(got - expected) > 0.15:
            raise ValueError("page %d looks different after converting (white %.2f, expected %.2f)" % (p, got, expected))


def fix_keys(name, old, new, data=None):
    """The size in pdf_boxes.json's key (version-sha1-size, maybe followed by -ocr_layer): old -> new."""
    for f in (Path(data or DATA) / name[:-4]).glob("**/pdf_boxes.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        parts = d.get("key", "").split("-")
        if len(parts) >= 3 and parts[2] == str(old):
            parts[2] = str(new)
            d["key"] = "-".join(parts)
            f.write_text(json.dumps(d, separators=(",", ":")), encoding="utf-8")


def run(name, dpi, checked=False):
    """One PDF to 1-bit; None (and nothing logged) when its transcription is not complete yet."""
    if not checked and not complete(name):
        return None
    src = os.path.join(PDF_DIR, name)
    part = src[:-4] + ".zw.part.pdf"
    t = time.time()
    old = os.path.getsize(src)
    pages, new = 0, old
    try:
        with pymupdf.open(src) as doc:
            pages = doc.page_count
            before = fingerprint(doc)
            whites = {}
            n = convert(doc, dpi, whites=whites, skip=title_pages(name))
            doc.save(part, garbage=3, deflate=True)
        with pymupdf.open(part) as doc:
            if fingerprint(doc) != before:
                raise ValueError("pages, sizes or text differ after converting")
            same_look(doc, whites)
        new = os.path.getsize(part)
        if new >= old:
            os.remove(part)
            status, new = "niet kleiner, origineel gehouden", old
        else:
            os.replace(part, src)
            fix_keys(name, old, new)
            status = "ok, %d pagina's" % n
    except Exception as e:
        if os.path.exists(part):
            os.remove(part)
        status = "fout: %s" % str(e)[:200]
    return [name, pages, round(old / 2**20, 1), round(new / 2**20, 1), dpi, round(time.time() - t), status]


def pilot(name, pages):
    """The same pages as the original, at 300 and at 200 dpi: PNG of the scan and a small PDF each."""
    out = os.path.join(PILOT, name[:-4])
    os.makedirs(out, exist_ok=True)
    with pymupdf.open(os.path.join(PDF_DIR, name)) as d:
        pages = [p for p in pages if p <= d.page_count]
        orig = pymupdf.open()
        for p in pages:
            orig.insert_pdf(d, from_page=p - 1, to_page=p - 1)
    orig.save(os.path.join(out, "origineel.pdf"), garbage=3, deflate=True)
    rows = [("origineel", os.path.getsize(os.path.join(out, "origineel.pdf")))]
    for k, page in enumerate(orig):
        page.get_pixmap(dpi=150).save(os.path.join(out, "p%d_origineel.png" % pages[k]))
    for dpi in (300, 200):
        doc = pymupdf.open(os.path.join(out, "origineel.pdf"))
        keep = {}
        convert(doc, dpi, keep=keep)
        for k, bw in keep.items():
            bw.save(os.path.join(out, "p%d_%ddpi.png" % (pages[k - 1], dpi)))
        f = os.path.join(out, "zw_%ddpi.pdf" % dpi)
        doc.save(f, garbage=3, deflate=True)
        with pymupdf.open(f) as d2:
            for k, page in enumerate(d2):
                page.get_pixmap(dpi=150).save(os.path.join(out, "p%d_%ddpi_pagina.png" % (pages[k], dpi)))
        rows.append(("%d dpi" % dpi, os.path.getsize(f)))
    for label, size in rows:
        print("  %-10s %7.0f kB  (%.0f kB per page)" % (label, size / 1024, size / 1024 / len(pages)))
    print("  ->", out)


def limit_for(pages, per_page, minimum):
    """The seconds one PDF may take: per_page for each of its pages, never less than minimum."""
    return max(minimum, round(per_page * pages))


def late_row(name, dpi, seconds, pages):
    """The log's row for a PDF stopped at its time limit: the original stays as it was (the half-made copy is
    removed), and as a "niet" row it is not tried again (done())."""
    src = os.path.join(PDF_DIR, name)
    part = src[:-4] + ".zw.part.pdf"
    if os.path.exists(part):
        os.remove(part)
    mb = round(os.path.getsize(src) / 2**20, 1)
    return [name, pages, mb, mb, dpi, seconds, "niet af binnen %d s, origineel gehouden" % seconds]


def done():
    if not os.path.exists(LOG):
        return set()
    with open(LOG, encoding="utf-8") as f:
        return {r["bestand"] for r in csv.DictReader(f) if r["status"].startswith(("ok", "niet"))}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("names", nargs="*", help="only these PDFs (file names)")
    ap.add_argument("--dpi", type=int, choices=(200, 300))
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--pilot", metavar="PDF", help="write 300 and 200 dpi samples of this PDF to ../pilot_zw/")
    ap.add_argument("--pages", default="1,10,40", help="pilot pages")
    ap.add_argument("--list", action="store_true", help="only print the works that qualify")
    ap.add_argument("--until", type=int, help="the end time (seconds since the epoch): no PDF begun after it, one "
                    "still busy then stopped (and done next time); with PDFs left it ends with 75")
    ap.add_argument("--seconds-per-page", type=float, default=5.0,
                    help="time limit per PDF: this per page (default 5; the median was 0.26 s, the slowest 52)")
    ap.add_argument("--min-seconds", type=int, default=600, help="time limit per PDF at the least (default 600)")
    a = ap.parse_args()
    if a.pilot:
        return pilot(a.pilot, [int(p) for p in a.pages.split(",")])
    todo = candidates()
    if a.list:
        todo = [n for n in todo if complete(n)]
        return print("\n".join(todo), "\n%d works" % len(todo))
    if not a.dpi:
        sys.exit("give --dpi 300 or --dpi 200")
    refuse_foreign(DATA)
    if a.names:
        todo = [n for n in todo if n in a.names]
    skip = done()
    todo = [n for n in todo if n not in skip]
    checked = bool(a.limit)
    if a.limit:  # audit only until there are enough
        found = []
        for n in todo:
            if len(found) == a.limit:
                break
            if complete(n):
                found.append(n)
        todo = found
    print("%d PDFs to do%s" % (len(todo), "" if checked else " (transcription checked per PDF)"), flush=True)
    if not os.path.exists(LOG):
        with open(LOG, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(["bestand", "pagina_s", "mb_voor", "mb_na", "dpi", "seconden", "status"])
    def note(row):
        if row is None:
            return
        with open(LOG, "a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(row)
        print("%s  %d p  %.0f -> %.0f MB  %d s  %s" % (row[0][:60], row[1], row[2], row[3], row[5], row[6]), flush=True)

    for n in todo:   # a copy half made by a run stopped at its end time
        part = os.path.join(PDF_DIR, n[:-4] + ".zw.part.pdf")
        if os.path.exists(part):
            os.remove(part)
    pages = {}

    def pages_of(name):
        if name not in pages:
            with pymupdf.open(os.path.join(PDF_DIR, name)) as d:
                pages[name] = d.page_count
        return pages[name]

    left = each_result(run, [(n, a.dpi, checked) for n in todo], a.workers, note,
                       limit=lambda job: limit_for(pages_of(job[0]), a.seconds_per_page, a.min_seconds),
                       until=a.until, late=lambda job, s: late_row(job[0], job[1], s, pages_of(job[0])))
    if left:
        print("%d PDFs left for a next run" % left, flush=True)
        sys.exit(75)


def _child(fn, job, conn):
    try:
        conn.send(fn(*job))
    finally:
        conn.close()


def each_result(fn, jobs, workers, note, limit=None, until=None, late=None):
    """fn(*job) for every job, `workers` at a time, each in a process of its own; note(result) as each comes in.
    Returns how many jobs were not done: not begun before `until` (seconds since the epoch), or still busy then (those
    are stopped and not noted, so a next run does them). limit(job): the seconds a job may take, or None; a job over
    it is stopped and note(late(job, seconds)) is noted, as the PDF on which the hourly run hung 50 minutes of every
    hour from 29-11 to 1-12. Interrupted (timeout -s INT), it stops at once and leaves no process behind: a worker
    deep in pymupdf does not hear the interrupt, and Python would wait for it at its exit (1-12)."""
    ctx = multiprocessing.get_context("forkserver")   # not fork: numpy has threads by then, and a forked child can hang on their locks
    todo = list(jobs)
    running = {}   # the end of the pipe a worker answers on -> (its process, its job, when it began)
    gone = 0

    def stop(conn):
        p = running.pop(conn)[0]
        p.kill()
        p.join()
        conn.close()

    try:
        while todo or running:
            while todo and len(running) < workers and (until is None or time.time() < until):
                job = todo.pop(0)
                r, w = ctx.Pipe(duplex=False)
                p = ctx.Process(target=_child, args=(fn, job, w), daemon=True)
                p.start()
                w.close()
                running[r] = (p, job, time.time())
            if not running:
                break   # the end time came with jobs not begun
            for r in multiprocessing.connection.wait(list(running), timeout=0.5):
                p, job, _ = running.pop(r)
                try:
                    row = r.recv()
                    lost = False
                except EOFError:   # the worker died without an answer (the memory watch, the OOM killer)
                    lost = True
                r.close()
                p.join()
                if lost:
                    gone += 1   # not tried again this run; nothing is noted, so a next run does it
                    continue
                note(row)
            now = time.time()
            for r, (p, job, began) in list(running.items()):
                if until is not None and now >= until:
                    stop(r)
                    todo.append(job)
                elif limit is not None and limit(job) is not None and now - began > limit(job):
                    stop(r)
                    if late is not None:
                        note(late(job, round(now - began)))
        return len(todo) + gone
    except BaseException:
        for r in list(running):
            running[r][0].kill()
        for p, _, _ in running.values():
            p.join()
        raise


if __name__ == "__main__":
    main()
