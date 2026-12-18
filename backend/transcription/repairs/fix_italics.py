"""A page the model set all in italics while the print is roman: the italics go off the lines that are roman on the scan
(owner, 15-12-2026: "Als een volledige pagina als italics is getranscribeerd, en de omliggende niet, probeer dan
consistentie aan te brengen"; on measuring line by line: "Ja, meet per regel").

A page whose running text is for 90% or more in italics is a candidate (24,153 pages in 2,166 works on 14 December,
7,643 of them between pages that are not). Many are printed in italics: a poem, a preface, a document quoted (Voetius,
Pol. Eccl. p. 69); so the scan decides, not the neighbours. Every line has its box on the scan (common/lineboxes.py:
pdf_boxes.json, or paired again for this page when that file is out of date); slant() measures how far the strokes in it
lean: italics some 9 to 16 degrees, roman about 0. choose() takes a line off when it is roman (3 degrees or less) and so
is the line measured next to it (a lone roman reading on an italic page is no proof); a line without a box between two
roman lines goes too. A page is looked at only when half of its lines measured or more are roman beyond doubt (1.5
degrees or less): an index or a poem in italics has a few stray readings, where a verse number stands upright, and a line of fewer than 20 letters is not measured (figures stand upright in italics too).
A line partly in italics (a name, a word) is left as it is, and so are headings and the foot.

What changes: the <i> of those lines, their text unchanged, in book.xml, book.json and pages/pNNNN.xml (the model's own
pNNNN.para.xml stays, as with demote_heads.py). The translations hang on the letters (common/text.block_key ignores
markup): --relink links a work written to them again at once (translation/relink.py --write), so their Latin is the new
one; pdf_boxes.json is patched for the pages changed (the text is the same). Every line changed, with its old markup,
is kept in <work>/before_fix_italics/changes.json: enough to put it back. A work read is marked in
logs/cursief.gelezen with the sha1 of its book.xml and VERSION, so a next turn passes it in a moment.

    python transcription/repairs/fix_italics.py data/W07605_...                 # one work: what it would do
    python transcription/repairs/fix_italics.py data/W07605_... --write         # and do it
    python transcription/repairs/fix_italics.py --all --write --relink --until EPOCH   # the queue's job "cursief"
"""

import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/
from common import bookfile  # noqa: E402
from common.languages import CONTROL  # noqa: E402
from common.paths import DATA, LOGS, refuse_foreign  # noqa: E402

VERSION = 1           # raise when the rule changes, so every work is read again
BACKUP = "before_fix_italics"
MARK = LOGS / "cursief.gelezen"
PAGE_SHARE = 0.9      # of the running text's letters in italics, for a page to be looked at
PAGE_LETTERS = 300    # and at least this many letters of running text
ROMAN = 3.0           # degrees: a line that leans this little is roman
PLAIN = 1.5           # degrees: a line that leans this little is roman beyond doubt
MIN_ROMAN = 0.5       # of the lines measured on a page, at least this share roman beyond doubt (an italic index or poem
                      # has a few stray readings: a verse number stands upright)
MIN_LETTERS = 20      # a line with fewer letters is not measured (figures stand upright in italics too)
ANGLES = [a / 2 for a in range(-12, 54, 3)]   # -6 to 25.5 degrees by 1.5
DPI = 200
TAG = re.compile(r"<[^>]+>")
RELINK = Path(__file__).resolve().parents[2] / "translation" / "relink.py"


def _running(page) -> list:
    """The lines of running text: no heading, no foot."""
    return [l for l in page.iterfind("main_text/l") if l.get("type") not in ("heading", "foot")]


def _italic_letters(el, inside=False) -> tuple[int, int]:
    """(letters, letters inside <i>) of an element."""
    own = sum(c.isalpha() for c in el.text or "")
    inside = inside or el.tag == "i"
    tot, it = own, own if inside else 0
    for c in el:
        a, b = _italic_letters(c, inside)
        tail = sum(ch.isalpha() for ch in c.tail or "")
        tot, it = tot + a + tail, it + b + (tail if inside else 0)
    return tot, it


def candidate(page) -> bool:
    """Is the page's running text for PAGE_SHARE or more in italics, with PAGE_LETTERS letters or more?"""
    tot = it = 0
    for l in _running(page):
        a, b = _italic_letters(l)
        tot, it = tot + a, it + b
    return tot >= PAGE_LETTERS and it >= PAGE_SHARE * tot


def slant(img) -> float | None:
    """How far the strokes in a crop of one printed line lean (degrees, to the right positive): the shear at which the
    columns of ink stand sharpest. None when there is too little ink."""
    import numpy as np
    if img.shape[0] < 8 or img.shape[1] < 30:
        return None
    ink = img < img.mean() - 0.5 * img.std()
    if ink.sum() < 60:
        return None
    ys, xs = np.nonzero(ink)
    dy = ys - img.shape[0] / 2
    best, angle = -1.0, None
    for a in ANGLES:
        x = np.round(xs + dy * math.tan(math.radians(a))).astype(int)
        s = float((np.bincount(x - x.min()).astype(np.float64) ** 2).sum())
        if s > best:
            best, angle = s, a
    return angle


def choose(slants: list) -> set[int]:
    """The lines (indexes) to take the italics off, from their slants (None: not measured)."""
    measured = [i for i, a in enumerate(slants) if a is not None]
    roman = {i for i in measured if slants[i] <= ROMAN}
    out = set()
    if sum(slants[i] <= PLAIN for i in measured) < MIN_ROMAN * len(measured):
        return out
    for k, i in enumerate(measured):
        near = measured[max(k - 1, 0):k] + measured[k + 1:k + 2]
        if i in roman and any(j in roman for j in near):
            out.add(i)
    for a, b in zip(measured, measured[1:]):   # the lines without a box between two roman ones
        if a in out and b in out:
            out.update(range(a + 1, b))
    return out


def strip_line(l) -> bool:
    """Take the <i> off a line that is wholly in italics, its text and other tags unchanged; False (nothing done) when
    some of its letters stand outside them."""
    tot, it = _italic_letters(l)
    if not tot or it < tot:
        return False

    def unwrap(parent):
        k = 0
        while k < len(parent):
            c = parent[k]
            unwrap(c)
            if c.tag != "i":
                k += 1
                continue
            kids, text, tail = list(c), c.text or "", c.tail or ""
            if k:
                prev = parent[k - 1]
                prev.tail = (prev.tail or "") + text
            else:
                parent.text = (parent.text or "") + text
            parent.remove(c)
            for j, g in enumerate(kids):
                parent.insert(k + j, g)
            k += len(kids)
            if k:
                last = parent[k - 1]
                last.tail = (last.tail or "") + tail
            else:
                parent.text = (parent.text or "") + tail
    unwrap(l)
    return True


def _key(l) -> str | None:
    return l.get("n") if (l.get("n") or "").isdigit() else None


def scan_measure(folder: Path, root):
    """measure(scans) -> {scan: [slant or None per main_text line]} from the work's PDF and its line boxes; None when
    the work has no PDF here."""
    from common import lineboxes
    pdf = lineboxes.pdf_of(folder, root)
    if pdf is None:
        return None
    import numpy as np
    import pymupdf
    key, text_pdf = lineboxes.cache_key(folder, pdf)
    cache = folder / "pdf_boxes.json"
    boxes = {}
    if cache.is_file():
        d = json.loads(cache.read_text(encoding="utf-8"))
        if d.get("key") == key:
            boxes = {int(k): v for k, v in d["boxes"].items()}
    pages = {int(p.get("n")): p for p in root.iter("page")}

    def measure(scans):
        doc, tdoc = pymupdf.open(str(pdf)), None
        out = {}
        for n in scans:
            if n > doc.page_count:
                continue
            lines = ["".join(l.itertext()) for l in pages[n].iterfind("main_text/l")]
            bx = boxes.get(n)
            if bx is None or len(bx) != len(lines):
                tdoc = tdoc or pymupdf.open(str(text_pdf))
                bx, _ = lineboxes.page_boxes(tdoc[n - 1], lines)
            pix = doc[n - 1].get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY)
            im = np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w)
            row = []
            for b in bx:
                got = []
                for x0, y0, x1, y1 in zip(*[iter(b or [])] * 4):   # a line may hold more than one printed line
                    crop = im[int(y0 * pix.h / 1e4):int(y1 * pix.h / 1e4), int(x0 * pix.w / 1e4):int(x1 * pix.w / 1e4)]
                    a = slant(crop.astype(np.float32))
                    if a is not None:
                        got.append(a)
                row.append(sorted(got)[len(got) // 2] if got else None)
            out[n] = row
        return out
    return measure


def fix_book(folder: Path, measure=None, write: bool = True) -> dict:
    """Take the italics off the roman lines of the all-italic pages of one work (see the module's doc). measure:
    scans -> {scan: slants per main_text line} (default: from the scan). Returns {"candidates", "pages", "lines"}."""
    tree = ET.parse(folder / "book.xml")
    root = tree.getroot()
    pages = {int(p.get("n")): p for p in root.iter("page")}
    scans = [n for n, p in pages.items() if candidate(p)]
    report = {"candidates": len(scans), "pages": 0, "lines": 0}
    if not scans:
        return report
    measure = measure or scan_measure(folder, root)
    if measure is None:
        report["no_pdf"] = True
        return report
    slants = measure(scans)
    changed, log = {}, []
    for n in scans:
        lines = list(pages[n].iterfind("main_text/l"))
        row = slants.get(n) or []
        if len(row) != len(lines):
            continue
        run = [i for i, l in enumerate(lines) if l.get("type") not in ("heading", "foot")]
        picked = choose([row[i] if _italic_letters(lines[i])[0] >= MIN_LETTERS else None for i in run])
        for k in sorted(picked):
            l = lines[run[k]]
            was = bookfile.line_markup(l)
            if _key(l) and strip_line(l):
                changed.setdefault(n, set()).add(_key(l))
                log.append({"scan": n, "line": int(_key(l)), "slant": row[run[k]], "was": was})
    report.update(pages=len(changed), lines=len(log))
    if not write or not log:
        return report
    was_sha = hashlib.sha1((folder / "book.xml").read_bytes()).hexdigest()
    keep = folder / BACKUP / "changes.json"
    keep.parent.mkdir(exist_ok=True)
    old = json.loads(keep.read_text(encoding="utf-8"))["lines"] if keep.is_file() else []
    keep.write_text(json.dumps({"lines": old + log}, ensure_ascii=False, indent=1), encoding="utf-8")
    bookfile.write(root, folder)
    for n, keys in changed.items():
        f = folder / "pages" / f"p{n:04d}.xml"
        if f.is_file():
            page = ET.fromstring(f.read_text(encoding="utf-8"))
            hit = [strip_line(l) for l in page.iterfind("main_text/l") if _key(l) in keys]
            if any(hit):
                f.write_text(ET.tostring(page, encoding="unicode") + "\n", encoding="utf-8")
    try:
        from common import lineboxes
        lineboxes.patch_boxes(folder, root, was_sha, changed)
    except ImportError:   # no pymupdf: the build pairs the boxes again
        pass
    return report


def relink(work: Path) -> int:
    """translation/relink.py --write for one work with a translation; its exit code (0 without one)."""
    if not any(f.stem.split("_", 1)[1] not in CONTROL for f in work.glob("translation_*.json")):
        return 0
    return subprocess.run([sys.executable, str(RELINK), work.name.split("_", 1)[0], "--write"],
                          stdout=subprocess.DEVNULL).returncode


def _sha(folder: Path) -> str:
    return hashlib.sha1((folder / "book.xml").read_bytes()).hexdigest()


def read_marks() -> dict:
    if not MARK.is_file():
        return {}
    out = {}
    for row in MARK.read_text(encoding="utf-8").splitlines():
        parts = row.split()
        if len(parts) == 3 and parts[2] == str(VERSION):
            out[parts[0]] = parts[1]
    return out


def mark(folder: Path):
    with MARK.open("a", encoding="utf-8") as f:
        f.write(f"{folder.name} {_sha(folder)} {VERSION}\n")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("books", nargs="*", type=Path, help="work folders (with book.xml)")
    ap.add_argument("--all", action="store_true", help="every work in data/ not yet read (logs/cursief.gelezen)")
    ap.add_argument("--write", action="store_true", help="write; without it, say what it would do")
    ap.add_argument("--relink", action="store_true", help="with --write: link each work written to its translations")
    ap.add_argument("--until", type=float, help="stop before the next work at this time (seconds since 1970); exit 75")
    a = ap.parse_args()
    books = sorted(p.parent for p in DATA.glob("W*/book.xml")) if a.all else a.books
    if a.write:
        refuse_foreign(*books)
    seen = read_marks() if a.all else {}
    total = {"works": 0, "pages": 0, "lines": 0}
    failed = []
    for b in books:
        if a.until and time.time() > a.until:
            print(f"time is up: {total['lines']} lines in {total['works']} works so far")
            sys.exit(75)
        if seen.get(b.name) == _sha(b):
            continue
        try:
            r = fix_book(b, write=a.write)
        except (ET.ParseError, OSError, ValueError, RuntimeError) as e:   # one bad work does not stop the others
            print(f"{b.name[:6]}: not read ({e})")
            failed.append(b.name[:6])
            continue
        if r["lines"]:
            print(f"{b.name[:6]}: {r['lines']} lines on {r['pages']} of {r['candidates']} all-italic pages", flush=True)
            total["works"] += 1
            total["pages"] += r["pages"]
            total["lines"] += r["lines"]
            if a.write and a.relink and relink(b):
                print(f"{b.name[:6]}: relink failed")
                failed.append(b.name[:6])
                continue
        if a.write and a.all and not r.get("no_pdf"):
            mark(b)
    print(("took" if a.write else "would take") + f" the italics off {total['lines']} lines on {total['pages']} pages "
          f"in {total['works']} works")
    if failed:
        print(f"{len(failed)} work(s) failed: {' '.join(failed)}")
        sys.exit(1)


if __name__ == "__main__":
    main()
