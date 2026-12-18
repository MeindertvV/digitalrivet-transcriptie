"""Mend the words that are no Latin words (transcription/latin_words.py: a word cut at a line end without its hyphen,
a long s read as f, soft hyphens and HTML entities as text) in the books merged before page_store.py did so itself
(found 13 November 2026 over 39 works: 1.3% of the words cut, 0.67% with an f for a long s,
/data/prdl/testset/work/latin_check/).

repair_folder() mends book.xml and writes book.json from it. What it changes is first kept in
<book>/before_latin_words/ (book.xml, book.json and blocks.json, never overwritten by a later run) with changes.json: every
line with its scan, line number, text before and after. blocks.json gets the new hash of a unit whose letters changed
(keep_blocks), so that its translation stays with it. The pages (pNNNN.xml) stay as the model answered: a merge again
(transcribe.py --merge-only) mends the book the same way. No letter is added or lost but the hyphen, so a translation
still fits its block. A second run finds nothing left.

Examples
  python transcription/repairs/latin_words.py data/W00837_Bullinger_...       # one book
  python transcription/repairs/latin_words.py --all --dry-run                 # what it would do, writing nothing
  python transcription/repairs/latin_words.py --all --changed logs/latin_words_werken.txt
"""

import argparse
import collections
import json
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/
from common import bookfile  # noqa: E402
from common.paths import DATA, refuse_foreign  # noqa: E402
from common.text import block_key  # noqa: E402
from common.units import read_units  # noqa: E402
from transcription.latin_words import KINDS, repair_book  # noqa: E402

BACKUP = "before_latin_words"


def _keep(folder: Path, f: Path):
    """A copy of f in the book's backup, unless an earlier run kept it."""
    dest = folder / BACKUP / f.relative_to(folder)
    if f.is_file() and not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dest)


def keep_blocks(folder: Path, before: list, after: list) -> int:
    """blocks.json with the new hash of each unit whose letters the repair changed (an f made s, an entity gone), so
    that the unit keeps its block and its translation: translation/blocks.sync finds a block again by its hash, and
    by its likeness only between two blocks it found; a book in which nearly every paragraph changed has few of
    those (W02501, Gesner's letters, lost one translation so). Only when the units are the same ones (ids) and an
    old hash stands for one unit. Returns the rows changed."""
    path = folder / "blocks.json"
    if not path.is_file() or [u.id for u in before] != [u.id for u in after]:
        return 0
    pairs = [(block_key(a.la), block_key(b.la)) for a, b in zip(before, after)]
    once = collections.Counter(old for old, _ in pairs)
    new_of = {old: new for old, new in pairs if old != new and once[old] == 1}
    if not new_of:
        return 0
    data = json.loads(path.read_text(encoding="utf-8"))
    n = 0
    for row in data["blocks"]:
        if row[1] in new_of:
            row[1] = new_of[row[1]]
            n += 1
    if n:
        _keep(folder, path)
        path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return n


def repair_folder(folder: Path, write: bool = True) -> collections.Counter:
    """Mend one book folder (see the module's doc); returns the count of each kind (latin_words.KINDS)."""
    tree = ET.parse(folder / "book.xml")
    changes = []
    count = repair_book(tree.getroot(), changes)
    if not write or not changes:
        return count
    before = read_units(folder / "book.xml")
    for f in (folder / "book.xml", folder / "book.json"):
        _keep(folder, f)
    log = folder / BACKUP / "changes.json"
    old = json.loads(log.read_text(encoding="utf-8"))["lines"] if log.is_file() else []
    log.write_text(json.dumps({"lines": old + changes}, ensure_ascii=False, indent=1), encoding="utf-8")
    bookfile.write(tree.getroot(), folder)
    keep_blocks(folder, before, read_units(folder / "book.xml"))
    return count


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("books", nargs="*", type=Path, help="book folders (containing book.xml)")
    ap.add_argument("--all", action="store_true", help="every book in data/ with a book.xml")
    ap.add_argument("--dry-run", action="store_true", help="say what it would do, write nothing")
    ap.add_argument("--changed", type=Path, help="write the ids of the works it changed (would change) to this file, "
                                                 "one a line, for a build of those only")
    args = ap.parse_args()
    books = sorted(p.parent for p in DATA.glob("W*/book.xml")) if args.all else args.books
    if not args.dry_run:
        refuse_foreign(*books)
    total, changed, failed = collections.Counter(), [], []
    for b in books:
        try:
            r = repair_folder(b, write=not args.dry_run)
        except (ET.ParseError, OSError, ValueError) as e:   # one bad book does not stop the others
            print(f"{b.name[:6]}: not read ({e})")
            failed.append(b.name[:6])
            continue
        if sum(r.values()):
            changed.append(b.name.split("_")[0])   # W01529-02: a volume has an edition of its own
            print(f"{b.name.split('_')[0]}: " + ", ".join(f"{k} {r[k]}" for k in KINDS if r[k]), flush=True)
        total.update(r)
        total["books"] += bool(sum(r.values()))
    print(("would mend" if args.dry_run else "mended") + f" {total['books']} of {len(books)} books: " +
          ", ".join(f"{k} {total[k]}" for k in KINDS))
    if args.changed:
        args.changed.write_text("".join(f"{w}\n" for w in changed), encoding="utf-8")
    if failed:
        print(f"{len(failed)} book(s) not read: {' '.join(failed)}")
        sys.exit(1)


if __name__ == "__main__":
    main()
