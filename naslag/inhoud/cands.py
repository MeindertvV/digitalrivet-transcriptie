"""Candidate headings with their place in print: cands.json."""
import json, re, sys, statistics, pymupdf
sys.path.insert(0, __import__("os").path.dirname(__file__)); import slant as SL
from difflib import SequenceMatcher
doc = pymupdf.open(sys.argv[5]); lines = json.load(open(sys.argv[1])); vl = json.load(open(sys.argv[2])); OFF = int(sys.argv[4])
norm = lambda s: re.sub(r"[^a-z0-9§]", "", s.lower())
ROMAN = re.compile(r"^([IVX]+|[A-Z]|[a-z]|\d+e?)\.\s")
def margins(vs):
    full = [v for v in vs if v[2] - v[0] > 450 and v[4] > 10.5]
    if len(full) < 3: full = [v for v in vs if v[2] - v[0] > 300] or vs
    return statistics.median(v[0] for v in full), statistics.median(v[2] for v in full)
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
for i, L in enumerate(lines):
    nxt = lines[i + 1] if i + 1 < len(lines) else None
    t = L["t"]
    if L["nt"] or not t: continue
    alone = L["p0"] and (nxt is None or nxt["p0"] or nxt["h"])
    letters = re.sub(r"[^A-Za-zÀ-ÿ]", "", t)
    caps = sum(c.isupper() for c in letters) / max(1, len(letters))
    cand = L["h"] or (alone and len(t) <= 110)
    if not cand: continue
    vs = vl.get(str(L["p"] + OFF), [])
    best, bj, bk, bscore = 0, None, 1, -9
    nt = norm(t); vf = vfrac(vs); here = frac[(L["p"], L["n"])]
    for j in range(len(vs)):
        for k in (1, 2):
            if j + k > len(vs): continue
            s = norm(" ".join(v[5] for v in vs[j:j + k]))
            r = SequenceMatcher(None, nt, s).ratio()
            score = r - 0.3 * abs(vf[j] - here)
            if score > bscore: bscore, best, bj, bk = score, r, j, k
    rec = dict(L, caps=round(caps, 2), alone=alone, match=round(best, 2))
    if bj is not None and best > 0.6:
        lm, rm = margins(vs); grp = vs[bj:bj + bk]
        x0, x1 = min(v[0] for v in grp), max(v[2] for v in grp)
        prev = vs[bj - 1] if bj > 0 else None; after = vs[bj + bk] if bj + bk < len(vs) else None
        rec.update(vis=bk, lg=round(x0 - lm), rg=round(rm - x1), ht=max(v[4] for v in grp),
                   above=(grp[0][1] - prev[3]) if prev else None, below=(after[1] - grp[-1][3]) if after else None,
                   vt=" | ".join(v[5] for v in grp), nexth=after[4] if after else None, nextt=after[5][:40] if after else None)
        rec["ital"], rec["sl"] = SL.slant(doc, L["p"] + OFF, [w for v in grp for w in v[6]])
        if bk == 2:   # its last line on its own, set apart: a heading the sentence runs into
            last = grp[-1]
            rec.update(lgL=round(last[0] - lm), rgL=round(rm - last[2]), vtL=last[5],
                       italL=SL.slant(doc, L["p"] + OFF, last[6])[0])
    out.append(rec)
json.dump(out, open(sys.argv[3], "w"), ensure_ascii=False)
print(len(out), sum(1 for x in out if x["h"]), sum(1 for x in out if "lg" in x))
