"""Lines of print that look like headings and are not in the site's text: a draft for "missing" in <work>.json.

    python missing.py lines.json vlines.json <scans.json or offset> scan.pdf missing.json

A line of the scan is one when it is not, as a whole, in the text of its page at about the same height (the words of
a heading often come back in the text below it), it is of body size or larger, it is set as a heading (centred,
right-aligned, in italic or in capitals; not running from margin to margin, not a long line in roman, not ending in a
comma or a hyphen, not holding the end of a word broken off on the line above, which some OCRs set at the end of the
next line and so make it look indented), and it does not come back on other pages (a running head). Each comes with the line
of the text it stands above: its place in "missing". OCR errors give some that are in the text after all, and a line
of the text that the site lost is not always a heading: every one is to be checked on the scan.
"""
import json, re, sys
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path
import pymupdf
sys.path.insert(0, __import__("os").path.dirname(__file__)); import book, slant as SL

lines = json.load(open(sys.argv[1])); vl = json.load(open(sys.argv[2])); SCAN = book.scans(sys.argv[3])
doc = pymupdf.open(sys.argv[4]); H, W, K, KW = book.body(vl)
norm = book.norm
pages = {}
for L in lines: pages.setdefault(L["p"], []).append(L)
seen = Counter(norm(v[5]) for vs in vl.values() for v in vs if len(norm(v[5])) >= 4)


def found(t, text, here):
    """Whether the text holds the line as a whole, up to OCR errors, near the same share of the page (here): the line
    against the stretch of text at each place where a 5-letter piece of it stands."""
    for i in range(0, max(1, len(t) - 4)):
        g = t[i:i + 5]; a = text.find(g)
        while a >= 0:
            w = text[max(0, a - i - 3):a - i + len(t) + 3]
            m = SequenceMatcher(None, t, w, autojunk=False)
            if sum(b.size for b in m.get_matching_blocks()) / len(t) >= 0.85 and abs(a / len(text) - here) < 0.15:
                return True
            a = text.find(g, a + 1)
    return False


out = []
for p in sorted(pages):
    sc = SCAN(p)
    if sc is None or str(sc) not in vl: continue
    vs = vl[str(sc)]
    text = "".join(norm(L["t"]) for L in pages[p]) or "-"
    lm, rm = book.margins(vs, K, KW)
    tot = sum(len(norm(v[5])) for v in vs) or 1; acc = 0
    for j, v in enumerate(vs):
        t = norm(v[5]); here = acc / tot; acc += len(t)
        lg, rg = (v[0] - lm) / KW, (rm - v[2]) / KW
        if len(t) < 4 or v[4] < 10.5 * K or (lg < 30 and rg < 30) or seen[t] >= 3: continue
        if v[5].rstrip()[-1:] in ",;-" or re.search(r"(^|\s)-\w", v[5]) or found(t, text, here): continue
        # the line of the text it stands above: the first whose start the next lines of print hold
        below = norm(" ".join(x[5] for x in vs[j + 1:j + 4]))
        at = next((L["n"] for L in pages[p] if len(norm(L["t"])) >= 6 and norm(L["t"])[:12] in below), None)
        caps = sum(c.isupper() for c in v[5] if c.isalpha()) / max(1, sum(c.isalpha() for c in v[5]))
        ital = SL.slant(doc, sc, v[6], KW)[0] or 0
        if not (rg <= 15 and lg >= 60 or abs(lg - rg) < 40 and lg > 30 or ital >= 0.7 or caps > 0.7): continue
        if ital < 0.7 and caps <= 0.7 and v[2] - v[0] > 0.6 * W: continue
        out.append(dict(page=p, line=at, printed=v[5], top=j == 0, lg=round(lg), rg=round(rg), ital=ital, caps=round(caps, 2)))
Path(sys.argv[5]).write_text("[\n" + ",\n".join(json.dumps(x, ensure_ascii=False) for x in out) + "\n]\n", encoding="utf-8")
for x in out:
    print(f"{x['page']:>4}.{x['line'] or '?':<3} {'top ' if x['top'] else '    '}lg{x['lg']:>4} rg{x['rg']:>4} "
          f"italic {x['ital'] if x['ital'] is not None else '-':<4} {x['printed']}")
print(len(out), "lines of print not in the text")
