"""Write the characters of common/tekens.tsv in what was transcribed before, as transcription/answer.py does in every
new answer (backend/docs/TEKENS.md; owner, 4-12: the long s "overal s", ligatures as plain letters, the plan "Ja,
uitvoeren"). The ct ligature that the model wrote as ƈ ć ĉ ċ č, the st ligature as š ş, the verse sign as ꝟ ȳ ŷ ɣ ṽ ṿ,
the -que sign as ʒ ș į ȝ after q, the micro sign and modifier prime in Greek, the alef symbol, ı and ɪ in numerals, and
the long s: each by the rule of the table, nothing else. The model's notes (<notes>, "notes") are not touched: they
describe the print. (Was fix_ligatures.py, for ƈ alone, 4-12.)

Files: those of fix_numerals.files_of (pages, book.xml, book.json, structure.json, toc_haiku.json, translation_*.json,
sentences_*.json, the same in ocr_layer/); a JSON file is written back in its own layout. Each file is copied to
--backup before it is changed, and the copies of a work are packed into <backup>/<work>.tar.gz. Afterwards run translation/relink.py --write on the works (the Latin of their blocks
changed: the translations stay, the links are made again; on a trial with ƈ no translation was lost) and their editions
are built again by the night's build.

    python transcription/repairs/fix_tekens.py --all                    # count, nothing written
    python transcription/repairs/fix_tekens.py --all --write --backup /data/prdl/backup_tekens_2026-12-04
    python transcription/repairs/fix_tekens.py --all --write --backup DIR --relink --until EPOCH   # the night job "tekens"
    python transcription/repairs/fix_tekens.py --rapport [--out FILE]   # every letter of book.xml the table does not know

With --relink every work is linked to its translations again (translation/relink.py WORK --write) right after it is
written, so that no work stands with new Latin and old links: a translated work takes 10 seconds to two minutes, the
library some nights. --until stops before the next work at that time (seconds since 1970) and ends 75: the night queue
keeps the job, the next night goes on; a work without anything to write is passed in a moment.
"""

import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/
from common import tekens  # noqa: E402
from common.languages import CONTROL  # noqa: E402
from common.paths import DATA, LOGS, refuse_foreign  # noqa: E402
from transcription.repairs.fix_numerals import dumps_like, files_of  # noqa: E402

NOTES = re.compile(r"(<notes\b[^>]*>.*?</notes>)", re.S)


def fix_xml(text: str) -> tuple[str, Counter]:
    """The text with the table's rules done, except inside <notes>."""
    done, parts = Counter(), NOTES.split(text)
    for k in range(0, len(parts), 2):   # the odd parts are the notes
        parts[k], d = tekens.apply(parts[k])
        done += d
    return "".join(parts), done


def fix_json(obj, done: Counter, key=None):
    if isinstance(obj, str):
        if key == "notes":
            return obj
        new, d = tekens.apply(obj)
        done.update(d)
        return new
    if isinstance(obj, list) and obj and all(isinstance(x, dict) and isinstance(x.get("text"), str) for x in obj):
        # the lines of a page: each with the start of the next one, as a rule may look over the end of a line ("Joan. 14.
        # ♆." | "23."); every rule writes one character for one, so the line is cut back to its own length
        out = []
        for k, x in enumerate(obj):
            nxt = obj[k + 1]["text"][:40] if k + 1 < len(obj) else ""
            line = tekens.apply(x["text"] + "\n" + nxt)[0][:len(x["text"])]
            done.update(a for a, b in zip(x["text"], line) if a != b)
            out.append({k2: (line if k2 == "text" else v if k2 == "notes" else fix_json(v, done, k2)) for k2, v in x.items()})
        return out
    if isinstance(obj, list):
        return [fix_json(x, done, key) for x in obj]
    if isinstance(obj, dict):
        return {k: (v if k == "notes" else fix_json(v, done, k)) for k, v in obj.items()}
    return obj


def fix_file(f: Path) -> tuple[str | None, Counter]:
    """(the new text of a file, or None if nothing changes or its JSON layout is unknown; what changed)."""
    text = f.read_text(encoding="utf-8")
    if f.suffix == ".xml":
        new, done = fix_xml(text)
    else:
        done = Counter()
        obj = fix_json(json.loads(text), done)
        new = dumps_like(obj, text) if done else text
        if new is None:
            print(f"  {f}: unknown JSON layout, not changed")
            return None, Counter()
    return (new if new != text else None), done


RELINK = Path(__file__).resolve().parents[2] / "translation" / "relink.py"


def needed(work: Path) -> bool:
    """Has the work's book.xml a character the table writes otherwise (else its other files are not read)."""
    xml = work / "book.xml"
    return not xml.is_file() or bool(tekens.apply(NOTES.sub(" ", xml.read_text(encoding="utf-8")))[1])


def relink(work: Path) -> int:
    """translation/relink.py --write for one work with a translation; its exit code (0 without one)."""
    if not any(f.stem.split("_", 1)[1] not in CONTROL for f in work.glob("translation_*.json")):
        return 0
    return subprocess.run([sys.executable, str(RELINK), work.name.split("_", 1)[0], "--write"],
                          stdout=subprocess.DEVNULL).returncode


def fix_work(work: Path, write: bool, backup: Path | None) -> tuple[Counter, int]:
    """({character: times written otherwise}, files changed) of one work."""
    done, files = Counter(), 0
    if backup and (backup / f"{work.name}.tar.gz").exists():   # its originals are kept already: never over them
        backup = None
    for f in files_of(work):
        new, d = fix_file(f)
        if new is None:
            continue
        done += d
        files += 1
        if write:
            if backup:
                b = backup / work.name / f.relative_to(work)
                b.parent.mkdir(parents=True, exist_ok=True)
                if not b.exists():
                    shutil.copy2(f, b)
            tmp = f.with_name(f.name + ".tmp")
            tmp.write_bytes(new.encode("utf-8"))   # bytes: the line endings stay as they were
            os.replace(tmp, f)
    if write and backup and (backup / work.name).is_dir():   # packed: the files of 2,000 works would take some 11 GB
        shutil.make_archive(str(backup / work.name), "gztar", root_dir=backup, base_dir=work.name)
        shutil.rmtree(backup / work.name)
    return done, files


def report(works: list) -> str:
    """Every letter of the works' book.xml (not the notes) that tekens.tsv does not know and no allowed script has, with
    times, works and three of them; then what the table would still write otherwise, and what waits to be looked at."""
    unknown, where, todo, look = Counter(), defaultdict(list), Counter(), Counter()
    looked = {c for c, _, when, _ in tekens.table() if when == "nakijken"}
    for w in works:
        xml = w / "book.xml"
        if not xml.is_file():
            continue
        text = NOTES.sub(" ", xml.read_text(encoding="utf-8"))
        for c, n in tekens.unknown(text).items():
            unknown[c] += n
            where[c].append(w.name[:6])
        todo.update(tekens.apply(text)[1])
        look.update({c: text.count(c) for c in looked if c in text})
    name = lambda c: __import__("unicodedata").name(c, "?")  # noqa: E731
    out = [f"Tekens in {len(works)} werken, {datetime.date.today()} (common/tekens.tsv, backend/docs/TEKENS.md)", "",
           f"Onbekend: {len(unknown)} tekens die de tabel niet kent" + (": een regel in tekens.tsv, of nakijken" if unknown else "")]
    out += [f"  {c}  U+{ord(c):04X}  {n:7}x  {len(where[c]):4} werken  {name(c)}  ({', '.join(where[c][:3])})"
            for c, n in unknown.most_common()]
    out += ["", f"Nog te herstellen (fix_tekens.py --write): {sum(todo.values())}"] + [f"  {c}  {n}x" for c, n in todo.most_common()]
    out += ["", f"Wacht op nakijken: {sum(look.values())}"] + [f"  {c}  {n}x" for c, n in look.most_common()]
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("works", nargs="*", type=Path)
    ap.add_argument("--all", action="store_true", help="every work in data/")
    ap.add_argument("--write", action="store_true", help="change the files (default: only count)")
    ap.add_argument("--backup", type=Path, help="copy each file here before changing it (needed with --write)")
    ap.add_argument("--relink", action="store_true", help="with --write: link each work written to its translations again")
    ap.add_argument("--until", type=float, help="stop before the next work at this time (seconds since 1970); then exit 75")
    ap.add_argument("--rapport", action="store_true", help="list the letters the table does not know (every work)")
    ap.add_argument("--out", type=Path, help="with --rapport: write it here (default: logs/tekens_<date>.txt)")
    a = ap.parse_args()
    works = sorted(w for w in DATA.glob("W*") if w.is_dir()) if a.all or a.rapport and not a.works else a.works
    if a.rapport:
        text = report(works)
        out = a.out or LOGS / f"tekens_{datetime.date.today()}.txt"
        out.write_text(text, encoding="utf-8")
        print(text.split("\n\n")[1].split("\n")[0], f"-> {out}")
        return
    if a.write and not a.backup:
        sys.exit("give --backup when writing")
    if a.write:
        refuse_foreign(*works)
    touched, total, late, failed = [], Counter(), False, []
    for w in works:
        if a.until and time.time() > a.until:
            late = True
            break
        if not needed(w):
            continue
        done, files = fix_work(w, a.write, a.backup)
        if done:
            touched.append(w.name)
            total += done
            if a.write and a.relink and relink(w):
                failed.append(w.name)
    print(f"{len(touched)} work(s), {sum(total.values())} character(s) {'written' if a.write else 'to write'} otherwise: "
          + ", ".join(f"{c} {n}" for c, n in total.most_common()))
    if a.write and touched:
        with (a.backup / "WERKEN.txt").open("a", encoding="utf-8") as f:   # a night after another: the list grows
            f.write("".join(t + "\n" for t in touched))
    if failed:
        print(f"relink failed for {len(failed)}: {' '.join(failed)}")
    if late:
        print("end time: the rest next time")
        sys.exit(75)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
