"""The contents of Kersten, De gereformeerde dogmatiek, deel 1, rebuilt from the book itself.

Level 1: the chapters of the printed INHOUD (scan 426). Below them the lines the print sets as headings, by their
typography on the scan (centred capitals, right-aligned italic, an italic line of its own at the margin; italic
measured on the scan, as the text often lacks it). The level comes from that typography, and where the typography is
the same, from what the text says the parts are ("drie daden, n.l. de onderhouding, de medewerking en de regeering"):
ovr.json. Lines that only lead into Bible texts in small print, and the items of a list, are no headings. Headings the
text of the site lacks (the top line of a page, taken for a running head) come from the scan's OCR; their place is the
first line below them.
"""
import json, re, sys
kinds = json.load(open(sys.argv[1]))
INHOUD = [("Voorwoord", 5), ("Inleiding", 7), ("De natuurlijke Godskennis", 14), ("Van het Woord Gods", 28),
          ("Van het Wezen Gods", 53), ("Van Gods Namen", 63), ("Van de Eigenschappen Gods", 73),
          ("Van de Drieëenheid Gods", 126), ("Van Gods Besluit", 146), ("De Praedestinatie", 164),
          ("Het Verbond der Verlossing", 197), ("Van de Schepping", 207), ("De Engelen", 216), ("De Mensch", 226),
          ("Gods Beeld", 234), ("De Voorzienigheid Gods", 241), ("Het Verbond der Werken", 258), ("De val", 280),
          ("De erfzonde", 293), ("De dadelijke zonde", 298), ("Van de straf der zonde", 302),
          ("Het Verbond der Genade", 308), ("Van den Middelaar", 343)]
# on the scan, not in the text: (page, line it stands above, title as printed)
MISSING = [(135, 1, "Van God den Vader."), (148, 1, "Definitie."), (154, 16, "onafhankelijk."), (199, 1, "Bewijzen."),
           (202, 1, "Het werk der Partijen."), (233, 1, "Niet onnoozel geschapen."), (247, 1, "Daden der voorzienigheid."),
           (373, 1, "A. Het profetisch ambt."), (409, 1, "De Zone Gods."), (411, 1, "Waarachtig mensch.")]
CAPS = {"DE ONMEDEDEELBARE EIGENSCHAPPEN.": "De onmededeelbare eigenschappen",
        "DE MEDEDEELBARE EIGENSCHAPPEN.": "De mededeelbare eigenschappen",
        "I. DE NOODZAKELIJKHEID VAN DEN MIDDELAAR.": "I. De noodzakelijkheid van den Middelaar",
        "II. DE NAMEN VAN DEN MIDDELAAR DES VERBONDS.": "II. De namen van den Middelaar des verbonds",
        "III. VAN DE AMBTEN.": "III. Van de ambten", "IV. DE NATUREN DES MIDDELAARS.": "IV. De naturen des Middelaars"}
OVR = json.load(open(sys.argv[2])) if len(sys.argv) > 2 else {}   # "p.n": level, or 0 to leave out; "title p.n": title
# a heading of a series whose line runs on into a list in the text: (page, line, title)
SERIES = [(395, 11, "a. geestelijke zegeningen.")]
ENUM = re.compile(r"^(§\s*\d+|[IVX]+|[A-Z]|[a-z]|\d+e?)\.\s")
def enum_type(t):
    m = ENUM.match(t)
    if not m: return None
    e = m.group(1)
    return "§" if e.startswith("§") else "roman" if re.fullmatch(r"[IVX]+", e) and len(e) > 1 or e in ("I", "V", "X") and False else \
        "upper" if re.fullmatch(r"[A-Z]", e) else "lower" if re.fullmatch(r"[a-z]", e) else "num"

heads = []
for x in kinds:
    k = x["kind"]; key = "%d.%d" % (x["p"], x["n"])
    if x["t"] in CAPS: k = "caps"
    if k.startswith("-") or k == "chapter": continue
    if x["p"] <= 6: continue                                          # the preface's signature
    t = x["t"].strip()
    if k == "side":
        if t[-1:] not in ".?)" : continue                             # an item of a list that runs on
        if (x.get("above") or 99) < 14 and (x.get("below") or 99) < 14: continue   # a tight list
    if k == "right" and t[-1:] in ",;:": continue
    heads.append(dict(p=x["p"], n=x["n"], t=t, kind=k, a=x["a"], proofs=(x.get("nexth") or 99) < 10.5,
                      enum=enum_type(t), key=key, intext=True))
RUNIN = {(154, 16)}   # set apart in print, but in the text the end of the sentence before it
for p, n, t in MISSING:
    heads.append(dict(p=p, n=n, t=t, kind="right", a=None, proofs=False, enum=enum_type(t), key="%d.%d" % (p, n),
                      intext=(p, n) in RUNIN))
for p, n, t in SERIES:
    heads.append(dict(p=p, n=n, t=t, kind="side", a=None, proofs=False, enum=enum_type(t), key="%d.%d" % (p, n), intext=True))
heads.sort(key=lambda h: (h["p"], h["n"], h["intext"]))

# a series of side headings (a. b. c. …) stays when one of them opens text; one that only leads into proofs goes
def series_ok(hs):
    keep = set(); i = 0
    side = [h for h in hs if h["kind"] == "side"]
    groups, cur = [], []
    for h in side:
        if h["enum"] in ("lower", "upper", "num") and cur and cur[-1]["enum"] == h["enum"]: cur.append(h)
        else:
            if cur: groups.append(cur)
            cur = [h]
    if cur: groups.append(cur)
    for g in groups:
        if g[0]["enum"] is None:
            keep |= {h["key"] for h in g if not h["proofs"]}
        elif any(not h["proofs"] for h in g):
            keep |= {h["key"] for h in g}
    return keep

# chapters
chap = []
for title, page in INHOUD:
    at = next((x for x in kinds if x["p"] == page and x["kind"] == "chapter"), None)
    chap.append(dict(p=page, n=at["n"] if at else 1, t=title, kind="chapter", a=at["a"] if at else None,
                     key="%d.%d" % (page, at["n"] if at else 1), intext=bool(at), level=1))
out = []
for ci, c in enumerate(chap):
    end = chap[ci + 1]["p"] if ci + 1 < len(chap) else 10 ** 6
    hs = [h for h in heads if (h["p"], h["n"]) > (c["p"], c["n"]) and h["p"] < end]
    keep = series_ok(hs)
    hs = [h for h in hs if h["kind"] != "side" or h["key"] in keep]
    out.append(c)
    has_caps = any(h["kind"] == "caps" for h in hs)
    div = 1 if not has_caps else 1   # the level of the division in force
    last = 1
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
        ov = OVR.get(h["key"])
        if ov is not None: h["level"] = ov
        if h["level"]: out.append(h)
        last = h["level"]
def title(h):
    t = OVR.get("title " + h["key"]) or CAPS.get(h["t"], h["t"])
    if h["kind"] != "chapter":
        t = re.sub(r"(?<!\.)\.$", "", t.strip())
        t = re.sub(r"\s*\d+\s*\)$", "", t)
        if t[:1].islower() and not ENUM.match(t): t = t[0].upper() + t[1:]
    return t
res = [dict(at="p%d.%d" % (h["p"], h["n"]), title=title(h), page="bl. %d" % h["p"], level=h["level"],
            anchor=h.get("a"), in_text=h["intext"], print=h["kind"]) for h in out]
doc = {"work": "kersten-dogmatiek-1",
       "made": "2026-12-21",
       "how": __doc__.strip(),
       "toc": [[r["at"], r["title"], r["page"], r["level"]] for r in res],
       "headings": res,
       "not_in_text": [{"page": p, "line": n, "printed": t} for p, n, t in MISSING if (p, n) not in RUNIN]
                      + [{"page": 146, "line": 1, "printed": "VAN GODS BESLUIT"}]}
Path = __import__("pathlib").Path
out_file = Path(sys.argv[3] if len(sys.argv) > 3 else "toc_new.json")
out_file.write_text("{\n" + ",\n".join(
    '"%s": %s' % (k, "[\n" + ",\n".join(json.dumps(x, ensure_ascii=False) for x in v) + "\n]" if isinstance(v, list)
                  else json.dumps(v, ensure_ascii=False)) for k, v in doc.items()) + "\n}\n", encoding="utf-8")
for r in res:
    print(f"{r['at']:<8} {r['level']} {'  ' * (r['level'] - 1)}{r['title']}{'' if r['in_text'] else '   [alleen op de scan]'}  ({r['print']})")
print(len(res), "entries")
