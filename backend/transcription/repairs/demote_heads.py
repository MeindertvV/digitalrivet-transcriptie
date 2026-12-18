"""Make the headings that are no headings (transcription/no_heading.py: a whole Bible verse or a whole paragraph that
the model marked as a heading) paragraphs in the books transcribed before page_store.py did so itself (found 13
November 2026: 15,183 in 1,023 books, /data/prdl/testset/work/headings/REPORT.md).

demote_book() makes each such heading a paragraph of its own, its text unchanged, so that every unit the reader and the
translation cut (common/units.read_units) keeps its letters and a translation still fits its block:
- no_heading.page_plan on every page; the line after a heading that ends a page starts a paragraph on the next;
- several parts in one heading become one paragraph (their starts in changes.json, for a split with a new translation
  later); one beside a real heading (THESIS I. with its whole first thesis) is left;
- the same in pages/pNNNN.xml, so that a merge keeps it, and in book.json; the model's own pNNNN.para.xml stays;
- a translation (translation_<lang>.json) says heading 0 for the unit, as the reader sets the English like the Latin;
- what it changes is first kept in <book>/before_demote_heads/ (book.xml, book.json, the pages, the translations, never
  overwritten by a later run) with changes.json, every unit with its scan, line, kinds and text.

Examples
  python transcription/repairs/demote_heads.py data/W00352_Arnoldus_...      # one book
  python transcription/repairs/demote_heads.py --all --dry-run                # what it would do, writing nothing
  python transcription/repairs/demote_heads.py --all --kinds verse-lemma,verse-numbered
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
from transcription.no_heading import KINDS, apply_page, first_line_para, is_commentary, judge, page_plan  # noqa: E402,F401

BACKUP = "before_demote_heads"


def plan_book(root, commentary: bool, kinds=KINDS) -> tuple[dict, list, int]:
    """What to change in book.xml: ({scan: {line key: "first" | "inner" | "para"}}, the units made text, the units
    left because a real heading is in them)."""
    edits, units, mixed = collections.defaultdict(dict), [], 0
    carry = False
    for page in root.iter("page"):
        scan = int(page.get("n"))
        if carry:   # a heading made text ended the page before
            key = first_line_para(page)
            if key:
                edits[scan][key] = "para"
        todo, made, left, carry = page_plan(page, commentary, kinds)
        edits[scan].update(todo)   # the line the page before set is no heading line, so nothing is overwritten
        units += [{"scan": scan, **u} for u in made]
        mixed += left
    return edits, units, mixed


def _keep(folder: Path, f: Path):
    """A copy of f in the book's backup, unless an earlier run kept it."""
    dest = folder / BACKUP / f.relative_to(folder)
    if f.is_file() and not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dest)


def demote_book(folder: Path, commentary: bool = False, kinds=KINDS, write: bool = True) -> dict:
    """Make the headings that are no headings in one book folder paragraphs (see the module's doc).
    Returns {"units": made text, "mixed": left, "kinds": {kind: parts}, "lines": lines changed}."""
    tree = ET.parse(folder / "book.xml")
    edits, units, mixed = plan_book(tree.getroot(), commentary, kinds)
    report = {"units": len(units), "mixed": mixed, "lines": sum(len(v) for v in edits.values()),
              "kinds": dict(collections.Counter(k for u in units for k in u["kinds"]))}
    if not write or not units:
        return report
    page_files = [folder / "pages" / f"p{scan:04d}.xml" for scan in edits]
    translations = sorted(folder.glob("translation_*.json"))
    for f in [folder / "book.xml", folder / "book.json", *page_files, *translations]:
        _keep(folder, f)
    log = folder / BACKUP / "changes.json"
    old = json.loads(log.read_text(encoding="utf-8"))["units"] if log.is_file() else []
    log.write_text(json.dumps({"units": old + units}, ensure_ascii=False, indent=1), encoding="utf-8")

    for page in tree.getroot().iter("page"):
        if int(page.get("n")) in edits:
            apply_page(page, edits[int(page.get("n"))])
    bookfile.write(tree.getroot(), folder)
    for f in page_files:
        if f.is_file():
            page = ET.fromstring(f.read_text(encoding="utf-8"))
            if apply_page(page, edits[int(f.name[1:5])]):
                f.write_text(ET.tostring(page, encoding="unicode") + "\n", encoding="utf-8")
    made = {f"{u['scan']}.{u['line']}" for u in units}
    for f in translations:
        data = json.loads(f.read_text(encoding="utf-8"))
        hit = [t for t in data.get("units", []) if t.get("id") in made and t.get("heading")]
        for t in hit:
            t["heading"] = 0
        if hit:
            f.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return report


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("books", nargs="*", type=Path, help="book folders (containing book.xml and pages/)")
    ap.add_argument("--all", action="store_true", help="every book in data/ with a book.xml")
    ap.add_argument("--kinds", default=",".join(sorted(KINDS)), help="which kinds become text (default: all four)")
    ap.add_argument("--dry-run", action="store_true", help="say what it would do, write nothing")
    ap.add_argument("--changed", type=Path, help="write the ids of the works it changed (would change) to this file, "
                                                 "one a line, for a build of those only")
    args = ap.parse_args()
    kinds = set(args.kinds.split(","))
    if kinds - KINDS:
        sys.exit(f"unknown kinds: {', '.join(sorted(kinds - KINDS))} (known: {', '.join(sorted(KINDS))})")
    books = sorted(p.parent for p in DATA.glob("W*/book.xml")) if args.all else args.books
    if not args.dry_run:
        refuse_foreign(*books)
    total, changed, failed = collections.Counter(), [], []
    for b in books:
        try:
            r = demote_book(b, is_commentary(b.name), kinds, write=not args.dry_run)
        except (ET.ParseError, OSError, ValueError) as e:   # one bad book does not stop the others
            print(f"{b.name[:6]}: not read ({e})")
            failed.append(b.name[:6])
            continue
        if r["units"]:
            changed.append(b.name.split("_")[0])   # W01529-02: a volume has an edition of its own
        if r["units"] or r["mixed"]:
            print(f"{b.name[:6]}: {r['units']} to text, {r['mixed']} left beside a real heading  {r['kinds']}")
        total.update({"books": bool(r["units"]), "units": r["units"], "mixed": r["mixed"], **r["kinds"]})
    print(("would make" if args.dry_run else "made") + f" {total['units']} headings text in {total['books']} books; "
          f"{total['mixed']} left beside a real heading; parts: " +
          ", ".join(f"{k} {total[k]}" for k in sorted(KINDS) if total[k]))
    if args.changed:
        args.changed.write_text("".join(f"{w}\n" for w in changed), encoding="utf-8")
    if failed:
        print(f"{len(failed)} book(s) not read: {' '.join(failed)}")
        sys.exit(1)


if __name__ == "__main__":
    main()
