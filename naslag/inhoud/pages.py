"""Printed pages the site lacks: their text is on the site's page before (or after), and so are their headings.

    python pages.py meta.json lines.json vlines.json

A page is lacking when meta.json's naslag.scan.at has the pages before and after it, not it, and there are as many
scans between as pages lacking: the scan has them (Bavinck's first page of a chapter, which has no page number at its
head; a chapter's title page and the blank page after it). For each, as JSON:
- "scan": the scan that holds it (1-based, as in `at`);
- "begins_at": the line of the site's page before (or after) where it begins, which holds the first words of the
  scan's text (and the rest of it follows); or None:
- "elsewhere": then the site's page that has most of the text after all (the site puts the endnotes of a book each
  under the page that refers to it), or None: the site does not have the text;
- "list": a page of a table of contents or a register (its lines end in a page number, or those of the site's
  page before, or its head says so, or the page before is one), that the site does not have;
- "title": a page of a few lines only, a chapter's title page, whose title the site has as the heading of the text
  after it (where the print repeats it, or it is not found); "blank": no text to speak of (an empty page, a title of a
  line or two, a plate, show-through);
- "contents": the entries of the site's contents on it, whose "bl." is that of the site's page.
lines.json needs only the site's pages around the lacking ones, and every page for "elsewhere".
"""
import json, re, sys
from difflib import SequenceMatcher
sys.path.insert(0, __import__("os").path.dirname(__file__)); import book

meta = json.load(open(sys.argv[1])); lines = json.load(open(sys.argv[2])); vl = json.load(open(sys.argv[3]))
norm = lambda s: re.sub(r"[^a-zß-ÿ]", "", s.lower().replace("ĳ", "ij"))
pages = {}
for L in lines: pages.setdefault(L["p"], []).append(L)
anchor = {}                                          # h-anchor -> (page, line)
for L in lines:
    if L["a"]: anchor[L["a"]] = (L["p"], L["n"])


def columns(vs):
    """The lines of a scan in reading order: where a line of print has a wide gap (two columns, as in a register),
    the left column first, then the right."""
    if not vs: return []
    mid = (min(v[0] for v in vs) + max(v[2] for v in vs)) / 2
    segs = []
    for v in vs:
        ws = v[6]; words = v[5].split()
        if len(ws) != len(words): segs.append((0, v[5])); continue
        cut = [i for i in range(1, len(ws)) if ws[i][0] - ws[i - 1][2] > 0.06 * (v[2] - v[0] + 1)]
        parts = [(0, len(ws))] if not cut else [(0, cut[0]), (cut[0], len(ws))]
        for a, b in parts: segs.append((int(ws[a][0] > mid), " ".join(words[a:b])))
    two = sum(c for c, _ in segs) >= 5
    return [t for c, t in segs if c == 0] + [t for c, t in segs if c == 1] if two else [t for _, t in segs]


def text(s):
    """The lines of print of scan s (1-based), without the lines of a number only."""
    return [x for x in columns(vl.get(str(s - 1), [])) if not re.fullmatch(r"[\divxlcIVXLC\s.\[\]()-]+", x.strip())]


def letters(body):
    """The letters of a scan's text in words of four letters or more: show-through and specks on an empty page give
    some letters, but few words."""
    return sum(len(w) for x in body for w in re.findall(r"[^\W\d_]{4,}", x))


def find(body, site, start=0, upto=None, tries=6):
    """The index in site (a page's lines) where body (a scan's lines) begins: the first line of print that the text
    has (a part's title, "DEEL I.", may not be in it), anywhere in a line of the text, for a page often begins in the
    middle of a sentence. None when the text does not have it."""
    upto = len(site) if upto is None else upto
    for k in range(min(tries, len(body))):
        want = norm(body[k])[:30]
        if len(want) < 12: continue
        for i in range(start, upto):
            t = norm(site[i]["t"])
            blk = SequenceMatcher(None, want, t, autojunk=False).find_longest_match(0, len(want), 0, len(t))
            if blk.size >= 0.6 * len(want):
                while k > 0 and i > start and norm(body[k - 1]) and norm(body[k - 1]) == norm(site[i - 1]["t"]):
                    k -= 1; i -= 1                    # a short line above it that the text has too: "D."
                return i
    return None


def share(body, site, start):
    """How much of a scan's text is in the site's lines from start on: the share of its pieces of 12 letters that are
    there (the OCR of the scan has its errors; the text, a page further on, is not that page's text)."""
    big = "".join(norm(L["t"]) for L in site[start:])
    rows = [norm(x) for x in body]
    sh = [r[i:i + 12] for r in (rows[1:] if len(rows) > 3 else rows) if len(r) >= 20 for i in range(0, len(r) - 12, 6)]
    return sum(x in big for x in sh) / len(sh) if sh else 1.0


ok, _ = book.at_pages(meta)
gaps = [(a, sa, b, sb) for (a, sa), (b, sb) in zip(ok, ok[1:]) if b - a > 1 and sb - sa == b - a]
# How much of a scan's text the site has of the page itself, on the pages around the lacking ones: the measure of
# this book's OCR (an old print's can be poor). A lacking page's text is on a page of the site when it has a good
# part of that.
base = sorted(share(text(s), pages[p], 0) for a, sa, b, sb in gaps for p, s in ((a, sa), (b, sb)) if pages.get(p))
BASE = base[len(base) // 2] if base else 0.8
LOW = max(0.08, 0.4 * BASE)
size = sorted(letters(text(s)) for a, sa, b, sb in gaps for s in (sa, sb))
FULL = size[len(size) // 2] if size else 1500           # the letters of an ordinary page
out = []
for a, sa, b, sb in gaps:
    recs, starts = [], {a: [(0, a)], b: []}          # site page -> [(index where a printed page begins, that page)]
    pos = {a: 1, b: 0}
    for i, m in enumerate(range(a + 1, b)):
        s = sa + 1 + i; body = text(s)
        rec = {"page": m, "scan": s, "begins_at": None, "first_words": " ".join(body[:1])[:60], "contents": []}
        recs.append(rec)
        alpha = sum(len(re.findall(r"[^\W\d_]", x)) for x in body)
        if letters(body) < 40 or letters(body) < 0.4 * alpha:   # no text, or only specks (a plate, show-through)
            rec["blank"] = True; continue
        if letters(body) < 0.15 * FULL:                 # a few lines: a title page. When the next page of print
            t = norm("".join(body))[:60]                # begins with the same title, the site's heading is that
            nxt = next((text(x) for x in range(s + 1, sb + 1) if letters(text(x)) >= 40), [])   # page's, and stays
            n = norm("".join(nxt))[:len(t) + 20]       # there
            same = SequenceMatcher(None, t, n, autojunk=False).find_longest_match(0, len(t), 0, len(n)).size
            if t and same >= 0.6 * len(t): rec["title"] = True; continue
        for P in (a, b):
            site = pages.get(P, [])
            if P == b and starts[b]: continue           # once a page is found on the page after, the rest are too
            if share(body, site, pos[P] if P == a else 0) < LOW: continue
            j = find(body, site, pos[P], None if P == a else min(len(site), 8), 15)
            if j is not None and share(body, site, j) >= LOW:
                rec["begins_at"] = "p%d.%d" % (P, site[j]["n"]); starts[P].append((j, m)); pos[P] = j + 1; break
    if starts[b]:                    # the site's page after holds a lacking page: where its own text begins
        j = find(text(sb), pages.get(b, []), starts[b][-1][0] + 1)
        starts[b].append((j if j is not None else len(pages.get(b, [])), b))
    for x in meta.get("toc") or []:
        if x[0] not in anchor: continue
        P, n = anchor[x[0]]
        if P not in starts or not starts[P]: continue
        idx = next((k for k, L in enumerate(pages[P]) if L["n"] == n), None)
        if idx is None: continue
        on = max((st for st in starts[P] if st[0] <= idx), default=None)
        if on and on[1] != P:
            next(r for r in recs if r["page"] == on[1])["contents"].append([x[0], x[1], x[2], "bl. %d" % on[1]])
    out.extend(recs)
flat = {P: "".join(norm(L["t"]) for L in Ls) for P, Ls in pages.items()}
LISTS = ("contents", "inhoud", "inhalt", "register", "index", "bladwijzer")
numbered = lambda xs: bool(xs) and sum(bool(re.search(r"\d[\s.,;:)]*$", x)) for x in xs) >= 0.4 * len(xs)
for rec in out:                                      # not next to it: anywhere in the site's text (all of it, when
    if rec["begins_at"] or rec.get("blank"): continue  # lines.json has every page)
    body = text(rec["scan"]); head = norm(" ".join(body[:2]))
    prev = next((r for r in out if r["page"] == rec["page"] - 1), None)
    before = pages.get(max((p for p, _ in ok if p < rec["page"]), default=-1), [])
    if (numbered([x for x in body]) or numbered([L["t"] for L in before])   # its lines end in a page number, or the
            or any(SequenceMatcher(None, head[:len(w)], w).ratio() >= (0.6 if len(w) > 5 else 0.8) for w in LISTS)
            or (prev and prev.get("list"))):           # site's page before; or its head says so; or the page before
        rec["list"] = True; rec["elsewhere"] = None; continue                            # is one
    rows = [norm(x) for x in body]
    sh = [r[i:i + 12] for r in (rows[1:] if len(rows) > 3 else rows) if len(r) >= 20 for i in range(0, len(r) - 12, 6)]
    left, got = set(range(len(sh))), []                # the three pages of the site with most of it: a page of
    for _ in range(3):                                 # notes has each under another page; a table of contents
        hit = max(((sum(sh[i] in t for i in left), P) for P, t in flat.items()), default=(0, None))   # or a register
        if not hit[0]: break                           # has its titles and names all over the book
        got.append(hit[1]); left -= {i for i in left if sh[i] in flat[hit[1]]}
    rec["elsewhere"] = "p%d" % got[0] if sh and 1 - len(left) / len(sh) >= LOW else None
    if not rec["elsewhere"] and letters(text(rec["scan"])) < 0.15 * FULL: rec["title"] = True
print(json.dumps(out, ensure_ascii=False, indent=1))
print("text of a page on the site's page itself: %.2f (median), so a lacking page's text counts from %.2f"
      % (BASE, LOW), file=sys.stderr)
