"""Pages Haiku read from show-through: a blank leaf where the print of the other side shines through in mirror
image, transcribed as if it were text (W02028 scan 4: a second, made-up title page with [?] on every line). The
prompt says such a page is type="empty"; now and then Haiku writes the mirrored letters out anyway, and the notes
say so ("appear mirrored because of show-through").

A candidate is a page that is not empty, whose notes speak of mirrored print, and of whose lines at least 40 %
carry a [?]. Haiku looks at each candidate's scan once more and answers one question: is there printed text on
this page that reads the right way round? The answers go to logs/show_through.json (asked once per page; a
second run asks only the new ones). With --apply every page answered "no" becomes <page type="empty"> with its
notes kept and a line saying why, in pages/pNNNN.xml, book.xml and book.json. The editions still need a rebuild.

Examples
  python transcription/repairs/show_through.py                      # list the candidates, ask nothing
  python transcription/repairs/show_through.py --ask                # ask Haiku (subscription, claude CLI)
  python transcription/repairs/show_through.py --apply              # mark the "no" pages empty
  python transcription/repairs/show_through.py --ask data/W02028_... # only these books
"""

import argparse
import base64
import json
import re
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/
from common import bookfile, via_claude  # noqa: E402
from common.llm import MODEL_HAIKU  # noqa: E402
from common.paths import DATA, FRONTEND, LOGS, refuse_foreign  # noqa: E402

ANSWERS = LOGS / "show_through.json"
MIRROR = re.compile(r"mirror", re.I)
SHARE = 0.4
NOTE = "Marked empty on 12 November 2026: a second look found no printed text on this page, only show-through " \
       "from the other side of the leaf; the earlier transcription was of that mirrored print."

SYSTEM = """You look at one scanned page of an early modern book and answer one question.

Is there printed text ON THIS PAGE that reads the right way round (left to right, letters not mirrored)?

Paper is thin: the print on the other side of the leaf often shines through, faint and in MIRROR IMAGE. That
show-through does not count. Library stamps, handwriting, shelfmarks, stains and a digitiser's colour bar do not
count either. A faint or worn page whose own print reads the right way round does count.

Answer with one JSON object and nothing else:
{"printed": "yes" | "no", "why": "<one short sentence>"}"""


def candidates(books: list[Path]):
    """(book folder, page number, lines, lines with [?]) for every suspect page."""
    for d in books:
        for f in sorted((d / "pages").glob("p[0-9]*.xml")):
            if f.name.endswith(".para.xml"):
                continue
            s = f.read_text(encoding="utf-8")
            if 'type="empty"' in s or 'type="missing"' in s:
                continue
            notes = re.search(r"<notes>(.*?)</notes>", s, re.S)
            lines = re.findall(r"<l\b[^>]*>(.*?)</l>", s, re.S)
            unsure = sum("[?]" in x for x in lines)
            if notes and MIRROR.search(notes.group(1)) and lines and unsure / len(lines) >= SHARE:
                yield d, int(f.stem[1:]), len(lines), unsure


def ask_one(d: Path, n: int) -> dict:
    import pymupdf
    src = ET.parse(d / "book.xml").getroot().get("source")
    with pymupdf.open(FRONTEND / "pdfs" / src) as doc:
        page = doc[n - 1]
        zoom = min(200 / 72, 1600 / max(page.rect.width, page.rect.height))
        img = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).tobytes("jpeg", jpg_quality=85)
    content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                            "data": base64.b64encode(img).decode()}},
               {"type": "text", "text": "Is there printed text on this page that reads the right way round?"}]
    msg = via_claude.ask(SYSTEM, content, MODEL_HAIKU, timeout=300)
    text = msg.content[0].text
    m = re.search(r"\{.*\}", text, re.S)
    got = json.loads(m.group(0)) if m else {}
    printed = str(got.get("printed", "")).lower()
    return {"printed": printed if printed in ("yes", "no") else "?", "why": got.get("why") or text[:200],
            "model": msg.model}


def mark_empty(d: Path, n: int):
    """Page n of book d becomes an empty page: its notes stay, with NOTE before them."""
    tag = f"p{n:04d}"
    f = d / "pages" / f"{tag}.xml"
    old = ET.fromstring(f.read_text(encoding="utf-8"))
    notes = (old.findtext("notes") or "").strip()
    new = ET.Element("page", type="empty")
    ET.SubElement(new, "notes").text = f"{NOTE} {notes}".strip()
    ET.indent(new)
    f.write_text(ET.tostring(new, encoding="unicode") + "\n", encoding="utf-8")
    (d / "pages" / f"{tag}.para.xml").unlink(missing_ok=True)
    book = ET.parse(d / "book.xml").getroot()
    for i, pg in enumerate(book):
        if pg.tag == "page" and pg.get("n") == str(n):
            repl = ET.Element("page", type="empty", n=str(n))
            if pg.get("model"):
                repl.set("model", pg.get("model"))
            ET.SubElement(repl, "notes").text = new.findtext("notes")
            book[i] = repl
            break
    else:
        raise SystemExit(f"{d.name}: page {n} not in book.xml")
    ET.indent(book)
    bookfile.write(book, d)
    retire(d, n)


def retire(d: Path, n: int):
    """The translated units that lie wholly on page n go to `retired` (AFSPRAAK.md: out of the reader, kept).
    Not relink.py: that would also carry out every other change waiting in the book. A unit that runs on from or
    into another page stays, and is named."""
    for f in sorted(d.glob("translation_*.json")):
        if f.stem == "translation_oc":
            continue
        tr = json.loads(f.read_text(encoding="utf-8"))
        on = lambda u: {line[0] for line in u.get("lines") or [u["start"], u["end"]]}
        gone = [u for u in tr["units"] if on(u) == {n}]
        for u in tr["units"]:
            if n in on(u) and on(u) != {n}:
                print(f"  {d.name[:30]} {f.stem}: unit {u['id']} runs over page {n}, kept")
        if gone:
            tr["units"] = [u for u in tr["units"] if u not in gone]
            tr.setdefault("retired", []).extend(gone)
            tmp = f.with_suffix(".tmp")   # compact, as translation/blocks.py writes it
            tmp.write_text(json.dumps(tr, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            tmp.replace(f)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("books", nargs="*", type=Path, help="book folders (default: every book in data/)")
    ap.add_argument("--ask", action="store_true", help="ask Haiku about the candidates not yet asked")
    ap.add_argument("--apply", action="store_true", help='mark the pages answered "no" empty')
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    books = args.books or sorted(p.parent for p in DATA.glob("W*/book.xml"))
    found = list(candidates(books))
    print(f"{len(found)} candidate page(s) in {len({d for d, *_ in found})} book(s)")
    answers = json.loads(ANSWERS.read_text(encoding="utf-8")) if ANSWERS.exists() else {}
    key = lambda d, n: f"{d.name}/{n}"

    if args.ask:
        todo = [(d, n) for d, n, *_ in found if answers.get(key(d, n), {}).get("printed") not in ("yes", "no")]
        print(f"asking Haiku about {len(todo)} page(s)")
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futs = {pool.submit(ask_one, d, n): (d, n) for d, n in todo}
            for k, fut in enumerate(as_completed(futs), 1):
                d, n = futs[fut]
                try:
                    answers[key(d, n)] = fut.result()
                except via_claude.UsageLimit as e:
                    print(f"stopped: {e}")
                    break
                except Exception as e:  # noqa: BLE001 - one page failing is no reason to stop
                    answers[key(d, n)] = {"printed": "?", "why": f"error: {e}"}
                a = answers[key(d, n)]
                print(f"[{k}/{len(todo)}] {d.name[:40]} p{n}: {a['printed']}  {a['why'][:90]}", flush=True)
                ANSWERS.write_text(json.dumps(answers, ensure_ascii=False, indent=1), encoding="utf-8")

    for d, n, lines, unsure in found:
        a = answers.get(key(d, n))
        print(f"{d.name[:48]:48} p{n:<5} {unsure:>2}/{lines:<3} {a['printed'] if a else '-'}")

    if args.apply:
        no = [(d, n) for d, n, *_ in found if answers.get(key(d, n), {}).get("printed") == "no"]
        refuse_foreign(*{d for d, _ in no})
        for d, n in no:
            mark_empty(d, n)
        print(f"marked {len(no)} page(s) empty in {len({d for d, _ in no})} book(s)")


if __name__ == "__main__":
    main()
