"""Broken words and gathering signatures in pages transcribed before split_lines.py handled them, without
the API and without splitting again (the line numbers stay as they are).

- A line that ends inside a word of the model's text (pNNNN.para.xml) gets the hyphen that split_page
  left out where the OCR saw none; the reader ran such a word on with a space ("terr am"). A hyphen
  that is not in the model's text and not between two letters goes ("v.67.-").
- A gathering signature set as the last line of the running text ("A ııı") goes to
  bottom_margin/signature; in the text the reader glued it to the broken word before it ("viA").

Both are done in pages/pNNNN.xml and in book.xml itself, and book.json is written from that book.xml.
book.xml is not merged again: in some works it no longer matches the pages exactly (they were changed
after the merge), and a merge would bring in those other changes too, under a translation linked to
the book.xml as it is. The reader of a changed work has to be built again (sitebuild/edition/build_reader.py).

  python transcription/repairs/fix_breaks.py <work> [<work> ...] [--dry-run] [--show]
  python transcription/repairs/fix_breaks.py --all --dry-run          # how many lines would change
"""

import argparse
import json
import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/: common/ and the other stages
from common.paths import DATA, refuse_foreign  # noqa: E402
from transcription import split_lines  # noqa: E402
from common.bookfile import book_json  # noqa: E402


def write(path: Path, data: str) -> None:
    """Write a file whole: to a new file beside it, then put in its place, so that a reader or build
    running at the same moment reads the old file or the new one, never half of it."""
    tmp = path.with_name(path.name + ".fix_breaks.tmp")
    tmp.write_text(data, encoding="utf-8")
    os.replace(tmp, path)


def text(l: ET.Element) -> str:
    return " ".join("".join(l.itertext()).split())


def fix(page: ET.Element, para: Path) -> tuple[list[ET.Element], list[ET.Element], str | None]:
    """Fix one page in place: (lines given a hyphen, lines that lost one, the signature out of the text)."""
    broken, wrong = [], []
    if page.get("lines") == "ocr" and para.is_file():
        try:
            broken, wrong = split_lines.rehyphen(page, para.read_text(encoding="utf-8"))
        except ET.ParseError:
            pass
    return broken, wrong, split_lines.signature_line(page)


def work(name: str, dry: bool, show: bool) -> tuple[int, int, int]:
    """(lines given a hyphen, hyphens taken off, signatures out of the text) in the book.xml of one work."""
    root = DATA / name
    pages = root / "pages"
    for f in sorted(pages.glob("p????.xml")):
        try:
            page = ET.fromstring(f.read_text(encoding="utf-8"))
        except ET.ParseError:
            continue
        broken, wrong, sig = fix(page, f.with_name(f.stem + ".para.xml"))
        if (broken or wrong or sig) and not dry:
            write(f, ET.tostring(page, encoding="unicode") + "\n")
    xml = root / "book.xml"
    if not xml.is_file():
        return 0, 0, 0
    tree = ET.parse(xml)
    hyph = unhyph = sigs = 0
    for page in tree.getroot().iter("page"):
        n = int(page.get("n"))
        broken, wrong, sig = fix(page, pages / f"p{n:04d}.para.xml")
        if show:
            for l in broken:
                print(f"  {name.split("_")[0]} p.{n} l.{l.get('n')}: {text(l)[-40:]}")
            for l in wrong:
                print(f"  {name.split("_")[0]} p.{n} l.{l.get('n')} no hyphen: {text(l)[-40:]}")
            if sig:
                print(f"  {name.split("_")[0]} p.{n} signature: {sig}")
        hyph += len(broken)
        unhyph += len(wrong)
        sigs += sig is not None
    if (hyph or unhyph or sigs) and not dry:
        write(xml, "<?xml version='1.0' encoding='utf-8'?>\n" + ET.tostring(tree.getroot(), encoding="unicode"))
        write(root / "book.json", json.dumps(book_json(tree.getroot()), ensure_ascii=False, indent=1))
    return hyph, unhyph, sigs


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("works", nargs="*", help="folder names in data/ (or their first six characters)")
    ap.add_argument("--all", action="store_true", help="every work with a book.xml")
    ap.add_argument("--dry-run", action="store_true", help="count only, write nothing")
    ap.add_argument("--show", action="store_true", help="print every line changed")
    args = ap.parse_args()
    if not args.dry_run:
        refuse_foreign(DATA)
    if args.all:
        names = sorted(p.parent.name for p in DATA.glob("W*/book.xml"))
    else:
        names = []
        for w in args.works:
            hit = sorted(p.name for p in DATA.glob(f"{Path(w).name}*") if p.is_dir())
            if not hit:
                sys.exit(f"no work {w} in {DATA}")
            names.append(Path(w).name if Path(w).name in hit else hit[0])
    th = tu = ts = changed = 0
    for name in names:
        h, u, s = work(name, args.dry_run, args.show)
        th, tu, ts = th + h, tu + u, ts + s
        if h or u or s:
            changed += 1
            print(f"{name.split("_")[0]}\t{h} broken word(s)\t{u} wrong hyphen(s)\t{s} signature(s)", flush=True)
    print(f"{len(names)} works, {changed} changed: {th} broken words given a hyphen, {tu} wrong hyphens taken off, "
          f"{ts} signatures out of the text"
          + (" (dry run)" if args.dry_run else ""))


if __name__ == "__main__":
    main()
