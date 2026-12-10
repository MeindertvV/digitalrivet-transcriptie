"""Two texts word for word, in spelling-blind form (common.text.spelling_key): what tcp_check (EEBO-TCP beside a
transcription) and duplicates (a twin in the library beside a transcription) both need. Out of tcp_check/compare.py.

compare(other, ours) aligns the control text (other) with our transcription and gives the figures, every word that
differs, and per word of the other text the word of ours it pairs with. The alignment is difflib's by default (the
TCP texts); anchored_opcodes gives the same opcodes for two long texts, anchored on words that each has once.
"""

import bisect
import collections
import difflib
import functools
import re
import unicodedata
from dataclasses import dataclass

from common.text import opera_words, spelling_key, spelling_plain

GAP = "〈…〉"   # 〈…〉: the control text could not read it (TCP's <gap>)
_key = functools.lru_cache(maxsize=500_000)(spelling_key)   # a book has its words many times over
HYPHEN = re.compile(r"[-‐⸗=¬]$")   # a word broken at the end of a printed line
TAG = re.compile(r"<[^>]+>")


@dataclass
class Word:
    text: str
    img: int = 0          # the control text: its image or scan
    at: tuple = ()        # ours: [scan, line] where the word begins
    note: bool = False
    gap: bool = False
    raw: str = ""         # the control text: the printed token, with its punctuation (and numbers after it), for the reader
    unit: int = -1        # ours: the unit (common.units) the word is in


def book_words(book: dict) -> list:
    """The words of our transcription's main text (book.json), each with the [scan, line] it begins on; a word broken
    at the end of a line is one word."""
    out, carry = [], None
    for pg in book.get("pages", []):
        for ln in pg.get("lines", []):
            s = unicodedata.normalize("NFC", TAG.sub("", ln.get("text", "")))
            toks = s.split()
            if carry and toks:
                toks[0] = carry[0] + toks[0]
                start = carry[1]
                carry = None
            else:
                start = None
            if toks and HYPHEN.search(toks[-1]) and len(toks[-1]) > 1:
                carry = (HYPHEN.sub("", toks.pop()), start or (pg["n"], ln["n"]))
                if not toks:
                    continue
            for k, t in enumerate(toks):
                at = (start if k == 0 and start else (pg["n"], ln["n"]))
                out.extend(Word(w, at=list(at)) for w in opera_words(t))
    if carry:
        out.extend(Word(w, at=list(carry[1])) for w in opera_words(carry[0]))
    return out


def _dist(a: str, b: str) -> int:
    """Levenshtein distance of two short strings."""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _pairs(a: list, b: list) -> list:
    """Word for word within a replaced stretch: an edit alignment where two words pair if they share at least half
    their letters, else one is a word the other side lacks. [(i, j)], None for a word without a partner."""
    def cost(x, y):
        if x == GAP:   # pairs with any word, but a near word of the same place pairs first
            return 0.5
        d = _dist(x, y)
        return d / max(len(x), len(y), 1) if d <= max(len(x), len(y)) / 2 else 9
    n, m = len(a), len(b)
    D = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        D[i][0] = i
    for j in range(1, m + 1):
        D[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            D[i][j] = min(D[i - 1][j] + 1, D[i][j - 1] + 1, D[i - 1][j - 1] + cost(a[i - 1], b[j - 1]))
    out, i, j = [], n, m
    while i or j:
        if i and j and D[i][j] == D[i - 1][j - 1] + cost(a[i - 1], b[j - 1]):
            out.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif i and D[i][j] == D[i - 1][j] + 1:
            out.append((i - 1, None))
            i -= 1
        else:
            out.append((None, j - 1))
            j -= 1
    return out[::-1]


def _rising(pairs: list) -> list:
    """The longest run of (i, j) in which j rises too (pairs sorted by i)."""
    tails, idx, prev = [], [], [None] * len(pairs)
    for k, (_, j) in enumerate(pairs):
        t = bisect.bisect_left(tails, j)
        if t == len(tails):
            tails.append(j)
            idx.append(k)
        else:
            tails[t] = j
            idx[t] = k
        prev[k] = idx[t - 1] if t else None
    out, k = [], idx[-1] if idx else None
    while k is not None:
        out.append(pairs[k])
        k = prev[k]
    return out[::-1]


SMALL = 2_000_000   # a stretch between anchors of fewer than this many word pairs goes to difflib


def anchored_opcodes(a: list, b: list) -> list:
    """difflib's opcodes for two long word lists (two transcriptions of one book, 400,000 words each, in seconds:
    difflib alone takes hours there). Anchors are the words each side has once in a stretch, in the longest rising run
    (patience diff); between two anchors the same again, down to a stretch difflib does at once. A stretch without
    anchors is replaced as a whole (compare() leaves a long one out: text the other lacks)."""
    ops = []

    def emit(tag, i1, i2, j1, j2):
        if i1 == i2 and j1 == j2:
            return
        if ops and ops[-1][0] == tag:
            ops[-1] = (tag, ops[-1][1], i2, ops[-1][3], j2)
        else:
            ops.append((tag, i1, i2, j1, j2))

    def stretch(i1, i2, j1, j2):
        if i1 == i2 or j1 == j2:
            emit("delete" if i1 < i2 else "insert", i1, i2, j1, j2)
            return
        if (i2 - i1) * (j2 - j1) <= SMALL:
            for op in difflib.SequenceMatcher(None, a[i1:i2], b[j1:j2], autojunk=False).get_opcodes():
                emit(op[0], i1 + op[1], i1 + op[2], j1 + op[3], j1 + op[4])
            return
        ca, cb = collections.Counter(a[i1:i2]), collections.Counter(b[j1:j2])
        at_b = {w: j for j, w in enumerate(b[j1:j2], j1) if cb[w] == 1 and ca[w] == 1}
        anchors = _rising([(i, at_b[w]) for i, w in enumerate(a[i1:i2], i1) if w in at_b])
        if not anchors:
            emit("replace", i1, i2, j1, j2)
            return
        pi, pj = i1, j1
        for i, j in anchors:
            stretch(pi, i, pj, j)
            emit("equal", i, i + 1, j, j + 1)
            pi, pj = i + 1, j + 1
        stretch(pi, i2, pj, j2)

    stretch(0, len(a), 0, len(b))
    return ops


def compare(other: list, ours: list, opcodes=None) -> dict:
    """The alignment of the two in figures, and every word that differs with its place in our transcription.
    match: the share of the other's words that lie in a stretch of ours; match_ours the other way round. verschil: the
    share of the letters of the matched stretches that differ. A stretch with a gap of the other counts for neither
    (gaps). opcodes: a function (a, b) -> difflib's opcodes; difflib itself if not given."""
    main = [w for w in other if not w.note]
    a = [GAP if w.gap else _key(w.text) for w in main]
    b = [_key(w.text) for w in ours]
    ops = opcodes(a, b) if opcodes else difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    diffs, gaps, tekens = [], 0, 0
    link = [(None, "-", 0)] * len(a)   # per word of the other: the word of ours it pairs with, how, and the letters that differ
    covered_a = covered_b = letters = differ = 0
    for op, i1, i2, j1, j2 in ops:
        if op == "equal":
            covered_a += i2 - i1
            covered_b += j2 - j1
            letters += sum(len(k) for k in b[j1:j2])
            for k in range(i2 - i1):
                link[i1 + k] = (j1 + k, "=", 0)
            continue
        if op != "replace":
            continue
        if "".join(a[i1:i2]) == "".join(b[j1:j2]):   # the same letters cut into words otherwise: quomodo, quo modo
            covered_a += i2 - i1
            covered_b += j2 - j1
            letters += sum(len(k) for k in b[j1:j2])
            for k in range(i2 - i1):
                link[i1 + k] = (min(j1 + k, j2 - 1), "s", 0)
            continue
        if (i2 - i1) * (j2 - j1) > 40000:   # a long passage set apart on both sides: text the other lacks
            continue
        for x, y in _pairs(a[i1:i2], b[j1:j2]):
            if x is None or y is None:
                continue
            if a[i1 + x] == GAP:     # the other could not read it: ours stands, for neither side
                link[i1 + x] = (j1 + y, "g", 0)
                gaps += 1
                covered_a += 1
                covered_b += 1
                continue
            covered_a += 1
            covered_b += 1
            letters += len(b[j1 + y])
            if spelling_plain(main[i1 + x].text) == spelling_plain(ours[j1 + y].text):
                tekens += 1         # the same letters, a sign written otherwise (legê, legē): no slip
                link[i1 + x] = (j1 + y, "t", 0)
                continue
            d = _dist(a[i1 + x], b[j1 + y])
            link[i1 + x] = (j1 + y, "d" if d else "=", d)
            differ += d
            if d:
                diffs.append({"tcp": main[i1 + x].text, "ours": ours[j1 + y].text, "at": ours[j1 + y].at,
                              "img": main[i1 + x].img, "letters": d})
    words_a = sum(1 for k in a if k != GAP) or 1
    fig = {"match": round(100 * min(covered_a, len(a)) / max(len(a), 1), 1) if a else 0.0,
           "match_ours": round(100 * covered_b / max(len(b), 1), 1),
           "verschil": round(100 * differ / max(letters, 1), 2),
           "words_tcp": words_a, "words_ours": len(b), "gaps": gaps, "tekens": tekens, "plaatsen": len(diffs)}
    return {"fig": fig, "diffs": diffs, "main": main, "link": link, "letters": letters}


def unit_tokens(texts: list) -> list:
    """The tokens of each unit's text (common.units: plain text), a word broken by a hyphen made whole again: within a
    unit (a heading keeps its hyphen: Eccle- siam) and over the end of a unit (a paragraph cut in a word: Prin- |
    cipem, to the first unit)."""
    toks = [[t for t in TAG.sub("", x).split()] for x in texts]
    for k, ts in enumerate(toks):
        i = 0
        while i < len(ts):
            if HYPHEN.search(ts[i]) and len(ts[i]) > 1:
                if i + 1 < len(ts):
                    ts[i:i + 2] = [HYPHEN.sub("", ts[i]) + ts[i + 1]]
                    continue
                nxt = next((t for t in toks[k + 1:] if t), None)
                if nxt:
                    ts[i] = HYPHEN.sub("", ts[i]) + nxt.pop(0)
            i += 1
    return toks


def unit_words(texts: list) -> list:
    """The words of each unit's text (unit_tokens), Greek and Hebrew left out (common.text.opera_words)."""
    return [[w for t in ts for w in opera_words(t)] for ts in unit_tokens(texts)]


SAME = {"=", "s", "t", "g"}   # a word of the other that pairs with ours without a slip (compare)


def runs(link: list, least: int) -> list:
    """The links in runs of at least `least` words of the other text that pair one after another, at least half of them
    the same word (two different texts of one shape pair word for word with words that only look alike); the rest
    None. (From duplicates/twins.py: the probe of a transcription measures the same way, common/same_text.py.)"""
    out = [None] * len(link)
    k = 0
    while k < len(link):
        if link[k][0] is None:
            k += 1
            continue
        e = k
        while e < len(link) and link[e][0] is not None:
            e += 1
        if e - k >= least and 2 * sum(x[1] in SAME for x in link[k:e]) >= e - k:
            out[k:e] = [x[0] for x in link[k:e]]
        k = e
    return out
