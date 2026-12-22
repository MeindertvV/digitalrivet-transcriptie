"""The book's printed table of contents, read from the scan's OCR: a draft for "inhoud" in <work>.json.

    python inhoud.py vlines.json [first scan] [last scan]

Without scans it takes the pages where many lines end in a page number (an INHOUD, a register too: pick the right
ones and give them). An entry is a line ending in a number, with the lines before it that have none and start at the
left (a title on two lines). A centred line without a number ("HOOFDSTUK I.", "PRINCIPIA IN HET ALGEMEEN.") is a
heading above the entries: it comes out as ["…", page of the next entry, "group"]. Dots, OCR noise, the heads of
the columns ("Paragraaf. Bladz.") and "INHOUD" go; the titles keep the print's spelling and are to be checked on the
scan.
"""
import json, re, sys
sys.path.insert(0, __import__("os").path.dirname(__file__)); import book

vl = json.load(open(sys.argv[1])); H, W, K, KW = book.body(vl)
END = re.compile(r"^(.*?)[\s.·…,_-]*(?:blz\.?|bl\.?|p\.)?\s*(\d{1,4})\s*$")
HEAD = {"inhoud", "pag", "bladz", "blz", "bl", "paragraaf", "par", "hoofdstuk", "blad", "zijde", "vii", "viii", "ix", "x"}


def entries(vs):
    nums = [v for v in vs if END.match(v[5].strip())]
    if not nums: return []
    lm, rm = min(v[0] for v in nums), max(v[2] for v in nums)
    out, pend, group = [], [], []
    for v in vs:
        t = v[5].strip(); m = END.match(t); words = re.findall(r"[a-zà-ÿ]+", t.lower())
        if words and all(w in HEAD for w in words) and not t.upper().startswith("HOOFDSTUK"): continue
        if m and m.group(1).strip():
            if group: out.append([" ".join(group), int(m.group(2)), "group"]); group = []
            out.append([" ".join(pend + [m.group(1).strip(" .")]), int(m.group(2))]); pend = []
        elif m: pend = []                                   # a page number alone
        elif len(re.sub(r"\W", "", t)) <= 2: continue
        elif (v[0] - lm) / KW > 30 and abs((v[0] - lm) - (rm - v[2])) / KW < 60:
            group.append(t.strip(" .")); pend = []          # centred: a heading above the entries
        else:
            pend.append(re.sub(r"^INHOUD\.?\s*(pag\.?)?\s*", "", t, flags=re.I))
    return out


if len(sys.argv) > 2:
    a, b = int(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else int(sys.argv[2])
    picked = [str(s) for s in range(a, b + 1)]
else:
    picked = [s for s, vs in vl.items()
              if len(vs) >= 6 and sum(bool(END.match(v[5].strip())) for v in vs) >= 0.4 * len(vs)]
    print("scans that look like an INHOUD or a register:", ", ".join(picked), file=sys.stderr)
res = [e for s in picked for e in entries(vl[s])]
print("[\n" + ",\n".join(json.dumps(e, ensure_ascii=False) for e in res) + "\n]")
