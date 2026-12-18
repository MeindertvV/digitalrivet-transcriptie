"""Bring text the reader skips into the lines of books split before split_lines.gather() was there.

The model sometimes closes <main_text> at a heading and goes on with <head>/<p> under <page> or in
a second <main_text>, or puts a heading in front of it. split_page() only looked at the first
<main_text>, so the rest stayed blocks: not shown in the reader, not translated, not searched.

Here those blocks are split into printed lines as split_lines does (so with the same OCR layer, and
one line per paragraph without one). The lines the page already has are not touched, and keep their
numbers, because the translations, book_edit.json and the contents lists name them by number. So
the new lines get the numbers after the last one, also the few in front of the page's text (a
heading above it): those stand first, numbered higher than what follows.

No API calls: pages/pNNNN.xml, book.xml, book.json and no_ocr.txt are updated in place (pNNNN.para.xml
stays the model's), and pdf_boxes.json on the changed scans only. An ocr_regels.json no longer counts
after this: run ocr_check/ocr_regels.py again. New lines have no translation: translate.py does them.

Examples
  python transcription/repairs/repair_blocks.py data/W01208_Calvin_Institutionis_Christianae_Religionis_Epitome_1586
  python transcription/repairs/repair_blocks.py --all --dry-run   # what would change, nothing is written
  python transcription/repairs/repair_blocks.py --all             # every transcribed book in data/
"""

import argparse
import copy
import hashlib
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/
from common.paths import DATA, PDF_DIR, refuse_foreign  # noqa: E402
from common import lineboxes  # noqa: E402
from transcription import split_lines  # noqa: E402
from common import bookfile  # noqa: E402
from common.bookfile import flag_merged_lines, letters  # noqa: E402
from transcription.transcribe import Book  # noqa: E402

BLOCKS = ("p", "head", "l", "note")


def as_lines(blocks: list, kind: str | None, ocr) -> ET.Element:
    """The blocks as a page of their own, split by split_page and flag_merged_lines."""
    page = ET.Element("page", {"type": kind} if kind else {})
    main = ET.SubElement(page, "main_text")
    for b in blocks:
        main.append(copy.deepcopy(b))
    if not any(b.tag in ("p", "head") for b in blocks):   # split_page leaves a page of <l> alone
        main.insert(0, ET.Element("p"))
    xml, _ = split_lines.split_page(ET.tostring(page, encoding="unicode"), ocr)
    page = ET.fromstring(xml)
    flag_merged_lines(page)
    return page


def renumber(part: ET.Element, after: int) -> int:
    """The lines of as_lines() numbered from after + 1, their notes with them; the last number."""
    for l in part.iterfind("main_text/l"):
        l.set("n", str(int(l.get("n")) + after))
    for nt in part.iterfind("marginalia/note"):
        for k in ("line_from", "line_to"):
            nt.set(k, str(int(nt.get(k)) + after))
    return after + len(part.findall("main_text/l"))


def repair_page(page: ET.Element, ocr, level: int = 0) -> int:
    """Put the page's stray blocks in its <main_text> as numbered lines, where the model wrote them:
    what stands in front of <main_text> before its lines, the rest after them. A block that only
    repeats a line of the page goes. Returns the number of lines added."""
    stray = split_lines.stray_blocks(page)
    if not stray:
        return 0
    main = page.find("main_text")
    if main is None:
        main = ET.Element("main_text")
        page.insert(list(page).index(stray[0]), main)
    kept = [l for l in main if l.tag == "l"]
    known = {letters("".join(l.itertext())) for l in kept}
    before, after, passed = [], [], not kept
    for e in list(page):
        if e is main:
            passed = True
        elif e.tag == "main_text":
            inner = [c for c in e if c.tag in BLOCKS]
            after += inner
            for c in inner:
                e.remove(c)
            if not len(e):
                page.remove(e)
        elif e.tag in BLOCKS:
            (after if passed else before).append(e)
            page.remove(e)
    # (lines without a number are named by their place: translate.py)
    last = n = max([int(l.get("n")) for l in kept if (l.get("n") or "").isdigit()] + [len(kept)])
    marg = page.find("marginalia")
    for blocks, front in ((after, False), (before, True)):
        blocks = [b for b in blocks if b.tag == "note" or letters("".join(b.itertext())) not in known | {""}]
        if not any(b.tag != "note" for b in blocks):
            page.extend(blocks)   # notes with no block left to go with: the reader shows them all the same
            continue
        part = as_lines(blocks, page.get("type"), ocr)
        n = renumber(part, n)
        at = 0 if front else len(main)
        main[at:at] = part.findall("main_text/l")
        notes = part.findall("marginalia/note")
        if notes and marg is None:
            marg = ET.Element("marginalia")
            page.insert(list(page).index(main) + 1, marg)
        if notes:
            marg.extend(notes)
        for w in part.findall("warning"):
            if not any(o.text == w.text for o in page.iterfind("warning")):
                page.insert(0, w)
        if part.get("lines") and page.get("lines") is None:
            page.set("lines", part.get("lines"))
    ET.indent(page, level=level)
    return n - last


def repair_book(root: Path, dry_run: bool = False) -> tuple[int, int]:
    """Repair one book folder; returns (pages, lines added)."""
    xml = root / "book.xml"
    was = hashlib.sha1(xml.read_bytes()).hexdigest()
    tree = ET.parse(xml)
    book = tree.getroot()
    pages = [pg for pg in book.iter("page") if split_lines.stray_blocks(pg)]
    if not pages:
        return 0, 0
    pdf = PDF_DIR / (book.get("source") or "")
    source = Book(pdf) if pdf.is_file() else None
    if source is None:
        print(f"{root.name}: {pdf.name} not found: one line per paragraph")
    total = 0
    for pg in pages:
        n = int(pg.get("n"))
        ocr = source.ocr(n) if source else None
        total += repair_page(pg, ocr, level=1)
        f = root / "pages" / f"p{n:04d}.xml"
        if f.is_file() and not dry_run:
            page = ET.fromstring(f.read_text(encoding="utf-8"))
            if repair_page(page, ocr):
                f.write_text(ET.tostring(page, encoding="unicode") + "\n", encoding="utf-8")
    if dry_run:
        return len(pages), total
    bookfile.write(book, root)
    unsplit = [pg.get("n") for pg in book.iter("page") if pg.get("lines") == "none"]
    if unsplit:
        (root / "no_ocr.txt").write_text("".join(f"{n}\n" for n in unsplit), encoding="utf-8")
    if not lineboxes.patch_boxes(root, book, was, [int(pg.get("n")) for pg in pages]) and (root / "pdf_boxes.json").is_file():
        print(f"{root.name}: pdf_boxes.json was not current: the next build pairs the whole book")
    return len(pages), total


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("books", nargs="*", type=Path, help="book folders (containing book.xml and pages/)")
    ap.add_argument("--all", action="store_true", help="every book in data/ with a book.xml")
    ap.add_argument("--dry-run", action="store_true", help="report only, write nothing")
    args = ap.parse_args()
    books = sorted(p.parent for p in DATA.glob("W*/book.xml")) if args.all else args.books
    if not args.dry_run:
        refuse_foreign(*books)
    pages = lines = done = 0
    for b in books:
        p, n = repair_book(b, args.dry_run)
        if p:
            print(f"{b.name}: {p} page(s), {n} line(s) added")
            pages, lines, done = pages + p, lines + n, done + 1
    print(f"{done} book(s), {pages} page(s), {lines} line(s) added")


if __name__ == "__main__":
    main()
