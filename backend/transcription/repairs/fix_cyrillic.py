"""Replace Cyrillic look-alikes inside Latin words with the Latin letter (`mercеdem` with a Cyrillic е →
`mercedem`). Haiku does this now and then; the word looks right but search does not find it.

Only a word that holds both Latin and Cyrillic letters is touched. Where a letter can be read two ways the
reading that occurs as a Latin word in the same book wins; if none does the word stays. Whole Cyrillic
words (Russian) and letters without a reading are left and listed.
No API calls: pages/pNNNN*.xml, book.xml and book.json of each book are rewritten in place, and only when
something changed. Dry run unless --apply is given.

Examples
  python transcription/repairs/fix_cyrillic.py                    # count per book, change nothing
  python transcription/repairs/fix_cyrillic.py --apply            # every book in data/
  python transcription/repairs/fix_cyrillic.py --apply data/W01206_Calvin_...
"""

import argparse
import re
import sys
from collections import Counter
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/
from common.paths import DATA, refuse_foreign  # noqa: E402

CYRILLIC = r"Ѐ-ԯᲀ-᲏ⷠ-ⷿꙀ-ꚟ"
WORD = re.compile(rf"[\w{CYRILLIC}]+")
HAS_CYR = re.compile(rf"[{CYRILLIC}]")
HAS_LATIN = re.compile(r"[A-Za-zÀ-ɏſ]")

# Cyrillic letter -> the Latin letters it can stand for. Haiku writes some by shape (р for p) and some by sound
# (р for r in `nostер`, у for u in `factурum`), so a letter may have two readings; the book's own Latin words decide.
READING = {
    "а": "a", "в": "vb", "е": "e", "и": "i", "к": "k", "м": "m", "н": "nh", "о": "o", "п": "p", "р": "pr",
    "с": "c", "т": "t", "у": "uy", "х": "x", "і": "i", "ј": "j", "ѕ": "s", "ц": "c", "д": "d", "б": "b",
    "ҫ": "c", "ԁ": "d", "ԛ": "q", "ԝ": "w", "һ": "h", "ѵ": "v", "л": "l", "з": "z",
}
LATIN_WORD = re.compile(r"[A-Za-z\u00C0-\u024F\u017F]+")
MAX_AMBIGUOUS = 6


def readings(word: str) -> list[str] | None:
    """Every Latin spelling of a mixed word, or None when a Cyrillic letter has no reading."""
    options = []
    for c in word:
        if not HAS_CYR.match(c):
            options.append(c)
        elif c.lower() in READING:
            r = READING[c.lower()]
            options.append(r.upper() if c.isupper() else r)
        else:
            return None
    if sum(len(o) > 1 for o in options) > MAX_AMBIGUOUS:
        return None
    return ["".join(t) for t in product(*options)]


def vocabulary(text: str) -> Counter:
    return Counter(w.lower() for w in LATIN_WORD.findall(text) if len(w) > 1)


def choose(word: str, vocab: Counter) -> str | None:
    """The reading that is a word of this book (the commonest if several); a word with one possible reading
    needs no proof; otherwise None and the word stays."""
    cands = readings(word)
    if not cands:
        return None
    known = [c for c in cands if vocab[c.lower()]]
    if known:
        return max(known, key=lambda c: vocab[c.lower()])
    return cands[0] if len(cands) == 1 else None


def fix_text(text: str, fixes: dict[str, str]) -> str:
    return WORD.sub(lambda m: fixes.get(m.group(), m.group()), text)


def fix_book(root: Path, apply: bool) -> tuple[int, Counter]:
    """Replace the mixed words of one book; returns (words replaced in book.xml, words left alone)."""
    xml = root / "book.xml"
    if not xml.is_file():
        return 0, Counter()
    base = xml.read_text(encoding="utf-8")
    if not HAS_CYR.search(base):
        return 0, Counter()
    vocab, fixes, left, replaced = vocabulary(base), {}, Counter(), 0
    for m in WORD.finditer(base):
        w = m.group()
        if not HAS_CYR.search(w) or not HAS_LATIN.search(w):
            continue
        if w not in fixes:
            fixed = choose(w, vocab)
            if fixed is not None:
                fixes[w] = fixed
        if w in fixes:
            replaced += 1
        else:
            left[w] += 1
    if apply and fixes:
        for f in [xml, root / "book.json"] + sorted((root / "pages").glob("p*.xml")):
            if f.is_file():
                text = f.read_text(encoding="utf-8")
                new = fix_text(text, fixes)
                if new != text:
                    f.write_bytes(new.encode("utf-8"))  # bytes: the line endings stay as they were
    return replaced, left


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("books", nargs="*", type=Path, help="book folders (default: every book in data/)")
    ap.add_argument("--apply", action="store_true", help="write the changes (default: only count)")
    args = ap.parse_args()
    books = args.books or sorted(p.parent for p in DATA.glob("W*/book.xml"))
    if args.apply:
        refuse_foreign(*books)
    total, rest = 0, Counter()
    for root in books:
        n, left = fix_book(root, args.apply)
        left.pop(None, None)
        if n or left:
            print(f"{root.name}: {n} replaced" + (f", {sum(left.values())} left" if left else ""))
        total += n
        rest.update(left)
    print(f"{'replaced' if args.apply else 'would replace'} {total} occurrences (words in book.xml)")
    if rest:
        print("left alone:", ", ".join(f"{w} ×{c}" for w, c in rest.most_common(30)))


if __name__ == "__main__":
    main()
