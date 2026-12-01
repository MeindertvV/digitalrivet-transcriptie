"""Words written twice where one page goes over into the next, mended in the merged book after merge.move_catchwords
(found 30-11 by reading random pages of the site, /data/prdl/testset/work/textreview: in 250 random works 2,503 page
joins with the broken word written whole on the next page, and 114 catchwords taken for a heading).

- doubled_starts: the last line of a page ends in a broken word ("inter charita-") and the model wrote that word whole
  at the top of the next page ("charitatem patrum"; W01529-05 scan 23, <p cont="true">), so the reader joined
  "charitacharitatem". The next page's first word is cut to what the print has there ("tem patrum"), and the reader
  joins it with the fragment again. The same where the fragment lost its hyphen ("non prohi" over "prohibentur": the
  fragment is no word), which then gets it back. Only where the next page's word is a word (known: Whitaker; or twice
  in the book, for names), with two letters at least on either side of the cut; not where the next page begins with a
  heading or a heading ends the page, nor over a scan that is missing, nor over a word in two pieces of markup.
- heading_catchwords: a heading of at most three words at the foot of a page that the next page's first line, a
  heading too, begins with is the catchword the model took for a heading ("CAPVT" over "CAPVT II.", "III. Propter"
  over "III." and "Propter ..."). It goes to <catchword>, as merge.move_catchwords does with a line of text; a number
  in it has to be the same on the next page.

Each page changed gets a warning (word_doubled, catchword_in_text), which the reader does not show as "controleren".
page_store.Output.merge does this at every merge; transcription/repairs/fix_catchwords.py (./rivet custodes) in the
books merged before. Tested in tests/test_page_joins.py.
"""
import collections
import re
import xml.etree.ElementTree as ET

from common.bookfile import letters

HYPHEN = "-¬⸗="
WORD = re.compile(r"[^\W\d_]+")


def with_digits(s: str) -> str:
    """letters() with the digits kept: a verse or psalm number tells two texts apart that letters() takes for one."""
    s = s.lower().replace("ſ", "s").replace("f", "s").replace("v", "u").replace("j", "i")
    s = s.replace("æ", "ae").replace("œ", "oe")
    return "".join(c for c in s if c.isalpha() or c.isdigit())


def _nodes(el) -> list:
    """The text nodes of a line in reading order, as (element, "text" | "tail")."""
    out = [(el, "text")]
    for c in el:
        out += _nodes(c)
        out.append((c, "tail"))
    return out


def _get(node) -> str:
    return getattr(node[0], node[1]) or ""


def _joins(book: ET.Element):
    """(page, next page) of every two pages in a row that both have text."""
    pages = [pg for pg in book.iter("page") if pg.find("main_text/l") is not None]
    for pg, nxt in zip(pages, pages[1:]):
        if int(nxt.get("n")) == int(pg.get("n")) + 1:
            yield pg, nxt


def _warn(page: ET.Element, kind: str, text: str):
    w = ET.Element("warning", type=kind)
    w.text = text
    page.insert(0, w)


def _book_words(book: ET.Element, firsts: set) -> collections.Counter:
    """letters() of the book's words, without the first word of a page (where the doubled word stands) and without a
    word with a hyphen in it."""
    count = collections.Counter()
    for l in book.iter("l"):
        ws = "".join(l.itertext()).split()
        if id(l) in firsts:
            ws = ws[1:]
        count.update(letters(w) for w in ws if not any(h in w for h in HYPHEN))
    return count


def _cut(word: str, frag: str) -> int | None:
    """Where in word the letters of frag end (letters() of both), or None."""
    want = letters(frag)
    for i in range(1, len(word) + 1):
        if letters(word[:i]) == want:
            while i < len(word) and not word[i].isalpha():
                i += 1
            return i
    return None


def doubled_starts(book: ET.Element, known, count=None) -> list:
    """See the module's doc. Returns [(scan of the next page, its word as it was, as it is now)]."""
    out = []
    firsts = {id(pg.find("main_text/l")) for pg in book.iter("page") if pg.find("main_text/l") is not None}
    count = count if count is not None else _book_words(book, firsts)
    for pg, nxt in _joins(book):
        last, first = pg.find("main_text")[-1], nxt.find("main_text/l")
        if last.get("type") == "heading" or first.get("type") == "heading":
            continue
        tail = [n for n in _nodes(last) if _get(n).strip()]
        head = [n for n in _nodes(first) if _get(n).strip()]
        if not tail or not head:
            continue
        end, start = tail[-1], head[0]
        t = _get(end).rstrip()
        m = re.search(rf"([^\W\d_]{{2,}})([{re.escape(HYPHEN)}]?)$", t)
        if not m or (m.start() == 0 and len(tail) > 1 and _get(tail[-2])[-1:].isalpha()):
            continue   # no fragment, or one in two pieces of markup
        frag, hyphen = m.group(1), m.group(2)
        s = _get(start)
        lead = len(s) - len(s.lstrip())
        w = WORD.match(s, lead)
        if not w:
            continue
        word = w.group(0)
        if w.end() == len(s) and len(head) > 1 and _get(head[1])[:1].isalpha():
            continue   # the word goes on in other markup
        cut = _cut(word, frag)
        if cut is None or len(letters(word[cut:])) < 2:
            continue
        if not (known(word) or count[letters(word)] >= 2) or known(frag + word):
            continue
        if not hyphen and (known(frag) or count[letters(frag)] >= 2):
            continue   # a word of its own at the end of the page: a catchword is move_catchwords' to judge
        rest, head_ = word[cut:], word[:cut]
        setattr(start[0], start[1], s[:w.start()] + rest + s[w.end():])
        # an f read for a long s in the fragment, where the whole word has s: the word's reading (fa- over salutem)
        mended = "".join(h if a == "f" and h in "sſ" else a for a, h in zip(frag, head_)) \
            if len(frag) == len(head_) else frag
        raw = _get(end)
        new_end = t[:m.start(1)] + mended + (hyphen or "-")
        setattr(end[0], end[1], new_end + raw[len(t):])
        _warn(nxt, "word_doubled", f"the word broken over the page written whole here: {word} -> {rest}")
        out.append((int(nxt.get("n")), word, rest))
    return out


def heading_catchwords(book: ET.Element) -> list:
    """See the module's doc. Returns [(scan, the heading taken out)]."""
    out = []
    for pg, nxt in _joins(book):
        main = pg.find("main_text")
        last, first = main[-1], nxt.find("main_text/l")
        if len(main) < 2 or last.get("type") != "heading" or first.get("type") != "heading":
            continue
        text = " ".join("".join(last.itertext()).split())
        key = letters(text)
        follow = " ".join("".join(l.itertext()) for l in nxt.findall("main_text/l")[:2])
        if len(text.split()) > 3 or len(key) < 2 or not letters(follow).startswith(key) \
                or not with_digits(follow).startswith(with_digits(text)):
            continue
        main.remove(last)
        bm = pg.find("bottom_margin")
        if bm is None:
            bm = ET.SubElement(pg, "bottom_margin")
        cw = bm.find("catchword")
        if cw is None:
            cw = ET.SubElement(bm, "catchword")
        if not (cw.text or "").strip():
            cw.text = text
        n = len(main)
        for note in pg.iterfind("marginalia/note"):
            for k in ("line_from", "line_to"):
                if (note.get(k) or "").isdigit() and int(note.get(k)) > n:
                    note.set(k, str(n))
        _warn(pg, "catchword_in_text", f"catchword taken out of the main text (a heading): {text}")
        out.append((int(pg.get("n")), text))
    return out


def mend(book: ET.Element, known=None) -> list:
    """Both, in place; [(scan, before, after)] of what changed (after "" for a heading taken out)."""
    if known is None:
        from transcription.merge import latin_word as known
    return [(n, t, "") for n, t in heading_catchwords(book)] + doubled_starts(book, known)
