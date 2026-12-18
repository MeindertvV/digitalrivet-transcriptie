"""The checks of transcription/checks.py on the books there are, the PDF's own OCR layer as witness (owner, 25-11: "Doe
alles wat je hebt voorgesteld; als goed dan houden en incorporeren in de pijplijn"): a page number read badly where the
pages around it say what it is (2u between 23 and 25; no witness needed), page numbers out of sequence, a catchword against the next page's first word, and words the dictionary does not know where the OCR line reads
them otherwise. No model, no cost. The OCR layer is the PDF's text layer (Internet Archive), or the layer made on the
pc for a scan without one (common/works.text_pdf); a line's place on the scan is its box in pdf_boxes.json, so the
word check needs that file (the site build makes it); the other two do not.

Only book.xml and book.json change, as in fix_catchwords.py; each change has its warning on the page. Running it
again changes nothing more (what is mended is a word, and what the OCR does not confirm stays).

  python transcription/repairs/fix_checks.py <work> [<work> ...] [--dry-run] [--show]
  python transcription/repairs/fix_checks.py --all --list FILE        # the works changed, one a line
"""
import argparse
import collections
import json
import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/: common/ and the other stages
from common.bookfile import write  # noqa: E402
from common.paths import DATA, PDF_DIR, refuse_foreign  # noqa: E402
from common.works import text_pdf  # noqa: E402
from transcription import checks, initials  # noqa: E402
from transcription.merge import latin_word  # noqa: E402


class Layer:
    """The OCR layer of a book's PDF: its words per scan, in ten-thousandths of the page, read when asked."""

    def __init__(self, folder: Path):
        import pymupdf
        pdf = PDF_DIR / f"{folder.name}.pdf"
        self.doc = pymupdf.open(text_pdf(folder, pdf)[0]) if pdf.is_file() else None
        cache = folder / "pdf_boxes.json"
        self.boxes = json.loads(cache.read_text(encoding="utf-8")).get("boxes", {}) if cache.is_file() else {}
        self._words = {}

    def page(self, scan: int) -> list:
        if scan not in self._words:
            if self.doc is None or not 0 < scan <= self.doc.page_count:
                self._words[scan] = []
            else:
                p = self.doc[scan - 1]
                W, H = p.rect.width or 1, p.rect.height or 1
                self._words[scan] = [(x[0] / W * 1e4, x[1] / H * 1e4, x[2] / W * 1e4, x[3] / H * 1e4, x[4])
                                     for x in p.get_text("words")]
                if len(self._words) > 8:
                    self._words.pop(next(iter(self._words)))
        return self._words[scan]

    def band(self, scan: int, top: float, bottom: float) -> list:
        return [x[4] for x in self.page(scan) if top * 1e4 <= (x[1] + x[3]) / 2 <= bottom * 1e4]

    def head_foot(self, scan: int) -> list:
        return self.band(scan, 0, 0.12) + self.band(scan, 0.9, 1)

    def catch(self, scan: int, where: str) -> list:
        return self.band(scan, 0, 0.3) if where == "top" else self.band(scan, 0.8, 1)

    def line(self, scan: int, i: int):
        rows = self.boxes.get(str(scan)) or []
        b = rows[i] if i < len(rows) else None
        if not b:
            return None
        bs = b if isinstance(b[0], list) else [b]
        return [x[4] for x in self.page(scan)
                if any(bb[0] - 30 <= (x[0] + x[2]) / 2 <= bb[2] + 30 and bb[1] <= (x[1] + x[3]) / 2 <= bb[3] for bb in bs)]

    def close(self):
        if self.doc is not None:
            self.doc.close()


def work(name: str, dry: bool, show: bool) -> collections.Counter:
    folder = DATA / name
    try:
        root = ET.parse(folder / "book.xml").getroot()
    except (ET.ParseError, OSError):
        return collections.Counter()
    count = collections.Counter(initials.key(w) for l in root.iter("l") for w in "".join(l.itertext()).split())

    def known(w: str) -> bool:
        return count[initials.key(w)] >= 3 or latin_word(w)

    layer = Layer(folder)
    try:
        got = {"page_sequence": checks.page_sequence(root),
               "page_number": checks.page_numbers(root, layer.head_foot),
               "catchword": checks.catchwords(root, known, layer.catch),
               "word": checks.words(root, known, layer.line)}
    finally:
        layer.close()
    n = collections.Counter({k: len(v) for k, v in got.items()})
    if show:
        for k, v in got.items():
            for row in v:
                print(f"  {name[:6]} {k}: {' '.join(map(str, row))}")
    if sum(n.values()) and not dry:
        tmp = folder / ".fix_checks"
        tmp.mkdir(exist_ok=True)
        write(root, tmp)   # written beside, then put in place: a build reading it sees the old file or the new one
        os.replace(tmp / "book.xml", folder / "book.xml")
        os.replace(tmp / "book.json", folder / "book.json")
        tmp.rmdir()
    return n


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("works", nargs="*", help="folder names in data/ (or their first six characters)")
    ap.add_argument("--all", action="store_true", help="every work with a book.xml")
    ap.add_argument("--dry-run", action="store_true", help="count only, write nothing")
    ap.add_argument("--show", action="store_true", help="print every change")
    ap.add_argument("--list", type=Path, help="write the names of the works changed here, one a line")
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
    total, changed = collections.Counter(), []
    for name in names:
        n = work(name, args.dry_run, args.show)
        if sum(n.values()):
            total += n
            changed.append(name)
            print(f"{name[:6]}\t" + "\t".join(f"{k} {v}" for k, v in n.items() if v), flush=True)
    if args.list:
        args.list.write_text("".join(f"{n}\n" for n in changed), encoding="utf-8")
    print(f"{len(names)} works, {len(changed)} changed: "
          + ", ".join(f"{total[k]} {k}s" for k in ("page_sequence", "page_number", "catchword", "word"))
          + (" (dry run)" if args.dry_run else ""))


if __name__ == "__main__":
    main()
