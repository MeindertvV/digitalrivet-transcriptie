"""Mistakes found by a check that costs nothing, mended only where the PDF's own OCR layer, a second reading of the scan
made apart from ours, agrees (owner, 25-11: "Doe alles wat je hebt voorgesteld; als goed dan houden en incorporeren in
de pijplijn"). Over a sample of 60 works (testset/work/checks):

- page_numbers: a printed page number out of its sequence on consecutive scans (584, 385, 586), where the OCR layer at
  the head or foot of the page reads the expected number (585) and not ours: 31 in 60 works. Where it reads ours the
  book has the misprint, and it stays.
- catchwords: the catchword below a page and the first word of the next one are the same word read twice. Where they
  differ by one or two letters, one is a word and the other not, and the OCR layer reads the word, the other gets it:
  the catchword (nertat over "uertat") or the text (truftum under the catchword "structum"). Not where the page before
  ends in a broken word: then the catchword is the whole word and the text its rest ("Ex-" over "ordium").

- page_sequence (owner, 10-12: "in een reeks van 21 22 2u 25 weet je dat 2u --> 24 is"): needs no witness. A page
  number read badly (2u, 8o, II, 54², 109[?]) between two plain numbers before it and two after it that go up by one a
  scan is the number they say. Only where the reading has a letter that looks like the digit there, or a raised digit,
  or one digit wrong with the reading's own [?]; a plain number stays to page_numbers.

Each change puts a warning on its page (page_number_mended, catchword_mended, word_mended) that the reader does not show.
transcription/repairs/fix_checks.py (./rivet controles) runs them on the books with the PDF's OCR layer as witness.

Tried and left (25-11, the same sample): Bible references with a verse the chapter does not have (mostly lists of
psalms read as chapter and verse, and the Vulgate's numbering), a line twice (only "[illegible]" placeholders), a word
broken at the line end that is no word when joined, and a letter lost at a line's end (mostly abbreviations and
Whitaker's gaps): too few real mistakes among them to mend or to mark.
"""
import re
import unicodedata
import xml.etree.ElementTree as ET

from common.bookfile import letters

BROKEN = re.compile(r"[-=¬⸗]\s*$")
MARKS = re.compile(r"[̀-ͯ~ãẽĩõũāēīōūñ̃ę;:]")   # an abbreviation: ralliū is no misreading of rallium


def _warn(pg: ET.Element, kind: str, text: str):
    w = ET.Element("warning", type=kind)
    w.text = text
    pg.insert(0, w)


def page_numbers(book: ET.Element, ocr) -> list:
    """Mend a page number out of its sequence where the OCR layer reads the expected one (see the module). ocr(scan):
    the OCR layer's words at the head and the foot of that scan. [(scan, old, new)]"""
    pages = [(int(p.get("n")), (p.findtext("page_number") or "").strip(), p) for p in book.iter("page")]
    nums = [(s, int(v), p) for s, v, p in pages if NUMBER.fullmatch(v)]
    out = []
    for (s0, a, _), (s1, b, p1), (s2, c, _) in zip(nums, nums[1:], nums[2:]):
        if not (s1 - s0 == 1 and s2 - s1 == 1 and c - a == 2 and b != a + 1):
            continue
        digits = {re.sub(r"\D", "", w) for w in ocr(s1)}
        if str(a + 1) in digits and str(b) not in digits:
            old = p1.find("page_number").text
            p1.find("page_number").text = str(a + 1)
            _warn(p1, "page_number_mended", f"page number out of sequence, the OCR layer reads {a + 1}: {old} -> {a + 1}")
            out.append((s1, old.strip(), str(a + 1)))
    return out


NUMBER = re.compile(r"[0-9]{1,5}")
DOUBT = re.compile(r"\s*\[\?\]$")
LOOKS = {"0": "oOº°QD", "1": "Iil|ıɪ!jJrt", "2": "zZ", "3": "§Ssj", "4": "uAy", "5": "§sSfſƒj", "6": "bGó", "7": "T",
         "8": "SsB§&", "9": "gq"}   # what was read for a digit in the sample, by the digit the sequence has there


def _as_read(v: str, want: str) -> bool:
    """Is v (a page number as read, not a plain number) a reading of want? Letter by letter the same digit, a raised or
    lowered digit for it (54²), or a letter that looks like it (2u, 8o, II); one digit wrong only where the reading
    said it was in doubt (135[?] for 124)."""
    doubt = bool(DOUBT.search(v))
    core = "".join(c if "0" <= c <= "9" or unicodedata.digit(c, None) is None else str(unicodedata.digit(c))
                   for c in DOUBT.sub("", v))
    if len(core) != len(want):
        return False
    digits = 0
    for c, d in zip(core, want):
        if c == d:
            continue
        if "0" <= c <= "9":
            digits += 1
        elif c not in LOOKS[d]:
            return False
    return digits == 0 or (doubt and digits == 1)


def page_sequence(book: ET.Element, near: int = 5) -> list:
    """Mend a page number read wrong where the pages around it say what it is, without a witness (owner, 10-12: "Bijv
    in een reeks van 21 22 2u 25 weet je dat 2u --> 24 is"): the two plain numbers nearest before it and the two nearest
    after it (within near scans) go up by one a scan, and what was read is that number read badly (_as_read). A plain
    number out of the sequence is left (it can be the book's misprint: page_numbers asks the OCR layer); so are a
    signature, a number in brackets or with a point, two numbers, and a book numbered by leaves. [(scan, old, new)]"""
    pages = [(int(p.get("n")), (p.findtext("page_number") or "").strip(), p) for p in book.iter("page")]
    sure = {s: int(v) for s, v, _ in pages if NUMBER.fullmatch(v)}
    out = []
    for s, v, p in pages:
        if not v or s in sure:
            continue
        before = [t for t in range(s - 1, s - near - 1, -1) if t in sure][:2]
        after = [t for t in range(s + 1, s + near + 1) if t in sure][:2]
        if len(before) < 2 or len(after) < 2 or len({sure[t] - t for t in before + after}) != 1:
            continue
        want = str(sure[before[0]] + s - before[0])
        if _as_read(v, want):
            p.find("page_number").text = want
            _warn(p, "page_number_mended", f"page number as the pages around it have it: {v} -> {want}")
            out.append((s, v, want))
    return out


def _distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def catchwords(book: ET.Element, known, ocr) -> list:
    """Mend the catchword or the next page's first word from the other, where the OCR layer agrees (see the module).
    known(word): a word; ocr(scan, "top"|"bottom"): the OCR layer's words in the top third or the bottom fifth of that
    scan. [(scan, "catchword"|"text", old, new)]"""
    pages = list(book.iter("page"))
    out = []
    for pg, nx in zip(pages, pages[1:]):
        cwel = pg.find("bottom_margin/catchword")
        first_line = nx.find("main_text/l")
        if cwel is None or not (cwel.text or "").strip() or first_line is None or not first_line.text \
                or int(nx.get("n")) != int(pg.get("n")) + 1:
            continue
        last = pg.findall("main_text/l")
        if last and BROKEN.search("".join(last[-1].itertext())):
            continue
        cw = cwel.text.split()[0]
        m = re.match(r"\s*(\S+)", first_line.text)
        a, b = re.sub(r"\W+$", "", cw), re.sub(r"\W+$", "", m.group(1)) if m else ""
        if BROKEN.search(m.group(1) if m else "") or MARKS.search(a + b):
            continue
        la, lb = letters(a), letters(b)
        if len(la) < 4 or len(lb) < 4 or la == lb or not 0 < _distance(la, lb) <= 2:
            continue
        wa, wb = known(a), known(b)
        if wa and not wb and la in {letters(w) for w in ocr(int(nx.get("n")), "top")} \
                and lb not in {letters(w) for w in ocr(int(nx.get("n")), "top")}:
            new = a if b[:1].isupper() == a[:1].isupper() else (a[:1].upper() if b[:1].isupper() else a[:1].lower()) + a[1:]
            first_line.text = first_line.text.replace(b, new, 1)
            _warn(nx, "word_mended", f"first word as the catchword above it and the OCR layer have it: {b} -> {new}")
            out.append((int(nx.get("n")), "text", b, new))
        elif wb and not wa and lb in {letters(w) for w in ocr(int(pg.get("n")), "bottom")} \
                and la not in {letters(w) for w in ocr(int(pg.get("n")), "bottom")}:
            cwel.text = cwel.text.replace(a, b, 1)
            _warn(pg, "catchword_mended", f"catchword as the next page and the OCR layer have it: {a} -> {b}")
            out.append((int(pg.get("n")), "catchword", a, b))
    return out


SWAPS = [("u", "n"), ("n", "u"), ("c", "e"), ("e", "c"), ("rn", "m"), ("m", "rn"), ("cl", "d"), ("d", "cl"),
         ("i", "l"), ("l", "i"), ("t", "c"), ("c", "t"), ("h", "b"), ("b", "h"), ("a", "o"), ("o", "a"),
         ("ii", "u"), ("u", "ii"), ("r", "t"), ("t", "r")]   # the letters the model and the OCR take for each other
TOKEN = re.compile(r"[^\W\d_]+", re.U)


def _swaps(w: str):
    """Every form of w with one pair of SWAPS exchanged, in w's own spelling (case kept)."""
    lw = w.lower()
    for a, b in SWAPS:
        for m in re.finditer(re.escape(a), lw):
            new = w[:m.start()] + b + w[m.end():]
            if w[m.start():m.start() + 1].isupper():
                new = w[:m.start()] + b[:1].upper() + b[1:] + w[m.end():]
            yield new


def words(book: ET.Element, known, ocr) -> list:
    """Mend a word the dictionary does not know where the OCR layer reads that line otherwise (owner, 25-11; 72 in 8
    works of the sample, about nine in ten right on the OCR's own text): one letter the two readers take for each
    other (cuaderet -> euaderet, Illc -> Ille, panca -> pauca), two words glued (Namratio -> Nam ratio) or one split
    (soluer amus -> solueramus). Only where the OCR line has the mended form and not ours, and the mended form is a
    word. Not the piece of a word broken at a line's end (recorda- is no "re corda") or the first word after one, nor a
    short word with a full stop after it (annot.: an abbreviation). known(word): a word; ocr(scan, i): the OCR layer's words
    of the page's line i (from 0), None when that line has no place on the scan. [(scan, line n, old, new)]"""
    out = []
    for pg in book.iter("page"):
        ls = pg.findall("main_text/l")
        for i, l in enumerate(ls):
            t = l.text or ""
            if not t.strip() or l.get("type") == "heading":
                continue
            toks = list(TOKEN.finditer(t))
            if not toks:
                continue
            got = None
            line_ocr = ocr(int(pg.get("n")), i)   # first, as it is cheap: a line without an OCR line is not looked at
            if not line_ocr:
                continue
            flat = [letters(x) for x in line_ocr]
            have = set(flat)
            broken_end = BROKEN.search("".join(l.itertext()))
            after_broken = i and BROKEN.search("".join(ls[i - 1].itertext()))
            for k, m in enumerate(toks):
                w = m.group()
                if len(w) < 3 or (k == len(toks) - 1 and broken_end) or (k == 0 and after_broken):
                    continue
                if letters(w) in have:
                    continue   # the OCR reads it as we do
                if t[m.end():m.end() + 1] == "." and len(w) <= 5 and not known(w):
                    continue   # annot., cap., lib.: an abbreviation (a longer word before a full stop ends a sentence)
                pair = k + 1 < len(toks) and t[m.end():toks[k + 1].start()] == " " \
                    and not (k + 1 == len(toks) - 1 and broken_end) and letters(toks[k + 1].group()) not in have
                if known(w) and not (pair and not known(toks[k + 1].group())):
                    continue
                if not known(w):
                    hits = {c for c in _swaps(w) if letters(c) in have and known(c)}
                    if len(hits) == 1:
                        got = (m.start(), m.end(), w, hits.pop())
                        break
                    for j in range(2, len(w) - 1):   # glued: two words in the OCR line, side by side
                        a, b = w[:j], w[j:]
                        if any(flat[x] == letters(a) and flat[x + 1] == letters(b) for x in range(len(flat) - 1)) \
                                and known(a) and known(b):
                            got = (m.start(), m.end(), w, f"{a} {b}")
                            break
                    if got:
                        break
                if pair:   # split: two pieces that are no words, one word in the OCR line
                    nxt = toks[k + 1].group()
                    whole = w + nxt
                    if letters(whole) in have and not known(w) and not known(nxt) and known(whole):
                        got = (m.start(), toks[k + 1].end(), f"{w} {nxt}", whole)
                        break
            if got:
                s, e, old, new = got
                l.text = t[:s] + new + t[e:]
                _warn(pg, "word_mended", f"as the OCR layer reads line {l.get('n') or i + 1}: {old} -> {new}")
                out.append((int(pg.get("n")), l.get("n") or str(i + 1), old, new))
    return out
