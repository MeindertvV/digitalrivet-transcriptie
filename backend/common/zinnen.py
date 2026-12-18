"""The sentences of a book, for an address to a whole sentence: #s55.z33 is sentence 33 of scan 55 (owner, 17-12:
"s55.r33 is regel 33 s55.z33 is zin 33").

    sentences(lines) -> [(g0, c0, g1, c1)]        the start (line, character) and end (line, character after it)
    numbered(lines, pages) -> [(scan, n, g0, c0, g1, c1)]

lines: the text of the book's lines by g (an edition's search/la.json; the reader takes the text of its lines), pages:
meta.json "pages", [[scan, first g]]. A sentence belongs to the scan of the line it begins on and is numbered there
from 1; the text before the first sentence that begins on a scan is the end of one of the scan before.

The rule is the same as frontend/assets/reader/zinnen.js: the two are held to the same examples (tests/zinnen.json,
tests/test_zinnen.py and tests/browser/test_zinnen.py). A word ends a sentence when it ends in . ? or ! (a bracket or
quote after it allowed) and the next word begins with a capital, unless it is an abbreviation: one letter ("D.",
"I."), a word with a point inside ("e.g."), or one of ABBR ("cap.", "pag.", "Rom."). A word broken at the end of a
line ("Profes-" "sorum") is one word. "[?]" (a doubtful reading) is not punctuation.
"""
import re

# the abbreviations of the citations and the Bible books, lower case without the point: never the end of a sentence
ABBR = frozenset("""
a al art c ca cap cf cit cl col conf contr controv cor d disp dist ed ep epist fol hom ib ibid id inst instit l lib loc
n nr num op p pag par part pp praef q qu quaest resp s sect seq ser serm sq sqq ss t th theol thes tom tr tract v vers
vid vol dn dr mr st
gen exod ex lev deut ios jos iud jud sam reg chron paral esr neh esth iob job psal ps prov eccl eccles cant ies iesa jes
ier jer thren ezech dan hos am obad ion jon mich nah hab soph hagg agg zach mal matth mat marc luc ioh ioan joh joan
act rom gal eph ephes phil coloss thess tim tit philem hebr ebr iac jac pet apoc
""".split())

END = re.compile(r"[.?!][)\]\"'’”»]*$")
TAIL = re.compile(r"[.?!)\]\"'’”»,;:]+$")
HEAD = re.compile(r"^[(\[\"'‘“«¶]+")
DOUBT = "[?]"


def _words(lines):
    """[(g0, c0, g1, c1, text)]: the words, a word broken over a line end ("Profes-" "sorum") as one."""
    toks = [(g, m.start(), m.end(), m[0]) for g, line in enumerate(lines) for m in re.finditer(r"\S+", line or "")]
    out, i = [], 0
    while i < len(toks):
        g0, c0, c1, text = toks[i]
        g1, j = g0, i
        # the last word of its line ending in a hyphen goes on with the first word of the next line
        while text.endswith("-") and len(text) > 1 and j + 1 < len(toks) and toks[j + 1][0] != toks[j][0]:
            j += 1
            text = text[:-1] + toks[j][3]
            g1, c1 = toks[j][0], toks[j][2]
        out.append((g0, c0, g1, c1, text))
        i = j + 1
    return out


def ends(word: str, nxt: str) -> bool:
    """Does word end a sentence, with nxt the word after it?"""
    w = word.replace(DOUBT, "")
    if not END.search(w):
        return False
    core = HEAD.sub("", TAIL.sub("", w))
    if len(core) == 1 or "." in core or core.lower() in ABBR:
        return False
    n = HEAD.sub("", nxt.replace(DOUBT, ""))
    first = n[:1]
    if not (first and first != first.lower() and first == first.upper()):
        return False
    # an author's name and the title after it, both cut short: "Calv. Inst.", "Aug. Civ."
    short = lambda c: 1 < len(c) <= 5 and c[0] != c[0].lower()   # noqa: E731
    return not (w.endswith(".") and short(core) and n.endswith(".") and short(TAIL.sub("", n)))


def sentences(lines) -> list[tuple]:
    """[(g0, c0, g1, c1)] of the sentences of lines, in order."""
    words = _words(lines)
    out, start = [], 0
    for k, w in enumerate(words):
        if k + 1 == len(words) or ends(w[4], words[k + 1][4]):
            out.append((words[start][0], words[start][1], w[2], w[3]))
            start = k + 1
    return out


def scan_of(pages, g: int) -> int:
    """The scan line g is on (pages: [[scan, first g]] in order)."""
    lo, hi = 0, len(pages) - 1
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if pages[mid][1] <= g:
            lo = mid
        else:
            hi = mid - 1
    return pages[lo][0]


def numbered(lines, pages) -> list[tuple]:
    """[(scan, n, g0, c0, g1, c1)]: each sentence with its number on the scan it begins on."""
    out, count = [], {}
    for s in sentences(lines):
        scan = scan_of(pages, s[0])
        count[scan] = count.get(scan, 0) + 1
        out.append((scan, count[scan], *s))
    return out
