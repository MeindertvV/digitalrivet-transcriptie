"""Is the numbering of a book complete? Gaps, doubles and jumps back in its headings and its paragraphs.

    ./rivet nummering                  every work; writes logs/nummering.csv and prints the counts
    ./rivet nummering --werk W02086    one work, every finding on the screen
    ./rivet nummering --koppen         only the headings (reads book.json only where a heading is missing)

The headings are the contents list of the site (structure.json, "outline"). A heading that begins with a numbered
kind (CAPUT XII, Liber tertius, Thesis 24, Epistola 30) or with a bare number (XII. De ...) belongs to the series of
that kind at its level. In a series the next number is one more, or 1 (a new book begins its chapters again).
What is not:
- gat         one or more numbers missing (IV after II);
- misgelezen  the same number twice and then one too far (IV, IV, VI): the second is a V read wrong;
- dubbel      the same number twice;
- sprong      more than LEAP numbers at once: a number read wrong, or another numbering;
- terug       a lower number that is not 1 (the series goes on from the number before it, or from this one if
              the next is one more).
A series counts with 3 headings or more, at least half of whose steps (ORDERED) are in order; else it is no numbering.

For a missing number the book tells why (reason), on the scans between the two headings around it:
- kop niet gemarkeerd   the heading stands in the text, but as a line of text (or only its roman number, alone at
                        the start or the end of a line: "facti. XXIII.");
- kop niet in inhoud    it stands there as a heading, but the contents list missed it;
- kop overgeslagen      the transcription left it out, its notes on the page name it;
- pagina zonder tekst   a scan in between has no transcribed lines (or is not in book.json);
- alleen in gedrukte inhoud   only the book's printed contents list has it;
- niet gevonden         nowhere: a printing error, or a number read wrong.

The paragraphs: a line that begins with § and a number, counted again in every chapter of the outline; a
reference (Ad Sect. V. §. 7.) does not begin a line, a legal one that does ("§.3, de exhered.") is left out. A
missing § is looked for inside the lines between (§ midden in een regel: the paragraph was not broken there).
Less sure than the headings: a chapter the outline does not have, or the verses of a Bible text, give a "terug".

Reads only; changes nothing.
"""
import argparse
import csv
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.paths import DATA, LOGS  # noqa: E402
from common.text import ordinal_word, roman_word  # noqa: E402
from common.works import folder_in, id_of  # noqa: E402

OUT = LOGS / "nummering.csv"
MIN_SERIES = 3      # fewer numbered headings of a kind: no series
ORDERED = 0.5       # share of the steps of a series that must be in order (no finding of walk())
LEAP = 10           # more numbers missing at once: a number read wrong or another numbering, not a list of gaps
HEAD = 60           # the number of a heading is looked for in its first characters
BARE = "_kaal"      # the kind of a heading that begins with a number only

# a word before the number, as printed (Cap., CAPVT, Quaest.), to the name of its series
KINDS = {
    "caput": ["caput", "capvt", "cap", "capitulum", "chapter", "hoofdstuk", "hooftstuck"],
    "liber": ["liber", "lib", "boek", "book"],
    "pars": ["pars", "deel", "part"],
    "sectio": ["sectio", "sect", "section"],
    "disputatio": ["disputatio", "disp"],
    "quaestio": ["quaestio", "quaest", "qu", "q", "vraag"],
    "articulus": ["articulus", "artic", "art"],
    "thesis": ["thesis"],
    "locus": ["locus", "loc"],
    "exercitatio": ["exercitatio", "exerc"],
    "concio": ["concio", "conc", "predicatie"],
    "sermo": ["sermo"],
    "homilia": ["homilia"],
    "lectio": ["lectio"],
    "psalmus": ["psalmus", "psal"],
    "controversia": ["controversia", "contr"],
    "tractatus": ["tractatus", "tract"],
    "epistola": ["epistola", "epist"],
    "zondag": ["zondag", "dominica"],
    "problema": ["problema", "probl"],
    "genus": ["genus"],
    "carmen": ["carmen"],
    "thema": ["thema"],
}
WORD_KIND = {w: k for k, ws in KINDS.items() for w in ws}
TOKEN = re.compile(r"[^\W\d_]+|\d+")
BARE_NUMBER = re.compile(r"\s*(?:<[^>]+>\s*)*([IVXLC]+|\d{1,3})\s*[.):](?:\s+\S|\s*$)")
# a roman number letter-spaced at the start, like the heading words: "C C." (Hottinger), "X I." (Pacius)
SPACED = re.compile(r"^(\s*(?:<[^>]+>\s*)*)((?:[IVXLC] ){1,5}[IVXLC])(?=\s*\.)")
# a label the title ends with: "De enunciationibus ... collatis. Cap. IX."
LAST = re.compile(r"[.,;:]\s*([^\W\d_]+)\.?\s+([^\W\d_]+|\d+)\.?\s*$")
# a § that begins a line; not one of a legal reference ("§.3, de exhered.", "§.2.& tit.58")
PARAGRAPH = re.compile(r"\s*(?:<[^>]+>\s*)*§\.?\s*(\d{1,3})(?!\d)(?!\.?\s*[,&])")


def number(word: str):
    """12 for "12", "XII", "xij"; 3 for "tertius"; None for any other word."""
    if word.isdigit():
        return int(word)
    w = word.lower().replace("j", "i").replace("u", "v")
    return roman_word(w) or ordinal_word(word.lower())


def label(title: str):
    """(series, number) a heading begins with: ("caput", 12) for "CAPUT XII. De fide", ("liber", 3) for "Satanae
    stratagematum liber tertius", (BARE, 12) for "XII. De ..."; (None, None) for a heading without one."""
    title = unspaced(title)
    tokens = TOKEN.findall(head(title))
    for i, t in enumerate(tokens[:6]):
        kind = WORD_KIND.get(t.lower())
        if not kind:
            continue
        if i + 1 < len(tokens) and (n := number(tokens[i + 1])):
            return kind, n
        if i > 0 and (n := ordinal_word(tokens[i - 1].lower())):   # "tertius liber"
            return kind, n
    m = BARE_NUMBER.match(title)
    if m and (n := number(m.group(1))):
        return BARE, n
    return last(title)


def unspaced(text: str) -> str:
    """A letter-spaced roman number at the start closed up: "C C." to "CC."."""
    return SPACED.sub(lambda m: m.group(1) + m.group(2).replace(" ", ""), text)


def head(title: str) -> str:
    """The first HEAD characters of a title and the rest of the word they end in: not "Cap. XX" of "Cap. XXXI."."""
    return title[:HEAD] + re.match(r"\S*", title[HEAD:]).group()


def last(title: str):
    """(series, number) of a label the title ends with, after a stop: ("caput", 9) for "... collatis. Cap. IX."."""
    m = LAST.search(title)
    if m and (kind := WORD_KIND.get(m.group(1).lower())) and (n := number(m.group(2))):
        return kind, n
    return None, None


def labels(title: str) -> list[tuple[str, int]]:
    """Every (series, number) a heading begins with: the first as label() reads it, and each label that follows
    straight after the number of the one before ("Caput IIII. Homilia XV": caput 4 and homilia 15)."""
    kind, n = label(title)
    if not kind:
        return []
    out = [(kind, n)]
    tokens = TOKEN.findall(head(title))
    i = next((k for k, t in enumerate(tokens) if number(t) == n and (kind == BARE or k > 0)), None)
    while i is not None and i + 2 < len(tokens):
        nxt = WORD_KIND.get(tokens[i + 1].lower())
        m = number(tokens[i + 2]) if nxt else None
        if not m:
            break
        out.append((nxt, m))
        i += 2
    end = last(title)
    if end[0] and end[0] not in {k for k, _ in out}:
        out.append(end)
    return out


def roman(n: int) -> str:
    out = ""
    for v, s in ((100, "C"), (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= v:
            out, n = out + s, n - v
    return out


def written(n: int, arabic: bool = True) -> str:
    """A pattern for the number n as it may be printed: 4, IV, IIII (and j for a last i)."""
    forms = {str(n), roman(n)} if arabic else {roman(n)}
    forms.add(roman(n).replace("IV", "IIII").replace("IX", "VIIII"))
    forms |= {f[:-1] + "J" for f in list(forms) if f.endswith("I") and len(f) > 1}
    return "(?:" + "|".join(sorted(forms, key=len, reverse=True)) + ")"


def ordered(steps: int, findings: list[dict]) -> bool:
    """Is it a numbering at all: are most of its steps in order? A jumble of numbers is not one."""
    return steps > 0 and (steps - len(findings)) / steps >= ORDERED


def walk(seq: list[tuple[int, int, str]]) -> list[dict]:
    """seq: [(number, scan, title)] in the order of the book; the findings, see the module's explanation."""
    out = []
    prev = None   # (number, scan, index) the next one is measured against: a jump back does not move it
    i = 0
    while i < len(seq):
        n, scan, title = seq[i]
        at = {"na_i": prev[2] if prev else None, "bij_i": i}   # where in seq: the one before, this one
        if prev is None or n == prev[0] + 1 or n == 1:
            prev = (n, scan, i)
        elif n == prev[0] and i + 1 < len(seq) and seq[i + 1][0] == n + 2:
            out.append({"soort": "misgelezen", "vorige": prev[0], "nummer": n, "ontbreekt": [n + 1],
                        "van": scan, "tot": seq[i + 1][1], "titel": title, **at})
            prev = (n + 1, scan, i)
        elif n == prev[0]:
            out.append({"soort": "dubbel", "vorige": prev[0], "nummer": n, "ontbreekt": [],
                        "van": prev[1], "tot": scan, "titel": title, **at})
            prev = (n, scan, i)
        elif n > prev[0] + LEAP:
            out.append({"soort": "sprong", "vorige": prev[0], "nummer": n, "ontbreekt": [],
                        "van": prev[1], "tot": scan, "titel": title, **at})
            prev = (n, scan, i)
        elif n > prev[0]:
            out.append({"soort": "gat", "vorige": prev[0], "nummer": n, "ontbreekt": list(range(prev[0] + 1, n)),
                        "van": prev[1], "tot": scan, "titel": title, **at})
            prev = (n, scan, i)
        else:
            out.append({"soort": "terug", "vorige": prev[0], "nummer": n, "ontbreekt": [],
                        "van": prev[1], "tot": scan, "titel": title, **at})
            if i + 1 < len(seq) and seq[i + 1][0] == n + 1:   # the series goes on from here
                prev = (n, scan, i)
        i += 1
    return out


def series(outline: list[dict]) -> dict:
    """{(series, level): [(number, scan, title, index in the outline)]} of the numbered headings of an outline. A
    number without its word between two of a series at its level, that fits between their numbers ("IV. Num sint"
    between Thesis III and Thesis V), counts in that series; one of a series that fits between two bare numbers
    ("Problema VIII." between "VII." and "XI.") counts in theirs as well."""
    out = defaultdict(list)
    for k, e in enumerate(outline):
        for kind, n in labels(e.get("title") or ""):
            out[(kind, e.get("level"))].append((n, e.get("scan"), e["title"], k))
    for (kind, level), bare in list(out.items()):
        if kind != BARE:
            continue
        keep = []
        for x in bare:
            home = next((key for key, seq in out.items() if key[1] == level and key[0] != BARE and fits(seq, x)), None)
            if home:
                out[home] = sorted(out[home] + [x], key=lambda y: y[3])
            else:
                keep.append(x)
        if keep:   # and the other way: "Problema VIII." between "VII." and "XI." (a word Haiku put to it) counts
            named = [x for key, seq in out.items() if key[1] == level and key[0] != BARE for x in seq]
            out[(kind, level)] = sorted(keep + [x for x in named if fits(keep, x)], key=lambda y: y[3])
        else:
            del out[(kind, level)]
    return out


def fits(seq: list, x) -> bool:
    """Whether heading x of the outline stands between two of seq whose numbers it fits between."""
    before = [y for y in seq if y[3] < x[3]]
    after = [y for y in seq if y[3] > x[3]]
    return bool(before and after) and before[-1][0] < x[0] < after[0][0]


def numbered(outline: list[dict]):
    """(series, level, its headings, the findings) of every series of an outline that is a numbering."""
    for (kind, level), seq in series(outline).items():
        found = walk([x[:3] for x in seq])
        if len(seq) >= MIN_SERIES and ordered(len(seq) - 1, found):
            yield kind, level, seq, found


def gaps(outline: list[dict]) -> list[dict]:
    """The findings in the numbered headings of an outline, series by series. A number in the contents between its
    two at another level (Homilia XCI in the heading "Concio decimaquarta Ezechielis. Homilia XCI" a level above
    the homilies) is not missing."""
    out = []
    for kind, level, seq, found in numbered(outline):
        for f in found:
            if f["soort"] == "gat":
                f = {**f, "ontbreekt": missing(outline, kind, seq, f)}
                if not f["ontbreekt"]:
                    continue
            out.append({"reeks": kind, "niveau": level, **f})
    return sorted(out, key=lambda f: (f["tot"] or 0, f["reeks"]))


def missing(outline: list[dict], kind: str, seq: list, f: dict) -> list[int]:
    """The numbers of a gap not in the contents between its two at another level (gaps)."""
    i, j = seq[f["na_i"]][3], seq[f["bij_i"]][3]
    there = {n for k in range(i + 1, j) for kd, n in labels(outline[k].get("title") or "") if kd == kind}
    return [n for n in f["ontbreekt"] if n not in there]


def chapters(outline: list[dict]):
    """[((scan, line), title)] where each heading of the outline begins, in the order of the book."""
    return sorted(((e.get("scan") or 0, e.get("line") or 0), e.get("title") or "") for e in outline)


def paragraph_gaps(outline: list[dict], pages: list[dict]) -> list[dict]:
    """The findings in the § that begin lines, chapter by chapter of the outline."""
    starts = chapters(outline)
    by_chapter = defaultdict(list)
    k = -1
    for pg in pages:
        if pg.get("type") != "text":
            continue
        for ln in pg.get("lines") or []:
            while k + 1 < len(starts) and starts[k + 1][0] <= (pg["n"], ln.get("n") or 0):
                k += 1
            if m := PARAGRAPH.match(ln.get("text") or ""):
                by_chapter[k].append((int(m.group(1)), pg["n"], ln["text"]))
    out = [{"reeks": "§", "niveau": None, "hoofdstuk": starts[k][1] if k >= 0 else "", **f}
           for k, seq in sorted(by_chapter.items()) for f in walk(seq)]
    steps = sum(len(seq) - 1 for seq in by_chapter.values())
    if sum(len(seq) for seq in by_chapter.values()) < MIN_SERIES or not ordered(steps, out):
        return []
    return out


def pattern(finding: dict, n: int):
    """The number n of the finding's series as a heading or a § may print it."""
    if finding["reeks"] == "§":
        return re.compile(r"§\.?\s*" + written(n) + r"\b")
    if finding["reeks"] == BARE:
        return re.compile(r"^\s*(?:<[^>]+>\s*)*" + written(n) + r"\s*[.):]")
    words = "|".join(sorted(KINDS[finding["reeks"]], key=len, reverse=True))
    return re.compile(r"(?i)\b(?:" + words + r")\b\.?\s*" + written(n).replace("J", "[jJ]") + r"\b")


def loose(n: int):
    """The roman number n standing alone at the start or the end of a line ("facti. XXIII."): a heading of a named
    series run into the text without its word. Not an arabic one: that may be a page or a verse."""
    return re.compile(r"(?:^|[.:;]\s)\s*(?:<[^>]+>\s*)*" + written(n, arabic=False)
                      + r"\.\s*(?:<[^>]+>\s*)*(?:$|[A-Z])")


def reason(finding: dict, pages: list[dict]):
    """(reason, scan) why the first missing number of a finding is missing; ("", None) for one without."""
    if not finding["ontbreekt"]:
        return "", None
    pat = pattern(finding, finding["ontbreekt"][0])
    lo, hi = finding["van"] or 0, finding["tot"] or 0
    between = [p for p in pages if lo <= p["n"] <= hi and p.get("type") != "contents"]
    for pg in between:
        for ln in pg.get("lines") or []:
            m = pat.search(ln.get("text") or "")
            if not m:
                continue
            if finding["reeks"] == "§":
                return "§ midden in een regel", pg["n"]
            return ("kop niet in inhoud" if ln.get("heading") else "kop niet gemarkeerd"), pg["n"]
    if finding["reeks"] not in ("§", BARE):
        alone = loose(finding["ontbreekt"][0])
        for pg in between:
            if any(alone.search(ln.get("text") or "") for ln in pg.get("lines") or []):
                return "kop niet gemarkeerd", pg["n"]
    for pg in between:
        if pat.search(pg.get("notes") or ""):
            return "kop overgeslagen", pg["n"]
    have = {p["n"]: p for p in pages}
    for n in range(lo + 1, hi):
        if not (have.get(n) or {}).get("lines") and (have.get(n) or {}).get("type", "text") == "text":
            return "pagina zonder tekst", n
    if finding["reeks"] not in ("§", BARE):   # a bare "IX." is in every register: it proves nothing
        for pg in pages:
            if pg.get("type") == "contents" and any(pat.search(ln.get("text") or "") for ln in pg.get("lines") or []):
                return "alleen in gedrukte inhoud", pg["n"]
    return "niet gevonden", None


# ---------------------------------------------------------------- the count put right

ORDINALS = ["prim", "secund", "terti", "quart", "quint", "sext", "septim", "octa[uv]", "non", "decim", "undecim",
            "duodecim"]


def starts_with(kind: str, n: int):
    """A line that begins with the label of the series and the number n: "CAP. III.", "Liber tertius"."""
    words = "|".join(sorted(KINDS[kind], key=len, reverse=True))
    forms = written(n).replace("J", "[jJ]")
    if n <= len(ORDINALS):
        forms = f"(?:{forms}|{ORDINALS[n - 1]}(?:us|vs|a|um|vm))"
    return re.compile(r"(?i)^\s*(?:<[^>]+>\s*)*(?:" + words + r")\b\.?\s*" + forms + r"\b")


def alone(n: int):
    """A line that is the roman number n and nothing else: "IV." (a thesis number set apart)."""
    return re.compile(r"^\s*(?:<[^>]+>\s*)*" + written(n, arabic=False) + r"\s*\.?\s*(?:<[^>]+>\s*)*$")


def is_heading(kind: str, n: int, ln: dict) -> bool:
    """Is this line the heading of number n of the series? A marked heading that begins with it (label() reads its
    first words, so "Satanae stratagematum liber tertius" too); an unmarked line only when it begins with the
    label, capital, and the number, and goes on with no word in lower case, or is the roman number alone. A bare
    number on an unmarked line is a numbered paragraph. In a series of bare numbers a marked heading with a word
    before its number counts ("THEMA XII." between "XI." and "XIII."); a number letter-spaced ("C C.") is read
    closed up."""
    text = unspaced(ln.get("text") or "")
    if ln.get("heading"):
        found = labels(text)   # in a series of bare numbers a word Haiku would count with it ("THEMA XII.")
        return (kind, n) in found or (kind == BARE and bool(found) and found[0][1] == n and bool(
            re.match(r"\s*(?:<[^>]+>\s*)*[^\W\d_]+\.?\s*" + written(n) + r"\s*\.", text)))
        # a word and the number in figures: not "Ad Colossenses, cap.2.", "Epistola secunda ad Thessalo."
    if alone(n).match(text):
        return True
    m = starts_with(kind, n).match(text) if kind != BARE else None
    if not m:
        return False
    word = re.search(r"[^\W\d_]", text).group()
    rest = text[m.end():].lstrip(" .,:;")
    return word.isupper() and not (rest[:1].islower())   # not "cap. 12. habetur traditum" in the running text


def bare_label(text: str) -> bool:
    """Only a label and a number, no words of a title: "CAP. III."."""
    return not [t for t in TOKEN.findall(text) if not WORD_KIND.get(t.lower()) and not number(t)]


def realign(outline: list[dict], pages: list[dict]) -> list[dict]:
    """A numbered entry Haiku put a few lines from its heading goes to the line of its heading: Lucius' theses,
    "III." at line 5 of a page that prints it at line 11, "VI." at 11 where it prints it at 21. Only to a marked
    line of its page that begins with its label and number and where no entry on its own line begins, the nearest
    one; not past the entry before it or after it (Haiku's "V." at line 2, before "II.", stays). Its other lines on
    that page move with it. An entry that holds the line of its number stays: its heading begins above it ("DE
    DISPOSITIONE," / "Tractatus IV." / "CAP. XV."). The outline itself when nothing moves."""
    by_scan = defaultdict(list)
    for pg in pages:
        if pg.get("type", "text") == "text":
            by_scan[pg["n"]] += pg.get("lines") or []
    starts = [(e.get("scan") or 0, e.get("line") or 0) for e in outline]
    target = list(starts)
    loose = {}   # the entries not on the line of their heading: index, (kind, number)
    for k, e in enumerate(outline):
        kind, n = label(e.get("title") or "")
        own = {tuple(x) for x in e.get("lines") or []} | {starts[k]}
        if kind and begins(kind, n, e["title"]) and not any(
                (starts[k][0], ln.get("n")) in own and begins(kind, n, ln.get("text") or "")
                for ln in by_scan.get(starts[k][0]) or []):
            loose[k] = (kind, n)
    fixed = {at for k, at in enumerate(starts) if k not in loose}
    for k, (kind, n) in loose.items():
        lines = by_scan.get(starts[k][0]) or []
        near = [ln["n"] for ln in lines if ln.get("heading") and begins(kind, n, ln.get("text") or "")
                and (starts[k][0], ln["n"]) not in fixed]
        if not near:
            continue
        best = min(near, key=lambda x: abs(x - starts[k][1]))
        if sum(abs(x - starts[k][1]) == abs(best - starts[k][1]) for x in near) == 1:
            target[k] = (starts[k][0], best)
    moved = True
    while moved:   # the order of the book stays: a move that passes its neighbour, or meets another, is undone
        moved = False
        for k in range(len(outline)):
            if target[k] != starts[k] and ((k and target[k - 1] >= target[k]) or (
                    k + 1 < len(outline) and target[k + 1] <= target[k]) or target.count(target[k]) > 1):
                target[k], moved = starts[k], True
    if target == starts:
        return outline
    out = []
    for e, (scan, line), at in zip(outline, starts, target):
        if at != (scan, line):
            d = at[1] - line
            lines = [[x[0], x[1] + d] if x[0] == scan else list(x) for x in e.get("lines") or [[scan, line]]]
            once = [x for i, x in enumerate(lines) if x not in lines[:i]]
            if 0 < line - at[1] <= 2:   # its number on the line above its title ("229." over "GRYNAEUS CALVINO.")
                once = [[scan, x] for x in range(at[1], line)] + [list(x) for x in e.get("lines") or [[scan, line]]]
            e = dict(e, line=at[1], lines=once if line else [list(at)])
        out.append(e)
    return out


def relevel(outline: list[dict]) -> list[dict]:
    """A series split over two levels put at one: where a series has a gap (Caput XXXV, XLII of Goldast) and what
    stands between its two is only numbers missing, at another level, each a heading that begins with its label
    (Caput XXXVI-XLI a level below; or some of them, the rest not there at all), they go to the level of the
    series, with what stands under them (the entries after one, deeper than it was). Not a series under each
    heading of a series (Bergier's I., II. under each "III. Materia"), not a reference in a title ("Fulgentius ...
    lib. III"), not the chapters of the next book between Caput VII of one and a Caput XV at its level. The
    outline itself when nothing changes."""
    out = outline
    for _ in range(len(outline)):   # one at a time, counted again after each: a list that swaps levels comes to one
        moved = relevel_one(out)
        if moved is None:
            break
        out = moved
    return out


def relevel_one(outline: list[dict]):
    """The outline with the first series split over two levels put at one (relevel), or None."""
    for kind, level, seq, found in numbered(outline):
        for f in found:
            if f["soort"] != "gat":
                continue
            i, j = seq[f["na_i"]][3], seq[f["bij_i"]][3]
            got = [(k, n) for k in range(i + 1, j) for kd, n in labels(outline[k].get("title") or "") if kd == kind]
            ns = [n for _, n in got]
            if not ns or ns != sorted(set(ns)) or not set(ns) <= set(f["ontbreekt"]) or not all(
                    outline[k].get("level") != level and begins(kind, n, outline[k]["title"]) for k, n in got):
                continue
            out = [dict(e) for e in outline]
            members = {k for k, _ in got}
            for k, _ in got:
                was = out[k].get("level") or 0
                out[k]["level"] = level
                for x in range(k + 1, j):
                    if x in members or (out[x].get("level") or 0) <= was:
                        break
                    out[x]["level"] = max(1, out[x]["level"] + level - was)
            return out
    return None


def begins(kind: str, n: int, title: str) -> bool:
    """Whether a title begins with the label of its series and number n ("Caput XXXVI. ...", "IX. ...")."""
    if kind == BARE:
        m = BARE_NUMBER.match(title)
        return bool(m) and number(m.group(1)) == n
    return bool(starts_with(kind, n).match(title))


def split(outline: list[dict], pages: list[dict]) -> list[dict]:
    """A heading Haiku put into another entry gets its own again: a missing number of a series whose heading is a
    line of an entry between its neighbours, an entry that does not count it. A later line of the entry that
    begins with the number, under a line that ends with a stop (Goldast: "DE DOTE." / "IX." / "Formula Ifonis.",
    Haiku's "De dote. IX. Formula Ifonis"; not "QUÆ EST" / "PARS TERTIA"), begins an entry of its own with the
    lines after it; a number after a stop inside a marked line (Lavater "CAPUT I. HOMILIA II.", Haiku's
    "Caput I."; Goldast "DE FVRTIS. LXXXIX."; Le Faucheur "ORATORIS. CAP. XII." over "De Gestu in genere.")
    begins one on the next line, with the lines of the entry after it or else the marked lines under it without a
    label (the summary of the homily), and with none of them stays (Cameron's "in Epistolæ ad Romanos Cap. XII."
    over the text: a reference). The new entry is at the level of its series, its title as the lines print it,
    from its number on; the title of the entry loses what it had from the number on. The outline itself when
    nothing changes."""
    text = {(pg["n"], ln.get("n") or 0): ln for pg in pages if pg.get("type", "text") == "text"
            for ln in pg.get("lines") or []}
    out = outline
    for _ in range(len(outline)):
        done = split_one(out, text)
        if done is None:
            break
        out = done
    return out


def split_one(outline: list[dict], text: dict):
    """The outline with the first heading put into another entry split off (split), or None."""
    taken = {tuple(x) for e in outline for x in e.get("lines") or [[e["scan"], e["line"]]]}
    for kind, level, seq, f in [(kd, lv, sq, f) for kd, lv, sq, fs in numbered(outline) for f in fs
                                if f["soort"] == "gat"]:
        i, j = seq[f["na_i"]][3], seq[f["bij_i"]][3]
        for m in f["ontbreekt"]:
            for k in range(i + 1, j):
                e = outline[k]
                if (kind, m) in labels(e.get("title") or ""):
                    continue
                lines = [tuple(x) for x in e.get("lines") or [[e["scan"], e["line"]]]]
                for p, at in enumerate(lines):
                    ln = text.get(at)
                    if not ln:
                        continue
                    mid = inside(kind, m, ln["text"]) if ln.get("heading") else 0
                    if mid:
                        more = under(at, lines[p + 1:], text, taken)
                        if not more:
                            continue
                        top, rest, title = lines[:p + 1], more, ln["text"][mid:]
                    elif p > 0 and is_heading(kind, m, ln) and complete(text.get(lines[p - 1])):
                        more = under(at, lines[p + 1:], text, taken)
                        top, rest, title = lines[:p], [at] + more, ln["text"]
                    else:
                        continue
                    for x in more:
                        words = (text.get(x) or {}).get("text") or ""
                        title = title[:-1] + words if title.endswith("-") else f"{title} {words}"
                    new = {"scan": rest[0][0], "line": rest[0][1], "lines": [list(x) for x in rest],
                           "level": level, "title": cut(title)}
                    old = dict(e, lines=[list(x) for x in top])
                    if s := inside(kind, m, e.get("title") or ""):
                        old["title"] = cut(e["title"][:s])
                    return outline[:k] + [old, new] + outline[k + 1:]
    return None


def complete(ln) -> bool:
    """Whether a line ends with a stop: the title above a number is whole ("DE DOTE." over "IX."), not "QUÆ EST"
    over "PARS TERTIA" of one title."""
    return bool(ln) and bool(re.search(r"[.:;!?]\s*(?:<[^>]+>\s*)*$", ln.get("text") or ""))


def inside(kind: str, n: int, title: str) -> int:
    """Where the label of number n of the series begins in a title after its first words ("CAPUT I. HOMILIA II.",
    "DE FVRTIS. LXXXIX."); 0 for none."""
    pat = loose(n) if kind == BARE else pattern({"reeks": kind}, n)
    for m in pat.finditer(title):
        if (s := m.start() + len(m.group()) - len(m.group().lstrip(" .:;"))) > 0:
            return s
    return 0


def under(at: tuple, after: list, text: dict, taken: set) -> list:
    """The lines of the title of a heading at line at: the lines of its entry straight under it without a label of
    their own (not a line of the next heading Haiku put into it), or else its summary."""
    out = []
    for x in after:
        if x != (at[0], at[1] + 1 + len(out)) or labels((text.get(x) or {}).get("text") or ""):
            break
        out.append(x)
    return out or summary(at, text, taken)


def summary(at: tuple, text: dict, taken: set) -> list:
    """The marked lines straight under a heading line, without a label of their own, in no entry and at one level:
    the summary under "CAPUT I. HOMILIA II." (not the verse under it, marked a level lower)."""
    out = []
    scan, n = at
    while (ln := text.get((scan, n + 1))) and ln.get("heading") and not labels(ln.get("text") or "") \
            and (scan, n + 1) not in taken and ln["heading"] == (text.get(out[0]) if out else ln)["heading"]:
        n += 1
        out.append((scan, n))
    return out


def from_scans(outline: list[dict], pages: list[dict], read: list[dict] | None) -> list[dict]:
    """The outline with each number still missing whose heading was read on the scans (contents/read_headings.py:
    the transcription left its line out) added, at the level of its series: on a scan between its neighbours, at the
    line where the words read after it begin, or else at the top of a scan that lies wholly between them. Its title
    as read, which must carry the number sought (Gesner: "De Testudinio contra serpentem remedio" read for CAP. V.
    is not it). The outline itself when nothing is added."""
    if not read:
        return outline
    by_scan = {pg["n"]: pg.get("lines") or [] for pg in pages if pg.get("type", "text") == "text"}
    starts = {(e.get("scan"), e.get("line")) for e in outline}
    added = []
    for kind, level, seq, found in numbered(outline):
        for f in found:
            if f["soort"] != "gat":
                continue
            a, b = outline[seq[f["na_i"]][3]], outline[seq[f["bij_i"]][3]]
            lo, hi = (a["scan"], a.get("line") or 0), (b["scan"], b.get("line") or 0)
            for m in missing(outline, kind, seq, f):
                r = next((h for h in read if h.get("reeks") == kind and h.get("nummer") == m
                          and lo[0] <= (h.get("scan") or 0) <= hi[0]
                          and m in {n for _, n in labels(h.get("title") or "")}), None)
                line = where(r, by_scan.get(r["scan"], []), lo, hi) if r else None
                if line is None or (r["scan"], line) in starts:
                    continue
                added.append({"scan": r["scan"], "line": line, "lines": [[r["scan"], line]] if line else [],
                              "level": level, "title": cut(r["title"])})
                starts.add((r["scan"], line))
    if not added:
        return outline
    out = list(outline)
    for e in sorted(added, key=lambda e: (e["scan"], e["line"])):
        k = len(out)
        while k and (out[k - 1]["scan"], out[k - 1].get("line") or 0) > (e["scan"], e["line"]):
            k -= 1
        out.insert(k, e)
    return out


def words(text: str) -> list[str]:
    """The words of a text, to compare: no tags, accents nor figures; lower case, u for v and i for j."""
    text = unicodedata.normalize("NFD", re.sub(r"<[^>]+>", "", text).lower().replace("ſ", "s"))
    return re.findall(r"[^\W\d_]+", "".join(c for c in text if not unicodedata.combining(c)).translate(UV))


UV = str.maketrans("vj", "ui")


def where(r: dict, lines: list[dict], lo: tuple, hi: tuple):
    """The line of its scan, between lo and hi, where a heading read on it stands: the line that begins with its label
    and number (Hottinger's "XII. מצות עריפת פטר חמור Præceptum decervicandi", not marked as a heading), or else where
    the words of the heading after its number begin ("Iterum dicit mox puniendos" under HOMILIA XXII.), or else the
    words read after it; 0 for the top of a scan wholly between them when none is found; None when it has no place."""
    def at(ln):
        return (r["scan"], ln.get("n") or 0)
    for ln in lines:
        if labels(ln.get("text") or "")[:1] == [(r["reeks"], r["nummer"])] and lo < at(ln) < hi:
            return at(ln)[1]
    title = words(r.get("title") or "")
    while title and (WORD_KIND.get(title[0]) or number(title[0])):
        title = title[1:]
    for want in (title[:3], words(r.get("after") or "")[:3]):
        if len(want) < 2:
            continue
        for k, ln in enumerate(lines):
            here = words(" ".join(x.get("text") or "" for x in lines[k:k + 2]))
            if here[:len(want)] == want and lo < at(ln) < hi:
                return at(ln)[1]
    return 0 if lo[0] < r["scan"] < hi[0] else None


def fill(outline: list[dict], pages: list[dict], read: list[dict] | None = None) -> list[dict]:
    """The outline with its count put right, in every numbered series at every level: a series split over two levels is
    put at one (relevel), after each entry is put on the line of its heading (realign); a heading put into
    another entry gets its own again (split); a missing number whose heading stands in the text between its
    neighbours (is_heading) is added there, at the level of its series, a label without a title ("CAP. III.")
    with the heading line under it, or, when that line begins an entry already (HOMILIA XVI.), in front of that
    entry. A heading not in the text (left out of the transcription, a page not read) is not made up, and a title
    keeps its printed form: a number read wrong (IV, IV, VI) may be the printer's, and stays for the report. Last,
    a number still missing whose heading was read on the scans (read) is added there (from_scans). The outline itself
    when nothing changes."""
    outline = split(relevel(realign(outline, pages)), pages)
    found = [(kind, level, seq, f) for kind, level, seq, fs in numbered(outline) for f in fs
             if f["soort"] == "gat"]
    if not found:
        return from_scans(outline, pages, read)
    out = [dict(e) for e in outline]
    taken = {tuple(x) for e in outline for x in e.get("lines") or [[e["scan"], e["line"]]]}
    order = [(pg["n"], ln) for pg in pages for ln in pg.get("lines") or [] if pg.get("type", "text") == "text"]
    added = []
    begins = {(e["scan"], e["line"]): e for e in out}   # where an entry begins: a label above it goes into it
    for kind, level, seq, f in found:
        a, b = outline[seq[f["na_i"]][3]], outline[seq[f["bij_i"]][3]]
        lo, hi = (a["scan"], a["line"]), (b["scan"], b["line"])
        for m in f["ontbreekt"]:
            for k, (scan, ln) in enumerate(order):
                at = (scan, ln.get("n") or 0)
                if not (lo < at < hi) or at in taken or not is_heading(kind, m, ln):
                    continue
                title, lines = ln["text"], [list(at)]
                nxt = order[k + 1] if k + 1 < len(order) else None
                below = (scan, nxt[1].get("n") or 0) if nxt and nxt[0] == scan else None
                if bare_label(title) and below in begins and kind not in {k for k, _ in labels(begins[below]["title"])}:
                    # CAPVT V. over the entry HOMILIA XVI.: one entry; not VII. over the entry IX. of its own series
                    e = begins.pop(below)
                    e.update(scan=scan, line=at[1], lines=[list(at)] + e["lines"], title=cut(f"{title} {e['title']}"))
                    begins[at] = e
                    taken.add(at)
                    lo = at
                    break
                if bare_label(title) and below and below not in taken and nxt[1].get("heading") \
                        and ln.get("heading") in (0, None, nxt[1]["heading"]) and not labels(nxt[1]["text"]):
                    # its title on the next line; not a heading a level lower (CAP. XXIX. over VERS. 10.)
                    more = nxt[1]["text"]
                    title = title[:-1] + more if title.endswith("-") else f"{title} {more}"
                    lines += [list(below)]
                e = {"scan": scan, "line": at[1], "lines": lines, "level": level, "title": cut(title)}
                added.append(e)
                begins[at] = e
                taken |= {tuple(x) for x in lines}
                lo = at
                break
    for e in sorted(added, key=lambda e: (e["scan"], e["line"])):
        k = len(out)
        while k and (out[k - 1]["scan"], out[k - 1]["line"]) > (e["scan"], e["line"]):
            k -= 1
        out.insert(k, e)
    return from_scans(out, pages, read)


def cut(title: str, most: int = 110) -> str:
    """A title as the contents hold them (structure.cut_title): one space between words, long ones cut at a word."""
    title = " ".join(title.split()).strip(" ,;:|")
    return title if len(title) <= most else title[:most].rsplit(" ", 1)[0].rstrip(" ,;:") + " …"


def pages_of(root) -> list[dict]:
    """The pages of a book.xml as book.json has them, for fill(): number, type, lines (n, text, heading level)."""
    from common.text import element_text
    out = []
    for pg in root.iter("page"):
        main = pg.find("main_text")
        ls = [l for l in main if l.tag == "l"] if main is not None else []
        out.append({"n": int(pg.get("n")), "type": pg.get("type") or "text", "notes": "",
                    "lines": [{"n": int(l.get("n") or 0), "text": element_text(l),
                               "heading": int(l.get("level") or 2) if l.get("type") == "heading" else 0} for l in ls]})
    return out


def check(folder: Path, headings_only: bool = False) -> list[dict]:
    """Every finding of one work, with its reason."""
    try:
        outline = json.loads((folder / "structure.json").read_text(encoding="utf-8")).get("outline") or []
    except (OSError, ValueError):
        return []
    found = gaps(outline)
    if headings_only and not any(f["ontbreekt"] for f in found):
        return found
    try:
        pages = json.loads((folder / "book.json").read_text(encoding="utf-8")).get("pages") or []
    except (OSError, ValueError):
        return found
    if not headings_only:
        found += paragraph_gaps(outline, pages)
    for f in found:
        f["reden"], f["reden_scan"] = reason(f, pages)
    return found


FIELDS = ["werk", "reeks", "niveau", "soort", "vorige", "nummer", "ontbreekt", "van", "tot", "reden", "reden_scan",
          "titel", "hoofdstuk"]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--werk", help="alleen dit werk (W02086 of de naam van zijn map); toont alles")
    ap.add_argument("--koppen", action="store_true", help="alleen de koppen, niet de § van de alinea's")
    args = ap.parse_args()
    if args.werk:
        folder = folder_in(DATA, id_of(args.werk)) or Path(args.werk)
        for f in check(folder, args.koppen):
            miss = ",".join(map(str, f["ontbreekt"]))
            print(f"{f['reeks']:<11} {f['soort']:<10} {f['vorige']}->{f['nummer']:<4} mist {miss or '-':<8} "
                  f"scan {f['van']}-{f['tot']}  {f.get('reden') or ''} {f.get('reden_scan') or ''}  "
                  f"| {f['titel'][:60]}")
        return
    rows = []
    folders = sorted(p for p in DATA.iterdir() if p.is_dir() and (p / "structure.json").is_file())
    for i, folder in enumerate(folders, 1):
        try:
            found = check(folder, args.koppen)
        except Exception as e:   # one book read wrong stops no run: named, and the rest goes on
            print(f"  {folder.name}: {type(e).__name__}: {e}", file=sys.stderr)
            continue
        for f in found:
            rows.append({"werk": folder.name, **f, "ontbreekt": " ".join(map(str, f["ontbreekt"])),
                         "titel": f["titel"][:120], "hoofdstuk": (f.get("hoofdstuk") or "")[:80]})
        if i % 500 == 0:
            print(f"  {i} van {len(folders)} werken", file=sys.stderr)
    LOGS.mkdir(exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    for part, keep in (("koppen", lambda r: r["reeks"] != "§"), ("alinea's (§)", lambda r: r["reeks"] == "§")):
        sel = [r for r in rows if keep(r)]
        if not sel:
            continue
        print(f"{part}: {len(sel)} bevindingen in {len({r['werk'] for r in sel})} werken")
        print("  soort:", dict(Counter(r["soort"] for r in sel).most_common()))
        print("  reden:", dict(Counter(r["reden"] for r in sel if r["reden"]).most_common()))
    print(f"{len(folders)} werken nagekeken; {OUT}")


if __name__ == "__main__":
    main()
