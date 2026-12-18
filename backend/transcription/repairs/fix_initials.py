"""The first letter of a section missed by the model: Haiku looks at the scan (owner, 25-11: "Markeer als fout; bekijk
dat ene woord met sonnet met promt om dit te fixen en verwerk in pijplijn"; after a trial of both, "Ja, Haiku").
transcription/initials.py finds the words (no word, but one letter before them makes one) and marks them; here each is
shown to Haiku, the start of the section
cut from the scan with its initial (prompts/initial_check.txt), and what it reads, sure, is kept in initials.json and
put in book.xml and book.json: "Abulam nuper" becomes "Tabulam nuper", and the page's warning initial_missing becomes
initial_restored, which the reader does not show. A reading of the word as it is takes the mark away. A word Haiku is
not sure of, or reads as something else, stays marked ("controleren") and is asked again at the next run.

Haiku, as everything that reads a scan (CLAUDE.md): on 17 words checked by eye it read as well as Sonnet, at $0.0001
a word against $0.002 (25-11, testset/work/initialen). About $1 for all works over the API. Only book.xml and book.json change, as in fix_catchwords.py; a merge from pages/
does the same again through initials.json.

  python transcription/repairs/fix_initials.py <work> [<work> ...] [--via api|claude] [--show]
  python transcription/repairs/fix_initials.py --all --dry-run         # only mark and count: no model, nothing written
  python transcription/repairs/fix_initials.py --all --list FILE       # the works changed, one a line
  python transcription/repairs/fix_initials.py <work> --save-crops DIR # the pictures sent, to look at

Without --ask-limit every word still open is asked; --ask-limit N stops after N words (a trial).
"""

import argparse
import base64
import json
import os
import re
import sys
import threading
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/: common/ and the other stages
from common import llm  # noqa: E402
from common.bookfile import write  # noqa: E402
from common.bookfile import letters  # noqa: E402
from common.paths import DATA, PDF_DIR, PROMPTS, TESSDATA, refuse_foreign  # noqa: E402
from transcription import initials  # noqa: E402
from transcription.merge import latin_word  # noqa: E402

MODEL = llm.MODEL_HAIKU    # never another model (CLAUDE.md; the owner, 25-11: "Ja, Haiku")
CROP_PX = 1200
TRIES = 2         # a word the model was not sure of twice is not asked again: it stays marked
PAGE_PX = 1800


def crop(folder: Path, root: ET.Element, scan: int, n: str, wide: bool = False) -> tuple[bytes, bool] | None:
    """The start of the section on the scan: the line and the three after it, with room to the left and above for an
    initial. The line's place from pdf_boxes.json (boxes in ten-thousandths of the page); where it has none (no file,
    or the line not paired with the PDF's text layer: 2,570 of the 3,280 words left open on 25-11), from the page read
    with Tesseract (located); where Tesseract cannot find it either (a scan it reads as rubbish), the whole page.
    wide: a second look, where the model was not sure of the first: more room to the left and above, and seven
    lines. (jpeg, whole page?) or None without a PDF."""
    import pymupdf
    pdf, cache = PDF_DIR / f"{folder.name}.pdf", folder / "pdf_boxes.json"
    if not pdf.is_file():
        return None
    rows = (json.loads(cache.read_text(encoding="utf-8")).get("boxes", {}).get(str(scan)) or []) if cache.is_file() else []
    page = next((p for p in root.iter("page") if p.get("n") == str(scan)), None)
    if page is None:
        return None
    lines = list(page.iterfind("main_text/l"))
    ns = [l.get("n") or str(i + 1) for i, l in enumerate(lines)]
    if n not in ns:
        return None
    i = ns.index(n)
    near = []
    for b in rows[i:i + (7 if wide else 4)]:
        if b:
            near += b if isinstance(b[0], list) else [b]
    with pymupdf.open(pdf) as doc:
        if scan > doc.page_count:
            return None
        p = doc[scan - 1]
        W, H = p.rect.width, p.rect.height
        if near:
            x0, y0 = min(b[0] for b in near) / 1e4 * W, min(b[1] for b in near) / 1e4 * H
            x1, y1 = max(b[2] for b in near) / 1e4 * W, max(b[3] for b in near) / 1e4 * H
        else:
            got = located(p, ["".join(l.itertext()) for l in lines[i:i + 4]])
            if got is None:   # the whole page: the model finds the section by its words (ask: "page")
                zoom = min(3.0, PAGE_PX / max(H, W, 1))
                return p.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csGRAY).tobytes(
                    "jpeg", jpg_quality=80), True
            x0, y0, x1, y1 = got
        left, up = (0.25, 0.08) if wide else (0.12, 0.04)
        clip = pymupdf.Rect(max(0, x0 - left * W), max(0, y0 - up * H), min(W, x1 + 0.02 * W), min(H, y1 + 0.02 * H))
        zoom = min(4.0, CROP_PX / max(clip.width, 1))
        return p.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=clip, colorspace=pymupdf.csGRAY).tobytes(
            "jpeg", jpg_quality=85), False


_TESS = threading.Lock()   # Tesseract (Leptonica) refuses two threads at once


def ocr_words(page) -> list:
    """The page's words as Tesseract reads them (PyMuPDF, Latin, TESSDATA): (x0, y0, x1, y1, word, block, line, n)."""
    with _TESS:
        tp = page.get_textpage_ocr(language="lat", dpi=200, full=True, tessdata=str(TESSDATA))
        return page.get_text("words", textpage=tp)


def located(page, texts: list) -> tuple | None:
    """Where the transcribed lines texts (the first is the line with the word) stand on the page read by Tesseract:
    the OCR line that best matches the first line, by the letters of its words (the initial left out, so a word
    without its first letter still matches), and the OCR lines below it, as many as texts. (x0, y0, x1, y1) in
    points or None when no OCR line shares at least half its letters with the first line."""
    from difflib import SequenceMatcher
    ws = ocr_words(page)
    rows = {}
    for w in ws:
        rows.setdefault((w[5], w[6]), []).append(w)
    lines = sorted(rows.values(), key=lambda r: min(w[1] for w in r))
    if not lines or not texts:
        return None
    want = letters(texts[0])[1:41]   # the start only: a line of a work without a text layer is a whole paragraph
    if len(want) < 6:
        return None
    flat = [letters(" ".join(w[4] for w in sorted(r, key=lambda w: w[0]))) for r in lines]
    best, at = 0.0, None
    for k in range(len(lines)):
        got = (flat[k] + (flat[k + 1] if k + 1 < len(flat) else ""))[:len(want) + 3]
        sc = SequenceMatcher(None, want, got, autojunk=False).ratio()
        if sc > best:
            best, at = sc, k
    if at is None or best < 0.5:
        return None
    take = lines[at:at + len(texts)]
    first = lines[at]
    h = max(w[3] for w in first) - min(w[1] for w in first)
    take = [r for r in take if min(w[1] for w in r) < min(w[1] for w in first) + h * 1.6 * len(texts)]
    x0 = min(w[0] for r in take for w in r)
    x1 = max(w[2] for r in take for w in r)
    return x0, min(w[1] for r in take for w in r), x1, max(w[3] for r in take for w in r)


def line_text(root: ET.Element, scan: int, n: str) -> str:
    page = next((p for p in root.iter("page") if p.get("n") == str(scan)), None)
    for i, l in enumerate(page.iterfind("main_text/l") if page is not None else []):
        if (l.get("n") or str(i + 1)) == n:
            return " ".join("".join(l.itertext()).split())
    return ""


def ask(item: dict, via: str, client) -> dict:
    """Haiku's answer {"word", "initial", "sure"} for one word, {} when it cannot be read."""
    system = (PROMPTS / "initial_check.txt").read_text(encoding="utf-8")
    content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                            "data": base64.b64encode(item["jpeg"]).decode()}},
               {"type": "text", "text": (f'This is the whole page: find on it the section that begins with the words '
                                         f'of this line, and read its first word there.\n' if item.get("page") else "")
                                        + f'The transcription of the first line: "{item["line"][:160]}"\n'
                                        f'Its first word: "{item["word"]}".\n'
                                        + (f'A second look: the first reading was not sure, or made no word. With one '
                                           f'letter in front the word is one of: {", ".join(item["cands"])}. Read the '
                                           f'initial by its shape; when it is none of these letters, or there is none, '
                                           f'say so.\n' if item.get("tries") else "")
                                        + 'JSON only.'}]
    if via == "claude":
        from common.via_claude import ask as cli_ask
        msg = cli_ask(system, content, MODEL)
    else:
        msg = client.messages.create(model=MODEL, max_tokens=1024, system=system,
                                     messages=[{"role": "user", "content": content}])
    text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")   # a thinking block comes first
    m = re.search(r"\{.*\}", text, re.S)
    try:
        got = json.loads(m.group()) if m else {}
    except json.JSONDecodeError:
        got = {}
    got["cost"] = llm.cost_of(MODEL, msg.usage, False) if via != "claude" else 0
    return got


def client_():
    from common.env import saved_env
    saved_env("ANTHROPIC_API_KEY")
    return llm.client(saved_env("ANTHROPIC_WORKSPACE_ID") or None, max_retries=5)


def work(name: str, args, client, budget: list) -> tuple[int, int, int]:
    """(words still open, words decided now, changed?) for one work."""
    folder = DATA / name
    try:
        root = ET.parse(folder / "book.xml").getroot()
    except (ET.ParseError, OSError):
        return 0, 0, 0
    before = ET.tostring(root)
    decided = initials.load(folder)
    todo = initials.mark(root, known=latin_word, decided=decided)
    new = asked = 0
    if todo and not args.dry_run and budget[0] > 0:
        items = []
        for scan, n, word, cands in todo[:budget[0]]:
            tries = (decided.get(f"{scan}:{n}") or {}).get("tries", 0) \
                if (decided.get(f"{scan}:{n}") or {}).get("word") == word else 0
            if tries >= TRIES:
                continue
            got = crop(folder, root, scan, n, wide=tries > 0)
            if got is None:
                continue
            jpeg, whole = got
            items.append({"scan": scan, "n": n, "word": word, "cands": cands, "jpeg": jpeg, "page": whole, "tries": tries,
                          "line": line_text(root, scan, n)})
            if args.save_crops:
                args.save_crops.mkdir(parents=True, exist_ok=True)
                (args.save_crops / f"{name[:6]}_{scan}_{n}.jpg").write_bytes(jpeg)
        budget[0] -= len(items)

        def one(it):
            try:
                return it, ask(it, args.via, client)
            except Exception as e:   # noqa: BLE001 - one word lost, asked again at the next run
                print(f"  {name[:6]} scan {it['scan']}: {type(e).__name__}: {str(e)[:160]}", flush=True)
                return it, {}
        with ThreadPoolExecutor(args.workers) as ex:
            for it, got in ex.map(one, items):
                budget[1] += got.pop("cost", 0)
                read = initials.verdict(it["word"], got, it["cands"])
                if args.show:
                    print(f"  {name[:6]} scan {it['scan']} line {it['n']}: {it['word']} -> {got.get('word')!r}"
                          f"{'' if got.get('sure') else ' (not sure)'}{' kept' if read else ''}", flush=True)
                if read:
                    decided[f"{it['scan']}:{it['n']}"] = {"word": it["word"], "read": read, "model": MODEL}
                    new += 1
                elif got:   # an answer, not sure or no fit: a wider look next time, then no more
                    decided[f"{it['scan']}:{it['n']}"] = {"word": it["word"], "read": None, "model": MODEL,
                                                          "tries": it["tries"] + 1}
                    asked += 1
        if new or asked:
            initials.save(folder, decided)
            todo = initials.mark(root, known=latin_word, decided=decided)
    changed = ET.tostring(root) != before
    if changed and not args.dry_run:
        tmp = folder / ".fix_initials"
        tmp.mkdir(exist_ok=True)
        write(root, tmp)   # written beside, then put in place: a build reading it sees the old file or the new one
        os.replace(tmp / "book.xml", folder / "book.xml")
        os.replace(tmp / "book.json", folder / "book.json")
        tmp.rmdir()
    return len(todo), new, int(changed)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("works", nargs="*", help="folder names in data/ (or their first six characters)")
    ap.add_argument("--all", action="store_true", help="every work with a book.xml")
    ap.add_argument("--dry-run", action="store_true", help="mark and count only: no model, nothing written")
    ap.add_argument("--via", choices=("api", "claude"), default="api", help="the API (credit) or the subscription")
    ap.add_argument("--ask-limit", type=int, default=10 ** 9, help="ask at most this many words")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--show", action="store_true", help="print every word and its reading")
    ap.add_argument("--save-crops", type=Path, help="keep the pictures sent here")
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
    client = client_() if not args.dry_run and args.via == "api" else None
    budget = [args.ask_limit, 0.0]
    opened = decided = 0
    changed = []
    for name in names:
        o, d, c = work(name, args, client, budget)
        opened, decided = opened + o, decided + d
        if c:
            changed.append(name)
        if o or d:
            print(f"{name[:6]}\t{o} open\t{d} read", flush=True)
    if args.list:
        args.list.write_text("".join(f"{n}\n" for n in changed), encoding="utf-8")
    print(f"{len(names)} works, {len(changed)} changed, {decided} words read by {MODEL}, {opened} still marked"
          + (f", ${budget[1]:.3f}" if budget[1] else "") + (" (dry run)" if args.dry_run else ""))


if __name__ == "__main__":
    main()
