"""The joins of the pages, in books merged before merge.move_catchwords and page_joins.py did them (./rivet custodes):
- the catchword the model wrote into the running text (merge.move_catchwords): a short last line, or the last words of
  the last line, that the next page begins with ("Omnes enim in Christum" over "Christum credentes"; 30-11: in 159 of
  250 random works, 2,765 times; only books merged since the catchword passes have it, and this repair did only the
  glued case until 30-11);
- the catchword glued onto the broken word at the foot of a page (owner, 25-11: "catchwoord verkeerd toegepast. Fix dit
  eens en voor altijd"): "sed hanc absurdi" over the next page's "surditatem" becomes "sed hanc ab-";
- the broken word written whole on the next page (page_joins.doubled_starts): "charita-" over "charitatem" becomes
  "charita-" over "tem" (30-11: in 155 of 250 random works, 2,503 times), and a catchword taken for a heading;
- a word with the replacement character where exactly one Latin word fits (merge.mend_unreadable, owner 25-11:
  di\ufffdturus -> dicturus).
New books get all of it at the merge (page_store.py).

Only book.xml and the book.json made from it change, as in fix_breaks.py: pages/pNNNN.xml stay as the model wrote
them, and a merge from them does the same again. Each page changed gets its warning (catchword_in_text,
catchword_in_word, word_doubled, unreadable_mended). What changes is first kept in <book>/before_catchwords/ (book.xml,
book.json, blocks.json and the translations, never overwritten by a later run) with changes.json, every line with its
scan, line number, text before and after. A translation stays with its paragraph: blocks.json gets the new hash of a
unit whose letters changed (as transcription/repairs/latin_words.py), and a unit that was only the catchword goes to
"retired" in translation_<lang>.json. The edition of a changed work is out of date by its book.xml
(sitebuild/edition/edition_inputs.py) and is built again.

  python transcription/repairs/fix_catchwords.py <work> [<work> ...] [--dry-run] [--show]
  python transcription/repairs/fix_catchwords.py --all --dry-run --show      # what would change, writes nothing
  python transcription/repairs/fix_catchwords.py --all --list FILE           # the works changed, one a line

Needs Whitaker's Words (whitakers_words, the project's Python) to tell a word: without it only the book's own words
count, and little changes.
"""

import argparse
import collections
import os
import json
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/: common/ and the other stages
from common import bookfile  # noqa: E402
from common.bookfile import line_markup  # noqa: E402
from common.paths import DATA, refuse_foreign  # noqa: E402
from common.text import block_key  # noqa: E402
from common.units import read_units  # noqa: E402
from transcription import page_joins  # noqa: E402
from transcription.merge import mend_unreadable, move_catchwords  # noqa: E402

BACKUP = "before_catchwords"
# the warning a page gets, and what it is counted as
KIND = {"catchword_in_text": "catchword", "catchword_in_word": "glued", "word_doubled": "doubled",
        "unreadable_mended": "unreadable"}
KINDS = ("catchword", "glued", "doubled", "unreadable")


def _keep(folder: Path, f: Path):
    """A copy of f in the book's backup, unless an earlier run kept it."""
    dest = folder / BACKUP / f.relative_to(folder)
    if f.is_file() and not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dest)


def keep_translations(folder: Path, before: list, after: list) -> tuple[int, int]:
    """A translation stays with its paragraph: blocks.json gets the new hash of each unit (by id) whose letters changed,
    as latin_words.keep_blocks does, and a unit that is gone (a catchword that was a paragraph of its own) goes to
    "retired" in each translation_<lang>.json, out of the reader but not lost. (rows of blocks.json, units retired)"""
    now = {u.id: u for u in after}
    pairs = [(block_key(u.la), block_key(now[u.id].la)) for u in before if u.id in now]
    once = collections.Counter(old for old, _ in pairs)
    new_of = {old: new for old, new in pairs if old != new and once[old] == 1}
    rows = 0
    path = folder / "blocks.json"
    if new_of and path.is_file():
        data = json.loads(path.read_text(encoding="utf-8"))
        for row in data["blocks"]:
            if row[1] in new_of:
                row[1] = new_of[row[1]]
                rows += 1
        if rows:
            _keep(folder, path)
            path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    gone = {u.id for u in before} - set(now)
    retired = 0
    for f in sorted(folder.glob("translation_*.json")) if gone else ():
        data = json.loads(f.read_text(encoding="utf-8"))
        out = [t for t in data.get("units", []) if t.get("id") in gone]
        if not out:
            continue
        _keep(folder, f)
        data["units"] = [t for t in data["units"] if t.get("id") not in gone]
        data["retired"] = data.get("retired", []) + out
        f.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        retired += len(out)
    return rows, retired


def repair_folder(folder: Path, write: bool = True, show: bool = False) -> collections.Counter:
    """Mend the joins of one book folder (see the module's doc); the count of each kind (KINDS) of what changed."""
    tree = ET.parse(folder / "book.xml")
    root = tree.getroot()
    lines = [(pg, l) for pg in root.iter("page") for l in pg.iterfind("main_text/l")]
    before = {id(l): line_markup(l) for _, l in lines}
    warned = collections.Counter(w.get("type") for w in root.iter("warning"))
    glued = move_catchwords(root)
    doubled = page_joins.mend(root)
    unreadable = mend_unreadable(root)
    count = collections.Counter({k: 0 for k in KINDS})
    for w in root.iter("warning"):
        if w.get("type") in KIND:
            count[KIND[w.get("type")]] += 1
    for k, v in warned.items():
        if k in KIND:
            count[KIND[k]] -= v
    if show:
        for n, old, new in glued + doubled + unreadable:
            print(f"  {folder.name[:6]} scan {n}: {old} -> {new or '(catchword)'}")
    if not write or not sum(count.values()):
        return count
    alive = {id(l) for pg in root.iter("page") for l in pg.iterfind("main_text/l")}
    changes = [{"scan": int(pg.get("n")), "line": l.get("n"), "before": before[id(l)],
                "after": line_markup(l) if id(l) in alive else None}
               for pg, l in lines if id(l) not in alive or line_markup(l) != before[id(l)]]
    units = read_units(folder / "book.xml")
    for f in (folder / "book.xml", folder / "book.json"):
        _keep(folder, f)
    log = folder / BACKUP / "changes.json"
    old = json.loads(log.read_text(encoding="utf-8"))["lines"] if log.is_file() else []
    log.write_text(json.dumps({"lines": old + changes}, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp = folder / ".fix_catchwords"
    tmp.mkdir(exist_ok=True)
    bookfile.write(root, tmp)   # written beside, then put in place: a build reading it sees the old file or the new one
    os.replace(tmp / "book.xml", folder / "book.xml")
    os.replace(tmp / "book.json", folder / "book.json")
    tmp.rmdir()
    keep_translations(folder, units, read_units(folder / "book.xml"))
    return count


def work(name: str, dry: bool, show: bool) -> collections.Counter:
    try:
        return repair_folder(DATA / name, write=not dry, show=show)
    except (ET.ParseError, OSError):
        return collections.Counter()


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("works", nargs="*", help="folder names in data/ (or their first six characters)")
    ap.add_argument("--all", action="store_true", help="every work with a book.xml")
    ap.add_argument("--dry-run", action="store_true", help="count only, write nothing")
    ap.add_argument("--show", action="store_true", help="print every word changed")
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
    total, changed, failed = collections.Counter(), [], 0
    for name in names:
        n = work(name, args.dry_run, args.show)
        if sum(n.values()):
            total.update(n)
            changed.append(name)
            print(f"{name[:6]}\t" + ", ".join(f"{k} {n[k]}" for k in KINDS if n[k]), flush=True)
    if args.list:
        args.list.write_text("".join(f"{n}\n" for n in changed), encoding="utf-8")
    print(f"{len(names)} works, {len(changed)} changed: " + ", ".join(f"{k} {total[k]}" for k in KINDS)
          + " (catchword: taken out of the text; glued: a broken word given back its hyphen; doubled: the next page's"
          " word cut to its rest; unreadable: a character mended)" + (" (dry run)" if args.dry_run else ""))


if __name__ == "__main__":
    main()
