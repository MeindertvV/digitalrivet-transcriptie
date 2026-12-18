"""Margin notes of a transcribed work moved to the sentence they stand beside, without splitting again.

Older transcriptions put a note where the model wrote it, often in mid-sentence; the reader shows it
beside that line. split_lines.anchor_notes() moves such a note to the start of its sentence, and
gives it at="first words" of that sentence (a note with line=, since 18-12, stays at its line). For a work that is already split and translated this
does the same from the model's own pages (pNNNN.para.xml) without touching the lines: the notes'
new places are found in the lines of pNNNN.xml by their letters, and only line_from, line_to and
at change. Then book.xml is merged again (transcribe.py --merge-only does the same).

  python transcription/repairs/anchor_notes.py <work> [<work> ...] [--dry-run]
  python transcription/repairs/anchor_notes.py --all --dry-run          # how many notes would move
"""

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/: common/ and the other stages
from common.paths import DATA, PDF_DIR, refuse_foreign  # noqa: E402
from common.works import folder_in, id_of  # noqa: E402
from transcription import split_lines  # noqa: E402


def letters_of(chars) -> int:
    return sum(len(split_lines.norm(c)) for c, _ in chars)


def page(para: Path, split: Path, dry: bool) -> tuple[int, int]:
    """(notes, notes moved) on one page."""
    pp = ET.fromstring(para.read_text(encoding="utf-8"))
    sp = ET.fromstring(split.read_text(encoding="utf-8"))
    marg = sp.find("marginalia")
    main = pp.find("main_text")
    if marg is None or main is None or not len(marg):
        return 0, 0
    elems = [e for e in main if e.tag in ("p", "head", "l")]
    blocks = [split_lines.flatten(e) for e in elems]
    b = -1
    for e in main:   # notes between blocks, as split_page takes them
        if e in elems:
            b = elems.index(e)
        elif e.tag == "note" and elems:
            blocks[max(b, 0)][1].append((0, e))
    before = [(id(n), pos, bi) for bi, (_, ns) in enumerate(blocks) for pos, n in ns]
    split_lines.anchor_notes(blocks)
    # letter offset in the whole page where each note now stands
    offset, start = {}, 0
    for chars, ns in blocks:
        for pos, n in ns:
            offset[id(n)] = (start + letters_of(chars[:pos]), n)
        start += letters_of(chars)
    # the letter offset where each split line starts
    lines = [l for l in sp.iterfind("main_text/l") if l.get("n")]
    line_at, k = [], 0
    for l in lines:
        line_at.append((k, l.get("n")))
        k += sum(len(split_lines.norm(c)) for c in "".join(l.itertext()))
    old = list(marg.iterfind("note"))
    new = [n for _, n in sorted(offset.values(), key=lambda x: x[0])]
    if len(old) != len(new) or not line_at:
        return len(old), 0   # the split page has other notes than the model's page: leave it
    by_text = {}
    for o in old:
        by_text.setdefault(" ".join("".join(o.itertext()).split()), []).append(o)
    moved = 0
    for off, n in sorted(offset.values(), key=lambda x: x[0]):
        same = by_text.get(" ".join("".join(n.itertext()).split()))
        if not same:
            continue
        o = same.pop(0)
        ln = next((m for s, m in reversed(line_at) if s <= off), line_at[0][1])
        if o.get("line_from") != ln:
            moved += 1
        o.set("line_from", ln)
        o.set("line_to", ln)
        if n.get("at"):
            o.set("at", n.get("at"))
    if not dry:
        split.write_text(ET.tostring(sp, encoding="unicode") + "\n", encoding="utf-8")
    return len(old), moved


def work(name: str, dry: bool) -> tuple[int, int, int]:
    root = DATA / name / "pages"
    pages = notes = moved = 0
    for para in sorted(root.glob("p????.para.xml")):
        split = root / para.name.replace(".para", "")
        if not split.exists() or not re.search(r"<note[ >]", para.read_text(encoding="utf-8")):
            continue
        try:
            n, m = page(para, split, dry)
        except ET.ParseError:
            continue
        pages += 1
        notes += n
        moved += m
    return pages, notes, moved


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("works", nargs="*")
    ap.add_argument("--all", action="store_true", help="every work with a book.xml")
    ap.add_argument("--dry-run", action="store_true", help="count only, write nothing")
    args = ap.parse_args()
    if not args.dry_run:
        refuse_foreign(DATA)
    names = sorted(p.parent.name for p in DATA.glob("W*/book.xml")) if args.all \
        else [(folder_in(DATA, id_of(w)) or Path(w)).name for w in args.works]
    total = [0, 0, 0]
    for name in names:
        p, n, m = work(name, args.dry_run)
        total = [a + b for a, b in zip(total, (p, n, m))]
        if n:
            print(f"{name[:6]}\t{p} pages\t{n} notes\t{m} moved")
        if m and not args.dry_run:
            import subprocess
            pdf = PDF_DIR / f"{name}.pdf"
            subprocess.run([sys.executable, str(Path(__file__).parents[1] / "transcribe.py"), str(pdf), "--merge-only"],
                           check=True, stdout=subprocess.DEVNULL)
    print(f"{len(names)} works, {total[0]} pages with notes, {total[1]} notes, {total[2]} moved"
          + (" (dry run)" if args.dry_run else ""))


if __name__ == "__main__":
    main()
