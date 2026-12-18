"""Whether a text is one the library already has (owner, 9-12: "Voeg toe aan transcriptie dat wanneer tekst hetzelfde
blijkt te zijn als al bestaande dat je dan stopt en werken samenvoegt").

What transcription and the duplicates step share, so that neither imports the other (CLAUDE.md, rule 1 and 2):
  - the text fingerprint of duplicates/scan.py: robust words (u/v, i/j, long s, f for s ... made equal) in shingles
    of three, as 32-bit hashes; and its index: the sampled shingles (hash 0 mod SAMPLE) of every transcribed work that
    occur in at most COMMON_SAMPLE books, which scan.py writes each run (INDEX);
  - the check a transcription makes on its probe (transcribe.py): the works whose index shingles the probe shares
    (candidates), then word for word (common.word_align) how much of the probe stands in such a work, in runs
    (found_share); the same measure as duplicates/twins.py's, so 95 % here is 95 % there (SAME_PCT);
  - the list of works whose transcription stopped because their text is the same as another's (STOPS): the gate
    (common/dubbel.py) holds them, and duplicates/twins.py merges each into the work it is the same as.

A probe is the same text when at least SAME_PCT % of its words stand in the other work in runs, and the work is about
as big as the other (its words, estimated from the probe and its number of pages, between SIZE[0] and SIZE[1] times
the other's): a work that is part of a bigger one (a volume of collected works) is not stopped.

A probe is 12 pages; a work it finds FOLLOW % or more in, of the same size, is followed: when a quarter, a half and
three quarters of the book are transcribed, all of it so far is compared with that work again, and at SAME_PCT % the
run stops then. Under FOLLOW % a work is no longer followed.

Tried on the library (9-12, testset/work/zelfde_tekst): of 25 works the twins merged, 21 stopped on their probe (the
other four found 92-95 % or were of another size); of 25 works without a twin none, most without a candidate at all.
"""

import csv
import datetime as dt
import hashlib
import html
import io
import json
import os
import re
import unicodedata
from pathlib import Path

import numpy as np

from common import paths
from common.word_align import Word, anchored_opcodes, book_words, compare, runs, unit_words

SAMPLE = 16          # candidates are found on the shingles whose hash is 0 mod SAMPLE (keeps containment)
COMMON_SAMPLE = 30   # a sampled shingle in more books than this says nothing about a pair (formulas, Bible verses)
SAME_PCT = 95        # % of the words found in the other, in runs: the same text (duplicates/twins.py: MERGE)
RUN = 8              # a run: this many words of the other one after another, half of them the same (twins.RUN)
SIZE = (0.75, 1.33)  # the work's estimated words against the other's: about as big, not a part of it
PROBE_PAGES = 12     # the probe: this many pages
PROBE_AT = 0.25      # from this far into the book (the title page and the front matter differ between prints)
PROBE_SMALLEST = 8   # a book of fewer pages has no probe: it is transcribed whole
PROBE_WORDS = 400    # a probe with fewer words (plates, blank leaves) gives no verdict
LEAST = 3            # a candidate shares at least this many index shingles with the probe
SHARE = 0.3          # and at least this share of the probe's sampled shingles
TRIED = 3            # the candidates compared word for word, the best first
FOLLOW = 80          # % of the probe in a work of the same size: that work is followed, and compared again ...
CHECKS = (0.25, 0.5, 0.75)   # ... when this much of the book is transcribed, all of it so far (owner, 9-12: "Je kunt
                             # ook naarmate de transcriptie verderkomt blijven controleren")

HOME = paths.owner()
INDEX = paths.same_text_index(HOME)
STOPS = paths.same_text_stops(HOME)
FIELDS = ["werk", "zelfde_als", "gevonden", "woorden", "geschat", "woorden_ander", "proef", "datum"]
TAG = re.compile(r"<[^>]+>")


# ---------------------------------------------------------------- the fingerprint (was duplicates/scan.py)

def robust_words(text: str) -> list[str]:
    t = re.sub(r"<[^>]+>", "", text)
    t = re.sub(r"[-¬=]\s+", "", t)
    t = t.replace("æ", "ae").replace("œ", "oe").replace("ſ", "s")
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = t.replace("f", "s")   # the OCR often reads a long s as f
    t = t.replace("v", "u").replace("j", "i").replace("y", "i").replace("ph", "f").replace("th", "t")
    t = t.replace("ae", "e").replace("oe", "e")
    t = re.sub(r"(.)\1", r"\1", t)
    return [x[:7] for x in re.findall(r"[a-z]{5,}", t)]


def h32(s: str) -> int:
    return int.from_bytes(hashlib.blake2b(s.encode(), digest_size=4).digest(), "big")


def shingle_hashes(words: list[str]) -> set[int]:
    """The hashes of the text's shingles of three robust words."""
    return {h32(" ".join(words[i:i + 3])) for i in range(len(words) - 2)}


# ---------------------------------------------------------------- the index (written by duplicates/scan.py)

def write_index(sampled: dict, transcribed: set, path: Path | None = None) -> int:
    """The index of the transcribed works' sampled shingles. sampled: {work: its sampled shingles (uint32), every work
    with a text, OCR too: they count for how common a shingle is}. Returns the number of entries."""
    path = path or INDEX
    allh = np.concatenate([s for s in sampled.values()]) if sampled else np.zeros(0, np.uint32)
    u, c = np.unique(allh, return_counts=True)
    common = u[c > COMMON_SAMPLE]
    works = sorted(w for w in sampled if w in transcribed)
    hs, ws, sizes = [], [], []
    for i, w in enumerate(works):
        s = sampled[w][~np.isin(sampled[w], common)]
        hs.append(s)
        ws.append(np.full(len(s), i, dtype=np.int32))
        sizes.append(len(s))
    h = np.concatenate(hs) if hs else np.zeros(0, np.uint32)
    w = np.concatenate(ws) if ws else np.zeros(0, np.int32)
    order = np.argsort(h, kind="stable")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.stem}.{os.getpid()}.npz")
    np.savez(tmp, h=h[order], w=w[order], works=np.array(works), n=np.array(sizes, dtype=np.int32))
    os.replace(tmp, path)
    return len(h)


def candidates(words: list[str], skip: str = "", path: Path | None = None) -> tuple[list, int]:
    """([(work, shared index shingles)], the probe's sampled shingles): the transcribed works that share enough of the
    probe's sampled shingles, the most first; skip: the work itself (and its own parts are not skipped)."""
    path = path or INDEX
    if not path.exists():
        return [], 0
    z = np.load(path)
    h, w, works = z["h"], z["w"], z["works"]
    s = np.array(sorted(x for x in shingle_hashes(words) if x % SAMPLE == 0), dtype=np.uint32)
    if not len(s) or not len(h):
        return [], len(s)
    lo, hi = np.searchsorted(h, s, "left"), np.searchsorted(h, s, "right")
    hit = np.concatenate([w[a:b] for a, b in zip(lo, hi) if b > a]) if (hi > lo).any() else np.zeros(0, np.int32)
    count = np.bincount(hit, minlength=len(works)) if len(hit) else np.zeros(len(works), int)
    need = max(LEAST, SHARE * len(s))
    out = [(str(works[i]), int(count[i])) for i in np.argsort(-count) if count[i] >= need and str(works[i]) != skip]
    return out, len(s)


# ---------------------------------------------------------------- the check of a probe

def page_text(xml: str) -> str:
    """The main text of a saved page (pages/pNNNN.xml), as book.json has it (common.word_align.book_words): only
    <main_text>, without margin notes, the foot of the page, the running head or the model's notes; a word broken at
    the end of a line made whole. (9-12: with the margins and the foot, a probe of a known twin found 80-94 % of its
    words in the other, against 97-99 % with the main text alone.)"""
    main = re.findall(r"<main_text\b[^>]*>(.*?)</main_text>", xml, flags=re.S)
    xml = " ".join(main) if main else re.sub(r"<(notes|page_number|running_head|signature|catchword|bottom_margin|"
                                             r"margin\w*|marginalia)\b[^>]*>.*?</\1>", " ", xml, flags=re.S)
    xml = re.sub(r"<(note|margin\w*|marginalia)\b[^>]*>.*?</\1>", " ", xml, flags=re.S)
    lines = [html.unescape(TAG.sub("", l)) for l in re.split(r"</l>|<br\s*/?>|\n", xml)]
    return re.sub(r"[-‐⸗=¬]\s+(?=\w)", "", " ".join(x.strip() for x in lines if x.strip()))


def found_share(ours: list, other: list) -> float:
    """The share (%) of our words (Word) that stand in the other text (Word) in runs (duplicates/twins.py: a_in_b)."""
    if not ours or not other:
        return 0.0
    r = compare(other, ours, anchored_opcodes)
    found = runs(r["link"], RUN)
    return round(100 * len({j for j in found if j is not None}) / len(ours), 1)


def probe_pages(count: int) -> list[int]:
    """The pages of the probe of a book of `count` pages, or none for a small book."""
    if count < PROBE_SMALLEST:
        return []
    n = min(PROBE_PAGES, max(4, count // 3))
    start = max(1, min(int(count * PROBE_AT), count - n + 1))
    return list(range(start, start + n))


def failed_probe(verdict: dict, missing: int, pages: int) -> bool:
    """Whether a verdict without a twin is no verdict at all, because the probe's pages were not read: more than a
    quarter of them failed (11-12: the API credit ran out, all twelve pages of 621 works failed, and "proef te klein
    (0 woorden)" was kept as their verdict, so probe_run.py never asked them again). A page or two may fail for good."""
    return not verdict.get("same") and missing > pages // 4


def missing_probe_pages(folder: Path, count: int) -> int:
    """How many of the probe pages of a book of count pages have no lines in folder/pages: no file, or the page
    transcribe.py marks missing when the model refused it (page_store.save_missing)."""
    n = 0
    for p in probe_pages(count):
        f = folder / "pages" / f"p{p:04d}.xml"
        n += not f.is_file() or f.read_text(encoding="utf-8", errors="replace").lstrip().startswith('<page type="missing')
    return n


def check(work: str, texts: list[str], count: int, data: Path, n_probe: int, others: list | None = None) -> dict:
    """The verdict on what of `work` is transcribed: its pages' texts (page_text), the book's number of pages, the
    folder of the books, the number of pages read. others: compare with these works (the ones followed) instead of
    asking the index. {same: the work it is the same text as or "", why, follow: the works it is to be followed with
    (FOLLOW % or more and of the same size), and the figures}."""
    ours = [Word(x) for ws in unit_words([" ".join(texts)]) for x in ws]
    out = {"same": "", "why": "", "follow": [], "woorden": len(ours), "proef": n_probe}
    if len(ours) < PROBE_WORDS:
        out["why"] = f"proef te klein ({len(ours)} woorden): geen oordeel"
        return out
    if others is None:
        found, sampled = candidates(robust_words(" ".join(texts)), skip=work)
        if not found:
            out["why"] = f"geen werk met deze tekst ({sampled} kenmerken gezocht)" if sampled else "geen index: geen oordeel"
            return out
        others = [w for w, _ in found[:TRIED]]
    est = len(ours) * count / max(n_probe, 1)
    tried = []
    for other in others:
        folder = next(data.glob(f"{other}_*"), None)
        if not folder or not (folder / "book.json").exists():
            continue
        words = book_words(json.loads((folder / "book.json").read_text(encoding="utf-8")))
        pct = found_share(ours, words)
        ratio = est / max(len(words), 1)
        tried.append(f"{other} {pct:.1f}% (x{ratio:.2f})")
        if not SIZE[0] <= ratio <= SIZE[1]:
            continue
        if pct >= SAME_PCT:
            out.update(same=other, gevonden=pct, geschat=int(est), woorden_ander=len(words),
                       why=f"{pct:.0f}% van {n_probe} pagina's staat in {other}, en het werk is even groot "
                           f"({int(est)} tegen {len(words)} woorden)")
            return out
        if pct >= FOLLOW:
            out["follow"].append(other)
    out["why"] = "niet dezelfde tekst: " + ", ".join(tried) if tried else "geen kandidaat met een transcriptie"
    if out["follow"]:
        out["why"] += f"; gevolgd: {', '.join(out['follow'])}"
    return out


def contained(verdict: dict) -> dict:
    """{other work: %} of the works a probe found SAME_PCT % or more of itself in, while the work is smaller than that
    other (its estimated words under SIZE[0] times the other's: "W00317 98.3% (x0.06)" in its why): a part of the other
    (a disputation in collected works), whose text is read there. A bigger work (x over SIZE[1]) holds the other one:
    its other pages are not in the library."""
    return {w: float(p) for w, p, x in re.findall(r"(W\d{5}(?:-\d+)?) ([\d.]+)% \(x([\d.]+)\)", verdict.get("why") or "")
            if float(p) >= SAME_PCT and float(x) < SIZE[0]}


def checkpoints(count: int) -> list[int]:
    """The pages after which a work followed is compared again: a quarter, a half and three quarters of the book."""
    return sorted({int(count * f) for f in CHECKS if int(count * f) >= 1})


# ---------------------------------------------------------------- the list of works stopped

def stopped(path: Path | None = None) -> dict:
    """{work: the work it is the same text as}, of the works whose transcription stopped."""
    path = path or STOPS
    if not path.exists():
        return {}
    rows = csv.DictReader(io.StringIO(path.read_text(encoding="utf-8")), delimiter=";")
    return {r["werk"]: r["zelfde_als"] for r in rows if r.get("werk") and r.get("zelfde_als")}


def record_stop(work: str, verdict: dict, path: Path | None = None):
    """Add the work to the list (once; a later stop of the same work replaces its line)."""
    path, rows = path or STOPS, []
    if path.exists():
        rows = [r for r in csv.DictReader(io.StringIO(path.read_text(encoding="utf-8")), delimiter=";") if r.get("werk") != work]
    rows.append({"werk": work, "zelfde_als": verdict["same"], "gevonden": verdict.get("gevonden", ""),
                 "woorden": verdict.get("woorden", ""), "geschat": verdict.get("geschat", ""),
                 "woorden_ander": verdict.get("woorden_ander", ""), "proef": verdict.get("proef", ""),
                 "datum": dt.date.today().isoformat()})
    buf = io.StringIO()
    wr = csv.DictWriter(buf, FIELDS, delimiter=";", lineterminator="\n")
    wr.writeheader()
    wr.writerows(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(buf.getvalue(), encoding="utf-8")
    os.replace(tmp, path)
