"""Finishing the merged book (REFACTOR_PLAN.md step 76: was the end of the output section of transcribe.py, which
still has the names).

move_catchwords takes a catchword the model wrote into the running text out again (trailing_catchword: one appended
to the last line; glued_catchword: one glued onto the broken word it completes, "absurdi" for "ab-" over "surdi"). The paragraph starts are the model's own marks, as it read them on the scan: nothing measured in
the PDF's text layer is added to them or takes them away (the indent measured there, mark_paragraphs until 12
November 2026, put a paragraph on verse lines, title pages and in the middle of sentences more often than right).
"""

import collections
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # backend/: common/ and the other stages
from common.bookfile import letters  # noqa: E402
from transcription.page_joins import with_digits  # noqa: E402


def trailing_catchword(line: ET.Element, follow: str, digits: str | None = None) -> str:
    """The model sometimes appends the catchword to the last line of text ("... diligenter has").
    When the last one to three words of that line are what the next scan begins with, cut them
    off the line and return them. Only a plain text ending is touched, never a word in markup.
    digits: the next scan's beginning as page_joins.with_digits has it; a number in the words has to be the same there
    ("69 Serva me, Deus." over "70 Deus, ad eripiendum" is text, 30-11)."""
    if line.get("type") == "heading":
        return ""
    holder, attr = (line[-1], "tail") if len(line) else (line, "text")
    words = (getattr(holder, attr) or "").rstrip().split(" ")
    total = len(" ".join("".join(line.itertext()).split()).split())
    for n in (3, 2, 1):
        if len(words) < n or total <= n:
            continue
        cand = words[-n:]
        key = letters("".join(cand))
        if len(key) >= 2 and follow.startswith(key) and not cand[0].endswith(("-", "=")) \
                and not any(w.endswith((".", ":", ";", "?", "!")) for w in cand[:-1]) \
                and (digits is None or digits.startswith(with_digits("".join(cand)))):
            setattr(holder, attr, " ".join(words[:-n]).rstrip() + (" " if attr == "tail" else ""))
            return " ".join(cand)
    return ""


def latin_word(w: str) -> bool:
    """Whitaker's Words through common/lexicon.py; no word at all where its package is missing."""
    try:
        from common import lexicon
        return lexicon.known(w)
    except ImportError:
        return False


def glued_catchword(line: ET.Element, follow: str, count, known) -> tuple[str, str] | None:
    """The model sometimes completes the word broken at the foot of a page with the catchword below it: the print has
    "sed hanc ab-" over the catchword "surdi", the model writes "sed hanc absurdi", and the next scan begins "surditatem"
    (owner, 25-11; some 7 pages in 100 works out of 400). When the last word of the line ends in letters the next scan's
    first word (follow) begins with, the word is cut there and gets its hyphen back, so the reader joins it with the next
    page: ab- + surditatem. Only when what that gives is a word: a Latin word by Whitaker (known) or one the book has
    twice (count: letters of the book's words), and at least two letters stay before the hyphen. Where the next scan
    begins with that fragment alone and the book has it twice or more elsewhere as a word of its own (own_words: not
    where the rest of a broken word stands; tum, sum), the line stays: "Christum" over "tum demum" may be as printed. Only a plain text ending is touched, never a word in markup.
    (the old word, its piece before the hyphen, the fragment) or None."""
    if line.get("type") == "heading":
        return None
    holder, attr = (line[-1], "tail") if len(line) else (line, "text")
    text = getattr(holder, attr) or ""
    m = re.search(r"(\S+)(\s*)$", text)
    first = re.sub(r"\W+$", "", follow.split()[0]) if follow.split() else ""
    if not m or not first or re.search(r"[-=¬]\W*$", m.group(1)):
        return None
    raw = m.group(1)
    core = re.sub(r"\W+$", "", raw)
    w, f = letters(core), letters(first)
    for k in range(len(w) - 2, 1, -1):   # the longest fragment first; two letters at least on either side
        frag = w[-k:]
        if not f.startswith(frag):
            continue
        cut = next((i for i in range(1, len(core) + 1) if letters(core[:i]) == w[:-k]), None)
        if cut is None:
            return None
        whole = core[:cut] + first
        if not (known(whole) or count[letters(whole)] >= 2):
            continue
        if f == frag and count[f] >= 2:
            return None
        setattr(holder, attr, text[:m.start(1)] + core[:cut] + "-" + m.group(2))
        return raw, core[:cut], core[cut:]
    return None


LATIN = "A-Za-zÀ-ÿſæœÆŒ"
UNREADABLE = re.compile(rf"[^{LATIN}\s]*�[^{LATIN}\s]*")   # the replacement character and the rubbish around it
IN_ITS_PLACE = ("", "c", "s", "ss", "e", "a", "o", "u", "i", "m", "n", "ct", "st", "t", "f")


def mend_unreadable(book: ET.Element, known=latin_word) -> list:
    """A word with the replacement character (U+FFFD), where the model had no letter to write: the c of a ct ligature
    (di�turus), a long s (Athenien�ium), a letter with a stroke, or nothing, often with rubbish after it
    (fi�####ta). Every letter or two that it may stand for is tried, and where exactly one Latin word comes of it
    (known), that is the word; an s is a long s inside a word where the book has long s's. Words with more than one fit,
    none, or the character twice stay as they are, as do words in markup. Each page changed gets a warning
    unreadable_mended. (owner, 25-11: 146 of the 955 such words in the works on the site.) [(scan, old, new)]"""
    out = []
    long_s = any("ſ" in (l.text or "") for l in book.iter("l"))
    for pg in book.iter("page"):
        done = []
        for l in pg.iterfind("main_text/l"):
            for el, attr in [(l, "text")] + [(c, "tail") for c in l]:
                text = getattr(el, attr) or ""
                if "�" not in text:
                    continue

                def one(m):
                    word = m.group(0)
                    j = UNREADABLE.search(word)
                    a, b = word[:j.start()], word[j.end():]
                    lead = re.match(rf"[^{LATIN}]*", a).group(0)
                    tail = re.search(rf"[^{LATIN}]*$", b).group(0)
                    a, b = a[len(lead):], b[:len(b) - len(tail)]
                    if not (a or b) or not re.fullmatch(rf"[{LATIN}]*", a + b):
                        return word
                    fits = {}
                    for c in IN_ITS_PLACE:
                        if known(a + c + b):
                            fits.setdefault((a + c + b).replace("ſ", "s").lower(), c)
                    if len(fits) != 1:
                        return word
                    c = next(iter(fits.values()))
                    if long_s and a and b:
                        c = c.replace("s", "ſ")
                    new = lead + a + c + b + tail
                    done.append((word, new))
                    return new
                setattr(el, attr, re.sub(r"\S*�\S*", one, text))
        if done:
            w = ET.Element("warning", type="unreadable_mended")
            w.text = "unreadable character mended: " + " / ".join(f"{a} -> {b}" for a, b in done)
            pg.insert(0, w)
            out += [(int(pg.get("n")), a, b) for a, b in done]
    return out


def own_words(book: ET.Element, pages: list) -> collections.Counter:
    """The book's words (letters()), but for the first word of a page and of a line after a broken one: there the rest of
    a broken word stands. Where the model glued the catchword on ("ma-" over "gis" written "magis", the next page "gis
    quàm"), that rest counted as a word of its own as often as the slip was made, and kept it (W01184, 30-11: "gis"
    began three pages). Counted so, a fragment is a word only where it stands as one."""
    count, firsts = collections.Counter(), {id(pg.find("main_text/l")) for pg in pages}
    for pg in book.iter("page"):
        broken = False
        for l in pg.iter("l"):
            ws = "".join(l.itertext()).split()
            skip = id(l) in firsts or broken
            count.update(letters(w) for k, w in enumerate(ws) if k or not skip)
            broken = bool(ws) and bool(re.search(r"[-=¬⸗]\W*$", ws[-1]))
    return count


def move_catchwords(book: ET.Element, known=latin_word, only_glued: bool = False) -> list:
    """The model sometimes puts the catchword (the first word(s) of the next page, printed below
    the last line) in the running text as well. A short last line (at most three words) that the
    next scan begins with is the catchword: it goes to <catchword> and the page gets a warning.
    Two such lines (the catchword written twice) both go. A catchword line's own para mark is an
    artefact of where it is printed, so it is not passed on: the next scan's first line starts a
    paragraph only when that scan shows it. only_glued: glued_catchword alone (transcription/repairs/fix_catchwords.py,
    on books merged before it). Returns [(scan, old word, new word)] of glued_catchword."""
    out = []
    pages = [pg for pg in book.iter("page") if pg.find("main_text/l") is not None]
    count = own_words(book, pages)
    for pg, nxt in zip(pages, pages[1:]):
        if int(nxt.get("n")) != int(pg.get("n")) + 1:
            continue
        start = " ".join("".join(l.itertext()) for l in nxt.findall("main_text/l")[:2])
        follow, digits = letters(start), with_digits(start)   # a number has to agree too (Psal. 84. over PSALMUS)
        main = pg.find("main_text")
        moved = []
        while len(main) > 1 and not only_glued:
            last = main[-1]
            text = " ".join("".join(last.itertext()).split())
            key = letters(text)
            if last.get("type") == "heading" or len(text.split()) > 3 or len(key) < 2 \
                    or not follow.startswith(key) or not digits.startswith(with_digits(text)):
                break
            moved.insert(0, text)
            main.remove(last)
        if not moved and len(main) and not only_glued:
            tail = trailing_catchword(main[-1], follow, digits)
            if tail:
                moved.append(tail)
        glued = None
        if not moved and len(main):
            glued = glued_catchword(main[-1], "".join(nxt.find("main_text/l").itertext()), count, known)
            if glued:
                moved.append(glued[2])
                out.append((int(pg.get("n")), glued[0], glued[1] + "-"))
        if not moved:
            continue
        bm = pg.find("bottom_margin")
        if bm is None:
            bm = ET.SubElement(pg, "bottom_margin")
        if not (bm.findtext("catchword") or "").strip():
            cw = bm.find("catchword")
            if cw is None:
                cw = ET.SubElement(bm, "catchword")
            cw.text = moved[-1]
        n = len(main)
        for note in pg.iterfind("marginalia/note"):
            for k in ("line_from", "line_to"):
                if (note.get(k) or "").isdigit() and int(note.get(k)) > n:
                    note.set(k, str(n))
        if glued:
            w = ET.Element("warning", type="catchword_in_word")
            w.text = f"catchword taken out of the broken word: {glued[0]} -> {glued[1]}-"
        else:
            w = ET.Element("warning", type="catchword_in_text")
            w.text = f"catchword taken out of the main text: {' / '.join(moved)}"
        pg.insert(0, w)
    return out
