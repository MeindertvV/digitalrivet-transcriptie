"""Printed pages the site lacks: their text is on the site's page before, and so are their headings' page numbers.

    python pages.py meta.json lines.json vlines.json

A page is lacking when meta.json's naslag.scan.at has the pages before and after it, not it (Bavinck's first page of a
chapter, which has no page number at its head, is one). For each: the scan that holds it (1-based, as in `at`), the
line of the site's page before where it begins (that line holds the first words of the scan's text), and
the entries of the site's contents on it, whose "bl." is one too low. Prints JSON.
"""
import json, re, sys
from difflib import SequenceMatcher

meta = json.load(open(sys.argv[1])); lines = json.load(open(sys.argv[2])); vl = json.load(open(sys.argv[3]))
at = meta["naslag"]["scan"]["at"]; scan = {p: s for p, s in at}
norm = lambda s: re.sub(r"[^a-zà-ÿ]", "", s.lower().replace("ĳ", "ij"))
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


out = []
for m in range(min(scan), max(scan) + 1):
    if m in scan or m - 1 not in scan or m + 1 not in scan: continue
    s = next(iter(range(scan[m - 1] + 1, scan[m + 1])), None)       # the scan between (1-based)
    if s is None: continue
    body = [x for x in columns(vl.get(str(s - 1), [])) if not re.fullmatch(r"[\d\s.]+", x.strip())]
    site = pages.get(m - 1, []); begins = None
    for k in range(min(6, len(body))):                # the first line of print that the text has (a part's title,
        want = norm(body[k])[:30]                     # "DEEL I.", may not be in it), anywhere in a line of the text:
        if len(want) < 12: continue                   # a page often begins in the middle of a sentence
        for i, L in enumerate(site):
            t = norm(L["t"])
            blk = SequenceMatcher(None, want, t, autojunk=False).find_longest_match(0, len(want), 0, len(t))
            if blk.size >= 0.6 * len(want):
                while k > 0 and i > 0 and norm(body[k - 1]) and norm(body[k - 1]) == norm(site[i - 1]["t"]):
                    k -= 1; i -= 1                    # a short line above it that the text has too: "D."
                begins = site[i]["n"]; break
        if begins: break
    toc = [x for x in meta.get("toc", []) if x[0] in anchor and anchor[x[0]][0] == m - 1
           and begins is not None and anchor[x[0]][1] >= begins]
    out.append({"page": m, "scan": s, "begins_at": "p%d.%d" % (m - 1, begins) if begins else None,
                "first_words": " ".join(body[:1])[:60],
                "contents": [[x[0], x[1], x[2], "bl. %d" % m] for x in toc]})
print(json.dumps(out, ensure_ascii=False, indent=1))
