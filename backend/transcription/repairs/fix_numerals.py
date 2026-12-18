"""Write a number printed with a reversed C as an ordinary Roman numeral, in books already transcribed.

The print has CIↃ for M and IↃ for D, often lower case, spaced or with stops: "Anno cIↄ Iↄ c v." The
model copied that in many forms ("cIo Io c v.", "clɔ. Ioc. Li.", "CIɔ.Iɔ C XLII", "cIↄ Iocv"); since
9 November the prompts ask for MDCV. This does the same to what was transcribed before, without a model:
"Anno cIo Io c v." -> "Anno MDCV.", "clɔ. Ioc. Li." -> "MDCLI.", "clo cccLx." -> "MCCCLX.".

What follows the M and D is kept letter for letter, in capitals (u -> V, j -> I), also an irregular
form such as XXCII; only spaces and stops inside the number go. A number is left alone, and listed as
doubtful, when a letter that is no numeral is joined to it ("c rx", "cIoIonxxvi"), when the year would
fall outside 1000-1720, or when it ends a line and goes on in the next ("Anno cIo Io" | "c v.").
The model's own notes (<notes>, "notes") are not touched: they describe the print.

Files: pages/pNNNN.xml and .para.xml, book.xml, book.json, translation_*.json, sentences_*.json,
structure.json, toc_haiku.json, and the same in ocr_layer/. Each file is copied to --backup before it
is changed. Afterwards run translation/relink.py --write on the works (the Latin of a block changed)
and rebuild their editions (sitebuild/build.py, or build_reader.py per work).

Examples
  python transcription/repairs/fix_numerals.py --all --dry-run          # what would change, nothing written
  python transcription/repairs/fix_numerals.py data/W03602_Hoornbeeck_Theologia_practica_1663
  python transcription/repairs/fix_numerals.py --all --backup /data/prdl/backup_numerals_2026-11-09
"""

import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/
from common.paths import DATA, refuse_foreign  # noqa: E402

REV = "ↄɔƆↃ"                                   # the reversed C as fonts and the model have it
M_FORM = re.compile(rf"[cC][Il1|]([oO0){REV}])")  # CIↃ, cIo, clɔ, CI)
D_FORM = re.compile(rf"[Il1|][oO0){REV}]|[{REV}](?![A-Za-z])")  # IↃ, Io, lo; a lone Ↄ
CHUNK = re.compile(r"[ivxlcjuıIVXLCJU]+(?![^\W\d_])")   # a whole word only: not the I of "In"
SEP = re.compile(r"[ .]*")
ROMAN = re.compile(r"^(C{0,4})(XC|XL|XXC|L?X{0,4})(IX|IIX|IV|V?I{0,5})$")
LETTER = re.compile(r"[^\W\d_]")
# a short word of numeral letters and the letters OCR and the model put for them (r, n, t, 1): "rx", "Ixr"
GARBLED = re.compile(r"(?=[a-zA-Z1ı]*[ivxlcIVXLCı])(?=[a-zA-Z1ı]*[rnt1RNT])([ivxlcrntjIVXLCRNTJ1ı]{2,4})(?![^\W_])")


def value(rest: str) -> int | None:
    """The value of what follows M (and D), read loosely (XXC is 80, IIX 8), or None if it is no numeral."""
    m = ROMAN.match(rest)
    if not m:
        return None
    c, x, i = m.groups()
    tens = {"XC": 90, "XL": 40, "XXC": 80}.get(x, (50 if x.startswith("L") else 0) + 10 * x.count("X"))
    ones = {"IX": 9, "IIX": 8, "IV": 4}.get(i, (5 if i.startswith("V") else 0) + i.count("I"))
    return 100 * len(c) + tens + ones


def norm(chunk: str) -> str:
    return chunk.upper().replace("U", "V").replace("J", "I")   # "ı".upper() is already I


def scan(text: str, at: int):
    """Read a number starting with an M form at text[at:]. Returns (end, numeral, why_doubtful)."""
    m = M_FORM.match(text, at)
    unicode_m = m.group(1) in REV
    end = m.end()
    d = D_FORM.match(text, SEP.match(text, end).end())
    has_d = bool(d)
    if has_d:
        end = d.end()
    elif end < len(text) and LETTER.match(text[end]):
        return end, None, None          # a word that starts like it: "Clovis", "Clodius"
    rest = ""
    while True:
        s = SEP.match(text, end).end()
        c = CHUNK.match(text, s)
        if not c or value(rest + norm(c.group(0))) is None:
            break
        rest, end = rest + norm(c.group(0)), c.end()
    if end < len(text) and LETTER.match(text[end]):
        return end, None, ("letters joined to it" if has_d or unicode_m else None)
    g = GARBLED.match(text, SEP.match(text, end).end())
    if g and g.group(1).lower() not in ("in", "int"):
        return g.end(), None, "a misread numeral after it"   # "clo Io c rx." : the rest is lost
    if not has_d and not rest:
        return end, None, None          # a bare CIↃ or clo: not taken
    if not has_d and not (unicode_m or rest.startswith("C")):
        return end, None, None          # "clo vi": too weak
    year = 1000 + (500 if has_d else 0) + (value(rest) or 0)
    if year > 1720 or (not has_d and year >= 1500):
        return end, None, f"year {year}"
    return end, "M" + ("D" if has_d else "") + rest, None


START = re.compile(rf"(?<![^\W_])[cC][Il1|][oO0){REV}]")


def convert(text: str, line_ends: bool):
    """The text with every number converted; and the doubtful ones as (context, why)."""
    out, last, doubts, done = [], 0, [], []
    for m in START.finditer(text):
        if m.start() < last:
            continue
        end, numeral, why = scan(text, m.start())
        original = text[m.start():end]
        if numeral == "MD" and line_ends and not text[end:].strip() and not original.endswith("."):
            why, numeral = "cut at the end of the line", None   # "Anno cIo Io" | "c v."
        if why:
            doubts.append((text[max(0, m.start() - 25):end + 15], why))
        if numeral:
            out.append(text[last:m.start()])
            out.append(numeral)
            last = end
            done.append((original, numeral))
    out.append(text[last:])
    return "".join(out), done, doubts


# ---- files

def fix_xml(t: str):
    """Text between tags only, and not inside <notes>. A line (<l>) ends where its element ends."""
    parts = re.split(r"(<[^>]*>)", t)
    in_notes, done, doubts = 0, [], []
    for k, p in enumerate(parts):
        if p.startswith("<"):
            if re.match(r"<notes\b", p) and not p.endswith("/>"):
                in_notes += 1
            elif p.startswith("</notes"):
                in_notes = max(0, in_notes - 1)
            continue
        if in_notes or not START.search(p):
            continue
        nxt = parts[k + 1] if k + 1 < len(parts) else ""
        parts[k], d1, d2 = convert(p, line_ends=nxt.startswith("</l"))
        done += d1
        doubts += d2
    return "".join(parts), done, doubts


def fix_json(obj, done, doubts, key=None):
    if isinstance(obj, str):
        if key == "notes" or not START.search(obj):
            return obj
        new, d1, d2 = convert(obj, line_ends=key == "text")
        done += d1
        doubts += d2
        return new
    if isinstance(obj, list):
        return [fix_json(x, done, doubts, key) for x in obj]
    if isinstance(obj, dict):
        return {k: (v if k == "notes" else fix_json(v, done, doubts, k)) for k, v in obj.items()}
    return obj


def dumps_like(obj, original: str) -> str | None:
    """Write obj in the layout the file had, or None if no known layout gives the same file back."""
    old = json.loads(original)
    for kw in ({"indent": 1}, {"separators": (",", ":")}, {"indent": 2}, {}, {"indent": 1, "separators": (",", ":")}):
        for end in ("", "\n"):
            if json.dumps(old, ensure_ascii=False, **kw) + end == original:
                return json.dumps(obj, ensure_ascii=False, **kw) + end
    return None


def files_of(work: Path):
    for base in (work, work / "ocr_layer"):
        if not base.is_dir():
            continue
        pages = base / "pages"
        if pages.is_dir():
            yield from sorted(pages.glob("p*.xml"))
        for name in ("book.xml", "book.json", "structure.json", "toc_haiku.json"):
            if (base / name).is_file():
                yield base / name
        yield from sorted(base.glob("translation_*.json"))
        yield from sorted(base.glob("sentences_*.json"))


def fix_work(work: Path, write: bool, backup: Path | None, report):
    changed = 0
    for f in files_of(work):
        t = f.read_text(encoding="utf-8")
        if not START.search(t):
            continue
        if f.suffix == ".xml":
            new, done, doubts = fix_xml(t)
        else:
            done, doubts = [], []
            obj = fix_json(json.loads(t), done, doubts)
            new = dumps_like(obj, t) if done else t
            if new is None:
                report(work.name, f, "?", "unknown JSON layout, not changed")
                continue
        rel = f.relative_to(work)
        for orig, num in done:
            report(work.name, rel, "ok", f"{orig!r} -> {num}")
        for ctx, why in doubts:
            report(work.name, rel, "doubt", f"{why}: {ctx!r}")
        if new != t and write:
            if backup:
                b = backup / work.name / rel
                b.parent.mkdir(parents=True, exist_ok=True)
                if not b.exists():
                    shutil.copy2(f, b)
            tmp = f.with_name(f.name + ".tmp")
            tmp.write_text(new, encoding="utf-8")
            os.replace(tmp, f)
        changed += new != t
    return changed


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("works", nargs="*", type=Path)
    ap.add_argument("--all", action="store_true", help="every work in data/")
    ap.add_argument("--dry-run", action="store_true", help="only report")
    ap.add_argument("--backup", type=Path, help="copy each file here before changing it")
    ap.add_argument("--report", type=Path, help="write every change and doubt here (TSV)")
    a = ap.parse_args()
    works = sorted(w for w in DATA.glob("W*") if w.is_dir()) if a.all else a.works
    if not a.dry_run and not a.backup:
        sys.exit("give --backup when writing")
    if not a.dry_run:
        refuse_foreign(*works)
    rows = []
    report = lambda *r: rows.append("\t".join(map(str, r)))  # noqa: E731
    touched = []
    for w in works:
        n = len(rows)
        if fix_work(w, not a.dry_run, a.backup, report) or any("\tok\t" in r for r in rows[n:]):
            touched.append(w.name)
    if a.report:
        a.report.write_text("".join(r + "\n" for r in rows), encoding="utf-8")
    ok = sum("\tok\t" in r for r in rows)
    doubt = sum("\tdoubt\t" in r for r in rows)
    print(f"{len(touched)} work(s), {ok} number(s) {'to convert' if a.dry_run else 'converted'}, {doubt} doubtful left as they are")
    if not a.dry_run and touched:
        (a.backup / "WERKEN.txt").write_text("".join(t + "\n" for t in touched), encoding="utf-8")


if __name__ == "__main__":
    main()
