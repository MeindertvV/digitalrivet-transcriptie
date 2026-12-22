"""The contents of a naslagwerk, rebuilt from the book itself: <work>.toc.json.

    python build.py kinds.json <work>.json <out.json>

Level 1: the chapters of the printed INHOUD. Below them the lines the print sets as headings, by their typography on
the scan (centred capitals, right-aligned italic, an italic line of its own at the margin, the end of a sentence set
apart on the right; italic measured on the scan, as the text often lacks it). The level comes from that typography,
and where the typography is the same, from what the text says the parts are: the work's file (<work>.json). Lines that
only lead into Bible texts in small print, and the items of a list, are no headings. Headings the text of the site
lacks (the top line of a page, taken for a running head) come from the scan's OCR; their place is the first line below
them.

<work>.json: "inhoud" [[title, page]] (the printed INHOUD); "missing" [[page, line, printed]] (on the scan, not in the
text, above that line); "runin" [[page, line]] (of those, the ones that are the end of that line's sentence);
"caps" {printed: title}; "series" [[page, line, printed]] (a heading of a series whose line runs on into a list);
"split" {"p.n": [[title, level, line?], …]} (one printed line with two headings; the second at the line below);
"skip_before" (the page the text begins: the lines before it are no headings); "end" (the page where the headings
stop being read: a register in two columns, which these tools do not read well); "enum_levels" {"§": 2, "upper": 3, …}
(the level of a heading by its number: § 1., A., a., I., 1.; where the number, not the type, says the level);
"levels" {"p.n": level, 0 to leave out}; "titles" {"p.n": title}.
A chapter's line is its large heading on its page, or else the line of that page with its title.
"""
import json, re, sys
from difflib import SequenceMatcher
from pathlib import Path

kinds = json.load(open(sys.argv[1]))
CFG = json.load(open(sys.argv[2]))
WORK = Path(sys.argv[2]).name.removesuffix(".json")
OUT = Path(sys.argv[3])
INHOUD = CFG["inhoud"]
MISSING = [tuple(m) for m in CFG.get("missing", [])]
RUNIN = {tuple(r) for r in CFG.get("runin", [])}
CAPS = CFG.get("caps", {})
SERIES = [tuple(s) for s in CFG.get("series", [])]
SPLIT = CFG.get("split", {})
LEVELS = CFG.get("levels", {})
TITLES = CFG.get("titles", {})
ENUM_LEVELS = CFG.get("enum_levels", {})
MISSED = {"%d.%d" % (p, n) for p, n, _ in MISSING}     # a level given there is the missing heading's, not its line's
SKIP = CFG.get("skip_before", 0)
END = CFG.get("end")
ENUM = re.compile(r"^(§\s*\d+|[IVX]+|[A-Z]|[a-z]|\d+e?)\.\s")
norm = lambda s: re.sub(r"[^a-zà-ÿ]", "", s.lower())


def enum_type(t):
    m = ENUM.match(t)
    if not m: return None
    e = m.group(1)
    return "§" if e.startswith("§") else "upper" if re.fullmatch(r"[A-Z]", e) else \
        "lower" if re.fullmatch(r"[a-z]", e) else "roman" if re.fullmatch(r"[IVX]+", e) else "num"


def tail(text, printed):
    """The end of the sentence that the print sets apart: as many words of the text as the printed line has letters."""
    want, words = len(norm(re.sub(r"\d+\s*\)", "", printed))), text.split()
    for k in range(1, len(words) + 1):
        if len(norm(" ".join(words[-k:]))) >= want: return " ".join(words[-k:])
    return text


heads = []
for x in kinds:
    k = x["kind"]; key = "%d.%d" % (x["p"], x["n"])
    if x["t"] in CAPS: k = "caps"
    if (k.startswith("-") and (key not in LEVELS or key in MISSED)) or k == "chapter": continue
    if x["p"] < SKIP or (END and x["p"] >= END): continue
    t = x["t"].strip()
    if k == "runin": t = tail(t, x["vtL"]); k = "right"
    if k == "side" and key not in LEVELS:
        if t[-1:] not in ".?)": continue                             # an item of a list that runs on
        if (x.get("above") or 99) < 14 * x["K"] and (x.get("below") or 99) < 14 * x["K"]: continue   # a tight list
    if k == "right" and t[-1:] in ",;:" and key not in LEVELS: continue
    heads.append(dict(p=x["p"], n=x["n"], t=t, kind=k, a=x["a"], proofs=(x.get("nexth") or 99) < 10.5 * x["K"],
                      enum=enum_type(t), key=key, intext=True))
for p, n, t in MISSING:
    caps = sum(c.isupper() for c in t if c.isalpha()) / max(1, sum(c.isalpha() for c in t))
    heads.append(dict(p=p, n=n, t=t, kind="caps" if caps > 0.7 else "right", a=None, proofs=False, enum=enum_type(t), key="%d.%d" % (p, n),
                      intext=(p, n) in RUNIN))
for p, n, t in SERIES:
    heads = [h for h in heads if h["key"] != "%d.%d" % (p, n)]
    heads.append(dict(p=p, n=n, t=t, kind="side", a=None, proofs=False, enum=enum_type(t), key="%d.%d" % (p, n), intext=True))
heads.sort(key=lambda h: (h["p"], h["n"], h["intext"]))


def series_ok(hs):
    """A series of side headings (a. b. c. …) stays when one of them opens text; one that only leads into proofs goes."""
    keep, groups, cur = set(), [], []
    for h in (h for h in hs if h["kind"] == "side"):
        if h["enum"] in ("lower", "upper", "num", "roman") and cur and cur[-1]["enum"] == h["enum"]: cur.append(h)
        else:
            if cur: groups.append(cur)
            cur = [h]
    if cur: groups.append(cur)
    for g in groups:
        if g[0]["enum"] is None: keep |= {h["key"] for h in g if not h["proofs"]}
        elif any(not h["proofs"] for h in g): keep |= {h["key"] for h in g}
    return keep


chap = []
for title, page in INHOUD:
    at = next((x for x in kinds if x["p"] == page and x["kind"] == "chapter"), None)
    if at is None:      # a chapter not set larger than the rest: the line of its page that has its title
        at = max((x for x in kinds if x["p"] == page), default=None,
                 key=lambda x: SequenceMatcher(None, norm(title), norm(x["t"])).ratio())
        if at is not None and SequenceMatcher(None, norm(title), norm(at["t"])).ratio() < 0.7: at = None
    chap.append(dict(p=page, n=at["n"] if at else 1, t=title, kind="chapter", a=at["a"] if at else None,
                     key="%d.%d" % (page, at["n"] if at else 1), intext=bool(at), level=1))
out = []
for ci, c in enumerate(chap):
    end = chap[ci + 1]["p"] if ci + 1 < len(chap) else 10 ** 6
    hs = [h for h in heads if (h["p"], h["n"]) > (c["p"], c["n"]) and h["p"] < end]
    keep = series_ok(hs)
    hs = [h for h in hs if h["kind"] != "side" or h["key"] in keep or h["key"] in LEVELS]
    out.append(c)
    has_caps, div = any(h["kind"] == "caps" for h in hs), 1
    for h in hs:
        if h["kind"] == "caps":
            h["level"] = 2; div = 2
        elif h["kind"] in ("right", "center") and h["enum"] == "upper" and not has_caps:
            h["level"] = 2; div = 2
        elif h["kind"] in ("right", "center"):
            h["level"] = div + 1
        else:
            prev = next((x for x in reversed(out) if x["kind"] != "side" or x["enum"] != h["enum"]), c)
            h["level"] = (prev["level"] if prev is not c else 1) + 1
        if h["enum"] in ENUM_LEVELS and h["kind"] != "caps": h["level"] = ENUM_LEVELS[h["enum"]]
        if h["key"] in LEVELS: h["level"] = LEVELS[h["key"]]
        if h["key"] in SPLIT:
            out += [dict(h, t=s[0], level=s[1], n=s[2] if len(s) > 2 else h["n"], split=True) for s in SPLIT[h["key"]]]
        elif h["level"]:
            out.append(h)


def title(h):
    if h.get("split"): return h["t"]
    t = TITLES.get(h["key"]) or CAPS.get(h["t"], h["t"])
    if h["kind"] != "chapter" and h["key"] not in TITLES:
        t = re.sub(r"\s*\d+\s*\)", "", t.strip())                      # a footnote mark
        t = re.sub(r"(?<!\.)\.$", "", t)
        if t[:1].islower() and not ENUM.match(t): t = t[0].upper() + t[1:]
    return t


res = [dict(at="p%d.%d" % (h["p"], h["n"]), title=title(h), page="bl. %d" % h["p"], level=h["level"],
            anchor=h.get("a"), in_text=h["intext"], print=h["kind"]) for h in out]
doc = {"work": WORK, "made": "2026-12-21", "how": __doc__.split("\n\n")[0].strip() + "\n\n" + __doc__.split("\n\n")[2].strip(),
       "toc": [[r["at"], r["title"], r["page"], r["level"]] for r in res],
       "headings": res,
       "not_in_text": [{"page": p, "line": n, "printed": t} for p, n, t in MISSING if (p, n) not in RUNIN]
                      + [{"page": c["p"], "line": 1, "printed": c["t"].upper()} for c in chap if not c["intext"]]}
OUT.write_text("{\n" + ",\n".join(
    '"%s": %s' % (k, "[\n" + ",\n".join(json.dumps(x, ensure_ascii=False) for x in v) + "\n]" if isinstance(v, list)
                  else json.dumps(v, ensure_ascii=False)) for k, v in doc.items()) + "\n}\n", encoding="utf-8")
for r in res:
    print(f"{r['at']:<8} {r['level']} {'  ' * (r['level'] - 1)}{r['title']}{'' if r['in_text'] else '   [alleen op de scan]'}  ({r['print']})")
print(len(res), "entries")
