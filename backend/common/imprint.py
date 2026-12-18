"""The print a scan is, read from the title page of its transcription: year, edition statement and imprint (place and
printer), so that the site says which print the reader shows (owner, 3-12: "Maak ook duidelijk welke printing getoond
wordt bij 'Read in the reader'"). The catalogue's year for a work is that of its first print; the scan may be another
(W03602, Hoornbeeck's Theologia practica, is under 1663 in the catalogue and its scan says Editio secunda, 1689).

    title_imprint(book_xml)   {"y": 1689 or None, "ed": "EDITIO SECUNDA", "t": "ULTRAJECTI, Apud ... Anno cIo Io c lxxxix."}
                              or None when the first pages have no title page

Only the first pages of book.xml are read. A year is printed in figures (1638) or in Roman numerals, also with the
old signs for M and D (cIↄ, cIɔ, clo for M; Iↄ, Io for D) and IIC for 98.
"""

import re
import xml.etree.ElementTree as ET
from pathlib import Path

FIRST = 20          # the title page is among the first scans
PRINTER = re.compile(r"\b(apud|typis|ex\s+officina|in\s+officina|officina|impensis|sumptibus|sumptu|excud\w*|prostant|typograph\w*|"
                     r"bibliopol\w*|chez|gedruckt|gedrukt|printed)\b", re.I)
EDITION = re.compile(r"\b(editio|ed\.)\s+\w+", re.I)
FIGURES = re.compile(r"\b(1[4-8]\d\d)\b")
ROMAN_SIGNS = set("MDCLXVIↃ)O01.")   # after signs()
VALID = re.compile(r"^M{1,2}(CM|CD|D?C{0,4})(XC|XL|L?X{0,4})(IX|IV|V?I{0,4})$")
NOISE = re.compile(r"\[(?:\?|illegible[^\]]*)\]")


def signs(s: str) -> str:
    """The forms the transcription gives the old signs: ↄ, ɔ, ͻ for the reversed C, ∞ for M, ɪ for I."""
    return s.translate(str.maketrans({"ↄ": "Ↄ", "ɔ": "Ↄ", "Ɔ": "Ↄ", "ͻ": "Ↄ", "Ͻ": "Ↄ", "∞": "M", "ɪ": "I"}))


def roman(s: str) -> int | None:
    """The year of a Roman numeral as printed: 'M. DC. XXXVIII', 'cIo Io c lxxxix', 'clo Ioc IIC'; None if it is none."""
    s = re.sub(r"[\s.]", "", signs(s).upper())
    s = re.sub(r"C[IL1][Ↄ)O0]", "M", s)          # cIↄ, clo: M
    s = re.sub(r"[IL1][Ↄ)O0]", "D", s)           # Iↄ, Io: D
    s = re.sub(r"IIC$", "XCVIII", s)             # the printers' own ways of writing 98, 99, 49, 80
    s = re.sub(r"IC$", "XCIX", s)
    s = re.sub(r"IL$", "XLIX", s)
    s = re.sub(r"XXC", "LXXX", s)
    if not s or not VALID.match(s):
        return None
    val = {"M": 1000, "D": 500, "C": 100, "L": 50, "X": 10, "V": 5, "I": 1}
    n = sum(-val[c] if i + 1 < len(s) and val[c] < val[s[i + 1]] else val[c] for i, c in enumerate(s))
    return n if 1450 <= n <= 1800 else None


def year_of(line: str) -> int | None:
    """The year in a line of the imprint: in figures, or the Roman numeral after 'Anno' or at its end."""
    m = FIGURES.search(line)
    if m and int(m.group(1)) <= 1800:   # a later year is a library's stamp or a reprint's note
        return int(m.group(1))
    seg = re.split(r"\banno\b", line, flags=re.I)[-1]
    toks = seg.replace(",", " ").split()
    for k in range(len(toks)):   # the longest run of tokens at the end that are all Roman signs
        tail = toks[k:]
        if all(set(signs(t).upper()) <= ROMAN_SIGNS for t in tail):
            y = roman(" ".join(tail))
            if y:
                return y
    return None


def imprint(lines: list) -> dict:
    """{"y", "ed", "t"} of the lines of one title page."""
    lines = [re.sub(r"\s+", " ", NOISE.sub("", x)).strip(" |") for x in lines]
    lines = [x for x in lines if x]
    year = next((y for x in reversed(lines) if (y := year_of(x))), None)
    ed = next((m.group(0) if len(x.split()) > 4 else x.rstrip(",. ") for x in lines if (m := EDITION.search(x))), "")
    last = len(lines)
    p = next((i for i in range(last - 1, max(last - 5, -1), -1) if PRINTER.search(lines[i])), None)
    if p is None:   # no printer named: the line with the year, and a short line before it (the place)
        p = next((i for i in range(last - 1, max(last - 4, -1), -1) if year_of(lines[i])), last - 1)
    start = p - 1 if p > 0 and len(lines[p - 1].split()) <= 4 and not EDITION.search(lines[p - 1]) else p
    return {"y": year, "ed": ed, "t": " ".join(lines[start:]) if lines else ""}


def title_imprint(book_xml: Path) -> dict | None:
    """The imprint of the first title page among the first scans that names a year (else of the first title page)."""
    found = []
    for _, el in ET.iterparse(book_xml, events=("end",)):
        if el.tag != "page":
            continue
        n = int(el.get("n") or 0)
        if el.get("type") == "title":
            got = imprint(["".join(l.itertext()) for l in el.iterfind("main_text/l")])
            if got["y"]:
                return got
            found.append(got)
        el.clear()
        if n >= FIRST:
            break
    return found[0] if found else None
