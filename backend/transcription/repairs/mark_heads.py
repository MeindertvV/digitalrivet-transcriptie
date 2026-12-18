"""Mark where each heading starts in books transcribed before split_lines.py did so (para="true" on
the first line of every heading), from the model's own versions of the pages (pNNNN.para.xml).
No API calls and no PDF needed: pages/pNNNN.xml, book.xml and book.json are updated in place, so a
heading printed over several lines can be told from two headings in a row.

Examples
  python transcription/repairs/mark_heads.py data/W02999_Grynaeus_De_ecclesia_Dei_1582
  python transcription/repairs/mark_heads.py --all          # every transcribed book in data/
"""

import argparse
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/
from common.paths import DATA, refuse_foreign  # noqa: E402
from transcription import split_lines  # noqa: E402
from common import bookfile  # noqa: E402


def mark_book(root: Path) -> int:
    """Mark the headings of one book folder; returns the number of lines marked."""
    pages_dir, total = root / "pages", 0
    paras = {int(f.name[1:5]): f for f in pages_dir.glob("p*.para.xml")}
    for n, para in sorted(paras.items()):
        f = pages_dir / f"p{n:04d}.xml"
        if f.is_file():
            page = ET.fromstring(f.read_text(encoding="utf-8"))
            if split_lines.mark_heads(page, para.read_text(encoding="utf-8")):
                f.write_text(ET.tostring(page, encoding="unicode") + "\n", encoding="utf-8")
    xml = root / "book.xml"
    if not xml.is_file() or not paras:
        return 0
    tree = ET.parse(xml)
    for page in tree.getroot().iter("page"):
        para = paras.get(int(page.get("n")))
        if para is not None:
            total += split_lines.mark_heads(page, para.read_text(encoding="utf-8"))
    if total:
        bookfile.write(tree.getroot(), root)
    return total


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("books", nargs="*", type=Path, help="book folders (containing book.xml and pages/)")
    ap.add_argument("--all", action="store_true", help="every book in data/ with a book.xml")
    args = ap.parse_args()
    books = sorted(p.parent for p in DATA.glob("W*/book.xml")) if args.all else args.books
    refuse_foreign(*books)
    for b in books:
        n = mark_book(b)
        if n:
            print(f"{b.name}: {n} heading start(s) marked")


if __name__ == "__main__":
    main()
