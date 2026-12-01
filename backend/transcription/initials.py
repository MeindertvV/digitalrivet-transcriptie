"""The first letter of a section missed: a large initial, often in a woodcut frame, stands to the left of the first
lines, and the model wrote the rest of the word without it (owner, 25-11: "Markeer als fout; bekijk dat ene woord met
sonnet met promt om dit te fixen en verwerk in pijplijn"). W01175 scan 4 has a woodcut T and "ABVLAM nuper in Polonia";
the model wrote "Abulam nuper".

mark() looks at the first word of every paragraph and of every line after a heading. When that word is no word (not
Latin by Whitaker through common/lexicon, and not twice in the book) and one letter before it makes a word (Latin, or
twice in the book: the dictionary of a book in another language), the page gets a warning initial_missing, which the
reader shows as "controleren"; the text stays. What the scan has there is decided by Haiku looking at it
(transcription/repairs/fix_initials.py, ./rivet initialen) and kept in initials.json in the work's folder
{"scan:line": {"word": as transcribed, "read": as printed}}: mark() puts a reading of one letter more in the line, with
a warning initial_restored that the reader does not show; a reading of the word as it is takes the mark away. So every
merge (page_store.py) does it again from pages/ as it was decided. A first word that is a word without its initial
(Hac read as ac) is not seen.
"""
import collections
import json
import re
import string
import xml.etree.ElementTree as ET
from pathlib import Path

from common.bookfile import letters

FILE = "initials.json"
ROMAN = re.compile(r"[ivxlcdmj]+")   # a number (XXIX, iij) is no word missing its first letter
WORD = re.compile(r"\s*([^\W\d_]+)([-=¬]?)(?=[\s,.;:!?)]|$)")


def key(w: str) -> str:
    """A word as the book's count has it: lower case, letters only, long s as s."""
    return "".join(c for c in w.lower().replace("ſ", "s") if c.isalpha())


def restore_word(w: str, c: str) -> str:
    """The word with its initial c before it: TABVLAM for ABVLAM, Tabulam for Abulam or abulam, Quemadmodum for
    Vemadmodum (a v inside a word is a u, as the books print it)."""
    if len(w) > 1 and w.isupper():
        return c.upper() + w
    rest = w[1:].lower() if w[1:2].isupper() else w[1:]   # VPerfuit (the second capital of the print): Superfuit
    first = w[:1].lower()
    return c.upper() + ("u" if first == "v" else first) + rest


def candidates(w: str, count, known) -> list:
    """The words one letter before w makes, when w itself is no word; [] when it is one."""
    k = key(w)
    if len(k) < 2 or known(w) or count[k] >= 2 or ROMAN.fullmatch(k):
        return []
    return [restore_word(w, c) for c in string.ascii_lowercase if known(c + k) or count[c + k] >= 2]


def one_more(word: str, read: str) -> str | None:
    """The letter read before the word, when read is the word with one letter more in front (u/v, i/j, long s as
    the transcription and the print differ on them); else None."""
    r = letters(read)
    if len(r) == len(letters(word)) + 1 and r[1:] == letters(word) and read[:1].isalpha():
        return read[0]
    return None


def verdict(word: str, answer: dict, cands: list | None = None) -> str | None:
    """What a sure answer {"word", "sure"} of the model says is printed: the word with its initial, the word as it is,
    or None (not sure, or a reading that is neither). cands: the words the initial may make (candidates()); a reading
    that makes none of them is None: Haiku read the F of Fides as E, the P of POSTEA as D (92 of 3,094 on 25-11)."""
    if not answer or answer.get("sure") is not True:
        return None
    read = re.sub(r"[^\w]", "", str(answer.get("word") or ""))
    if not read:
        return None
    ini = re.sub(r"[^\w]", "", str(answer.get("initial") or ""))
    if len(ini) == 1 and ini.isalpha() and letters(read[:1]) != letters(ini):
        read = ini + read   # Haiku names the initial S and still writes "Chola" (W00045, 25-11)
    if letters(read) == letters(word):
        return word
    c = one_more(word, read)
    if not c:
        return None
    if cands is not None and letters(c + word) not in {letters(x) for x in cands}:
        return None
    return restore_word(word, c)


def first_word(lines: list, i: int) -> tuple[str, str] | None:
    """(the word as it stands at the start of line i, the whole word when it is broken at the line end) or None when
    the line does not begin with a word in plain text."""
    l = lines[i]
    m = WORD.match(l.text or "")
    if not m or not (l.text or "").strip():
        return None
    piece = m.group(1)
    if m.group(2) and m.end() >= len((l.text or "").rstrip()) and i + 1 < len(lines):
        n = WORD.match(lines[i + 1].text or "")
        return (piece, piece + n.group(1)) if n else None
    return piece, piece


BROKEN = re.compile(r"[-=¬⸗]\s*$")


def starts(lines: list, broken_before: bool = False):
    """The indices of the lines that begin a paragraph or follow a heading, but for a line whose line before ends
    in a broken word (expi- over "andique", Aha- over "ron": the rest of that word, not a word without its initial).
    broken_before: the last line of the page before does (for the first line of this one)."""
    for i, l in enumerate(lines):
        if l.get("type") == "heading":
            continue
        before = "".join(lines[i - 1].itertext()) if i else ""
        if (BROKEN.search(before) if i else broken_before):
            continue
        if l.get("para") == "true" or (i and lines[i - 1].get("type") == "heading"):
            yield i


def mark(book: ET.Element, known, decided: dict) -> list:
    """Warn of a first letter missing, or put in what decided says is printed (see the module). Returns
    [(scan, line n, word, candidates)] of what is still to be decided."""
    count = collections.Counter(key(w) for l in book.iter("l") for w in "".join(l.itertext()).split())
    out = []
    last = ""
    for pg in book.iter("page"):
        for w in [w for w in pg.findall("warning") if w.get("type") == "initial_missing"]:
            pg.remove(w)
        lines = pg.findall("main_text/l")
        broken_before = bool(BROKEN.search(last))
        if lines:
            last = "".join(lines[-1].itertext())
        for i in starts(lines, broken_before):
            got = first_word(lines, i)
            if not got:
                continue
            piece, word = got
            cands = candidates(word, count, known)
            if not cands:
                continue
            n = lines[i].get("n") or str(i + 1)
            d = decided.get(f"{pg.get('n')}:{n}") or {}
            if d.get("word") == word:
                if letters(d.get("read") or "") == letters(word):
                    continue   # as printed
                c = one_more(word, d.get("read") or "")
                if c and letters(c + word) in {letters(x) for x in cands}:   # a reading that makes no word: not put in
                    l = lines[i]
                    at = l.text.index(piece)
                    l.text = l.text[:at] + restore_word(piece, c) + l.text[at + len(piece):]
                    w = ET.Element("warning", type="initial_restored", line=n)
                    w.text = f"initial restored from the scan: {word} -> {restore_word(word, c)}"
                    pg.insert(0, w)
                    continue
            w = ET.Element("warning", type="initial_missing", line=n, word=word)
            w.text = f"first letter (initial) missing? {word}: {' / '.join(cands)}"
            pg.insert(0, w)
            out.append((int(pg.get("n")), n, word, cands))
    return out


def load(folder: Path) -> dict:
    f = folder / FILE
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}


def save(folder: Path, decided: dict):
    tmp = folder / (FILE + ".tmp")
    tmp.write_text(json.dumps(decided, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    tmp.replace(folder / FILE)
