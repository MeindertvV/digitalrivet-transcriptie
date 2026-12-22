"""Candidate headings with their place in print: cands.json.

    python cands.py lines.json vlines.json cands.json <scans.json or offset> scan.pdf

scans.json: {printed page: scan (0-based)}, from meta.json's naslag.scan.at; or one offset for every page. A page of
the site whose next page has no scan of its own (a part's title page, a plate, the site's pages joined) holds the
text of the scans up to the next one: its lines are looked for there too, when its own scan has no match.
Sizes are measured on the book's own body text: H, its line height, and W, the width of a full line. K = H / 11.6 and
KW = W / 617 scale the measures, which are Kersten's (H 11.6, W 617), to this book (book.body); each candidate carries
them."""
import json, re, sys, statistics, pymupdf
sys.path.insert(0, __import__("os").path.dirname(__file__)); import slant as SL, book
from difflib import SequenceMatcher
doc = pymupdf.open(sys.argv[5]); lines = json.load(open(sys.argv[1])); vl = json.load(open(sys.argv[2]))
SCAN = book.scans(sys.argv[4]); H, W, K, KW = book.body(vl)
print("body: line height %.1f, full line %d (K %.2f, KW %.2f)" % (H, W, K, KW))
norm = lambda s: re.sub(r"[^a-z0-9§]", "", s.lower())
ROMAN = re.compile(r"^([IVX]+|[A-Z]|[a-z]|\d+e?)\.\s")
out = []
pos = {}
for L in lines: pos.setdefault(L["p"], []).append(L)
frac = {}
for pg, ls in pos.items():
    tot = sum(len(x["t"]) for x in ls) or 1; acc = 0
    for x in ls: frac[(pg, x["n"])] = (acc + len(x["t"]) / 2) / tot; acc += len(x["t"])
def vfrac(vs):
    big = [v for v in vs]; tot = sum(len(v[5]) for v in big) or 1; acc = 0; f = []
    for v in big: f.append((acc + len(v[5]) / 2) / tot); acc += len(v[5])
    return f
def match(nt, vs, here):
    """The line or two of print that the text's line is, and how well: its letters, less a little for being far from
    where on the page the text has it."""
    best, bj, bk, bscore = 0, None, 1, -9
    vf = vfrac(vs)
    for j in range(len(vs)):
        for k in (1, 2):
            if j + k > len(vs): continue
            s = norm(" ".join(v[5] for v in vs[j:j + k]))
            r = SequenceMatcher(None, nt, s).ratio()
            score = r - 0.3 * abs(vf[j] - here)
            if score > bscore: bscore, best, bj, bk = score, r, j, k
    return best, bj, bk
for i, L in enumerate(lines):
    nxt = lines[i + 1] if i + 1 < len(lines) else None
    t = L["t"]
    if L["nt"] or not t: continue
    alone = L["p0"] and (nxt is None or nxt["p0"] or nxt["h"])
    letters = re.sub(r"[^A-Za-zÀ-ÿ]", "", t)
    caps = sum(c.isupper() for c in letters) / max(1, len(letters))
    cand = L["h"] or (alone and len(t) <= 110)
    if not cand: continue
    sc = SCAN(L["p"]); vs = vl.get(str(sc), []) if sc is not None else []
    on = [sc] * len(vs)                      # the scan of each line of print
    nt = norm(t); here = frac[(L["p"], L["n"])]
    best, bj, bk = match(nt, vs, here)
    if best <= 0.6 and sc is not None and SCAN(L["p"] + 1) is None:
        more, mon = list(vs), list(on)
        for s2 in range(sc + 1, sc + 4):
            if any(SCAN(q) == s2 for q in range(L["p"] - 2, L["p"] + 9)) or str(s2) not in vl: break
            more += vl[str(s2)]; mon += [s2] * len(vl[str(s2)])
        if len(more) > len(vs):
            b2 = match(nt, more, here)
            if b2[0] > best: (best, bj, bk), vs, on = b2, more, mon
    rec = dict(L, caps=round(caps, 2), alone=alone, match=round(best, 2), K=round(K, 4), KW=round(KW, 4), scan=sc)
    if bj is not None and best > 0.6:
        sc = on[bj]; lm, rm = book.margins([v for v, s in zip(vs, on) if s == sc], K, KW); grp = vs[bj:bj + bk]
        x0, x1 = min(v[0] for v in grp), max(v[2] for v in grp)
        prev = vs[bj - 1] if bj > 0 else None; after = vs[bj + bk] if bj + bk < len(vs) else None
        rec.update(vis=bk, lg=round(x0 - lm), rg=round(rm - x1), ht=max(v[4] for v in grp),
                   above=(grp[0][1] - prev[3]) if prev else None, below=(after[1] - grp[-1][3]) if after else None,
                   vt=" | ".join(v[5] for v in grp), nexth=after[4] if after else None, nextt=after[5][:40] if after else None)
        rec["ital"], rec["sl"] = SL.slant(doc, sc, [w for v in grp for w in v[6]], KW)
        if bk == 2:   # its last line on its own, set apart: a heading the sentence runs into
            last = grp[-1]
            rec.update(lgL=round(last[0] - lm), rgL=round(rm - last[2]), vtL=last[5],
                       italL=SL.slant(doc, sc, last[6], KW)[0])
    out.append(rec)
json.dump(out, open(sys.argv[3], "w"), ensure_ascii=False)
print(len(out), sum(1 for x in out if x["h"]), sum(1 for x in out if "lg" in x))
