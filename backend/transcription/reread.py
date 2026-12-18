"""Pages whose transcription left printed text out, read again with today's prompt, and kept only where the new reading
is the better one (owner, 30-11: "kijk naar ... kopjes, inhoudsopgave, ... dubbele tekst, missende tekst, stel een
verbeterplan op ... agent in de loop ... Voer eerst een test uit, als goed, past permanent toe").

Going through Calvin's works beside the Opera Calvini (testset/work/oc_audit) the largest fault that no rule mends was
text the model did not write: W01184 scan 254 has the heading "CAPVT XXIX." and Genesis 29:1-13 in <notes>, not in the
text, so the chapter is missing from the text and from the contents; W01216 scan 423 says in <notes> that the heading
"CAPVT VNDECIMVM" and Exodus 11:1-3 "are omitted"; W01184 scan 921 lost the italic lemma "Obtulit itaque primo die."
before its comment. These pages were read with older prompts; read again with today's (prompts/
early_modern_latin_paragraphs.txt: "<notes> holds your remarks only, never printed text") all three came back whole.

Which pages (select(), no call):
  omitted        <notes> says printed text of the page was left out ("are omitted", "not fully transcribed",
                 "partial transcription"), not page furniture, handwriting, show-through or the digitiser's sheet
  text_in_notes  <notes> holds the page's text: 20 words or more of Latin in <p>/<l>/<head> markup
  margin_in_notes <notes> holds printed margin notes (<note side=...>), which belong in <marginalia>
  listed        a page named in --pages-from (work, scan, and the text that is missing; tab-separated): text another
                witness says is missing (for Calvin: the Opera's words that the old print's own OCR layer has on that
                scan, and ours lacks: opera_calvini/compare.py, class ontbreekt)

Each page is read again by transcribe.py (Haiku, CLAUDE.md) into REREAD/<work>/ (common/paths.py), the book left alone. The new page
is kept (judge()) only when it is not shorter than the old one by more than a line, it agrees with the scan's own OCR
layer no worse (the share of the OCR's words it has), and its text is better: more words, no more text left out or put
in <notes>, or (listed) the text that was missing now in it (Greek or Hebrew gained is no reason by itself: W01185,
30-11, the Latin came back worse). Where only its margin notes are
better, or its italics (the same words, in italics where the old text has them in roman: ten at least), those go on the
old page and the old text stays: a text read again has slips of its own (30-11, a trial of 60 pages beside the Opera). A kept page replaces the old one in book.xml (with a warning reread), and in
pages/ (pNNNN.xml and pNNNN.para.xml), so that a merge keeps it; the old files go to <work>/before_reread/ (once).
book.xml is not merged again from the pages (see repairs/fix_breaks.py: in some works they differ, and repairs made
since live in book.xml alone). The edition of a changed work is out of date by its book.xml and is built again; the
new text has no translation until the next translation run.

  python transcription/reread.py select <work> [<work> ...] [--all] [--pages-from FILE]       which pages, and why
  python transcription/reread.py run <work> [...] [--via claude] [--limit N] [--dry-run] [--log FILE]
  python transcription/reread.py undo <work> --scans 34,225 --why "..." [--log FILE]     the pages as they were before
"""

import argparse
import copy
import json
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # backend/: common/ and the other stages
from common.bookfile import write  # noqa: E402
from common.paths import DATA, PDF_DIR, REREAD, refuse_foreign  # noqa: E402
from common.text import opera_words, spelling_key  # noqa: E402

# what the model says when it left printed text out
SAY = re.compile(r"(?i)(not (fully|completely|wholly) transcribed|only (partly|partially) transcribed|transcribed only in part|"
                 r"partial(ly)? transcri|(is|are|was|were|been|remains?) (left )?(omitted|untranscribed|not transcribed)|"
                 r"summari[sz]ed|abbreviated here|not reproduced|(omitted|skipped|left out) (here|from (the|this) "
                 r"(transcription|main text|paragraphs))|not included (here|in the transcription))")
# ... and what it rightly leaves out: not printed on this page, or not the book's text
NOT = re.compile(r"(?i)(running head|page number|signature|catchword|handwrit|manuscript|pencil|ink note|stamp|shelf|library|"
                 r"show-?through|mirror|bleed|neighbou?ring page|opposite page|facing page|digiti[sz]|cover sheet|logo|barcode|"
                 r"ruler|colou?r chart|bookplate|ex libris|later hand|reader'?s|owner|binding|blank|ornament|woodcut|engraving|"
                 r"printer'?s device|fleuron)")
ENGLISH = set("the of and is in a not on are this page text which be as at it from by with that or line lines printed scan "
              "transcribed".split())
BLOCK = re.compile(r"<(p|l|head)\b[^>]*>(.*?)</\1>", re.S)
NOTE = re.compile(r"<note\b[^>]*>(.*?)</note>", re.S)
TAGS = re.compile(r"<[^>]+>")
GREEK_HEBREW = re.compile(r"[\u0370-\u03FF\u1F00-\u1FFF\u0590-\u05FF]")   # opera_words leaves these out: counted apart


def notes_of(pg: ET.Element) -> str:
    n = pg.find("notes")
    return " ".join("".join(n.itertext()).split()) if n is not None else ""


def omitted(pg: ET.Element) -> list:
    """The sentences of <notes> that say printed text was left out."""
    return [s for s in re.split(r"(?<=[.;])\s+", notes_of(pg)) if SAY.search(s) and not NOT.search(s)]


def text_in_notes(pg: ET.Element) -> int:
    """Words of Latin in <p>/<l>/<head> markup inside <notes> (the page's text put there)."""
    n = 0
    for _, b in BLOCK.findall(notes_of(pg)):
        ws = TAGS.sub(" ", b).split()
        if ws and sum(w.lower().strip(".,;:") in ENGLISH for w in ws) < 0.08 * len(ws):
            n += len(ws)
    return n


def margin_in_notes(pg: ET.Element) -> int:
    return len(NOTE.findall(notes_of(pg)))


def main_text(pg: ET.Element) -> str:
    return " ".join("".join(l.itertext()) for l in pg.iterfind("main_text/l"))


def main_words(pg: ET.Element) -> list:
    return opera_words(main_text(pg))


def greek_hebrew(pg: ET.Element) -> int:
    """Letters of Greek and Hebrew in the main text (W01185: the Hebrew of the Psalms beside the Latin, "not transcribed")."""
    return len(GREEK_HEBREW.findall(main_text(pg)))


def reasons(pg: ET.Element) -> list:
    out = []
    if omitted(pg):
        out.append("omitted")
    if text_in_notes(pg) >= 20:
        out.append("text_in_notes")
    if margin_in_notes(pg):
        out.append("margin_in_notes")
    return out


def select(work: Path, listed: set = frozenset(), skip: set = frozenset()) -> dict:
    """{scan: [reasons]} of one work; not a page read again before (its warning reread, or in skip: judged no better)."""
    try:
        raw = (work / "book.xml").read_text(encoding="utf-8")
        if not listed and not SAY.search(raw) and not re.search(r"&lt;(note|p|l|head)\b", raw):
            return {}   # nothing to look for: not parsed (all works are 2.9 GB, the night job looks at them all)
        root = ET.fromstring(raw)
    except (ET.ParseError, OSError, UnicodeDecodeError):
        return {}
    out = {}
    for pg in root.iter("page"):
        if (pg.get("type") or "text") not in ("text", "contents"):
            continue
        n = int(pg.get("n"))
        if pg.find("warning[@type='reread']") is not None or n in skip:
            continue   # read again before: kept then, or judged no better (the log)
        r = reasons(pg) + (["listed"] if n in listed else [])
        if r:
            out[n] = r
    return out


# ---------------------------------------------------------------- the judge

def ocr_words(work: Path) -> dict:
    """{scan: Counter of the keys of the OCR layer's words of 4 letters or more}: the scan's own reading, a witness."""
    f = work / "ocr_layer" / "book.json"
    if not f.is_file():
        return {}
    out = {}
    for p in json.loads(f.read_text(encoding="utf-8"))["pages"]:
        out[p["n"]] = Counter(spelling_key(w) for l in p.get("lines", []) for w in opera_words(l.get("text", "")) if len(w) >= 4)
    return out


def coverage(words: list, ocr: Counter) -> float | None:
    """The share of the OCR layer's words that the transcription has (as many times as the OCR has them)."""
    if not ocr or sum(ocr.values()) < 30:
        return None
    have = Counter(spelling_key(w) for w in words if len(w) >= 4)
    return sum(min(n, have[k]) for k, n in ocr.items()) / sum(ocr.values())


def has(words: list, run: str) -> float:
    """The share of a run's words (of 3 letters or more) that a page's words have in the same order."""
    want = [spelling_key(w) for w in opera_words(run) if len(w) >= 3]
    page = [spelling_key(w) for w in words]
    if not want:
        return 0.0
    return sum(b.size for b in SequenceMatcher(None, want, page, autojunk=False).get_matching_blocks()) / len(want)


def judge(old: ET.Element, new: ET.Element, ocr: Counter | None, why: list, runs: list = ()) -> tuple[bool, str]:
    """Is the new reading of a page the better one? (keep, why) runs: text another witness says the page lacks."""
    if new is None or (new.get("type") or "text") == "missing" or new.find("main_text") is None:
        return False, "no new reading"
    ow, nw = main_words(old), main_words(new)
    lines = max(1, len(old.findall("main_text/l")))
    line = len(ow) / lines   # words of a printed line, about
    if len(nw) < len(ow) - max(line, 3):
        return False, f"shorter: {len(ow)} -> {len(nw)} words"
    co, cn = coverage(ow, ocr), coverage(nw, ocr)
    if co is not None and cn < co - 0.02:
        return False, f"agrees less with the OCR layer: {co:.2f} -> {cn:.2f}"
    gain = len(nw) - len(ow)
    better = []
    if gain >= max(5, 0.03 * len(ow)):
        better.append(f"+{gain} words")
    if text_in_notes(old) >= 20 and text_in_notes(new) < 20:
        better.append("text out of the notes")
    if co is not None and cn > co + 0.03:
        better.append(f"OCR {co:.2f} -> {cn:.2f}")
    found = [r for r in runs if has(ow, r) < 0.6 and has(nw, r) >= 0.8]
    if found:
        better.append(f"{len(found)} of {len(runs)} missing passages now in it")
    ocr = f" (OCR {co:.2f} -> {cn:.2f})" if co is not None and not any("OCR" in b for b in better) else ""
    if better:
        # Greek or Hebrew gained is no reason by itself: W01185, the Hebrew of the Psalms beside the Latin, "not
        # transcribed"; read again, 69 pages had it, and beside the Opera the Latin of 47 of them came back worse (30-11:
        # 615 words, scan 265 alone 227), which nothing but the Opera tells. With a gain of its own it comes along
        og, ng = greek_hebrew(old), greek_hebrew(new)
        if ng >= og + 40:
            better.append(f"+{ng - og} letters of Greek or Hebrew")
        # that its notes no longer say something was left out tells little by itself: a page with a word or a line
        # more and nothing else agreed worse with the Opera as often as better (30-11, W01206 scans 33, 40, 690)
        quiet = " (nothing said to be left out)" if omitted(old) and not omitted(new) else ""
        return "page", ", ".join(better) + quiet + ocr
    # better only in its marks: its margin notes and its italics, put on the old text. Read again, the text has slips of
    # its own, as many as it had (beside the Opera, 30-11: of 60 pages read again, the words agreed better in 35, worse
    # in 21), but the italics come back: 1,315 words in italics on those pages, 2,393 read again (the Bible text set in
    # italics, which the check on the scans found set in roman for 8% of the words)
    om, nm = len(old.findall("marginalia/note")), len(new.findall("marginalia/note"))
    marks = []
    if nm >= om + 2 or (margin_in_notes(old) and not margin_in_notes(new) and nm > om):
        marks.append(f"+{nm - om} margin notes")
    it = italics_of(old, new)[1]
    if it >= ITALICS:
        marks.append(f"+{it} words in italics")
    if marks:
        return "marks", ", ".join(marks) + ", the text as it was"
    return False, f"not better ({'; '.join(why)}): {len(ow)} -> {len(nw)} words"


# ---------------------------------------------------------------- reading again, and keeping the better page

def read_again(work: Path, scans: list, via: str, workers: int) -> Path:
    """transcribe.py on these scans into REREAD/<work>/ (common/paths.py; the book left alone); returns that folder.
    What an earlier run left there goes first: only this reading is judged."""
    side = REREAD / work.name
    if side.exists():
        shutil.rmtree(side)
    REREAD.mkdir(parents=True, exist_ok=True)
    pdf = PDF_DIR / f"{work.name}.pdf"
    cmd = [sys.executable, str(Path(__file__).with_name("transcribe.py")), str(pdf), "--pages", ",".join(map(str, scans)),
           "--force", "--out", str(REREAD), "--via", via, "--workers", str(workers)]
    subprocess.run(cmd, check=False)
    return side


ITALICS = 10   # words the new reading has in italics, the same words the old has in roman: a page's worth taking


def words_of(pg: ET.Element) -> list:
    """[(line, its words, italic per word)] of the main text; a line with markup but <i> (<bl>, a note) as None: left."""
    out = []
    for l in pg.iterfind("main_text/l"):
        if any(c.tag != "i" or len(c) for c in l):
            out.append((l, None, None))
            continue
        ws, it = [], []
        for text, flag in [(l.text or "", False)] + [x for c in l for x in ((c.text or "", True), (c.tail or "", False))]:
            for w in text.split():
                ws.append(w)
                it.append(flag)
        out.append((l, ws, it))
    return out


def word_key(w: str) -> str:
    k = "".join(spelling_key(x) for x in opera_words(w))
    return k or w


def italics_of(old: ET.Element, new: ET.Element, apply: bool = False) -> tuple:
    """The words that the new reading has in italics and the old in roman, the same words (matched in order on their
    spelling keys): (lines changed, how many words). apply: set them in italics in old (its lines written again)."""
    if new is None or old is None:
        return set(), 0
    ow, nw = words_of(old), words_of(new)
    flat_o = [(li, k) for li, (_, ws, _) in enumerate(ow) if ws for k in range(len(ws))]
    flat_n = [(li, k) for li, (_, ws, _) in enumerate(nw) if ws for k in range(len(ws))]
    ko = [word_key(ow[li][1][k]) for li, k in flat_o]
    kn = [word_key(nw[li][1][k]) for li, k in flat_n]
    change = []
    for op, a1, a2, b1, b2 in SequenceMatcher(None, ko, kn, autojunk=False).get_opcodes():
        # the same words, and a word read otherwise in the same place ("Fiat lex" for "Fiat lux" in an italic verse)
        if op == "equal" or (op == "replace" and a2 - a1 == b2 - b1):
            for d in range(a2 - a1):
                (lo, wo), (ln, wn) = flat_o[a1 + d], flat_n[b1 + d]
                if nw[ln][2][wn] and not ow[lo][2][wo]:
                    change.append((lo, wo))
    if apply and len(change) >= ITALICS:
        for lo, wo in change:
            ow[lo][2][wo] = True
        for lo in {lo for lo, _ in change}:
            l, ws, it = ow[lo]
            for c in list(l):
                l.remove(c)
            runs = []   # [italic, words]
            for w, f in zip(ws, it):
                if runs and runs[-1][0] == f:
                    runs[-1][1].append(w)
                else:
                    runs.append([f, [w]])
            l.text, last = "", None
            for k, (f, run) in enumerate(runs):
                text = " ".join(run) + (" " if k < len(runs) - 1 else "")
                if f:
                    last = ET.SubElement(l, "i")
                    last.text = " ".join(run)
                    if k < len(runs) - 1:
                        last.tail = " "
                elif last is None:
                    l.text = text
                else:
                    last.tail = " " + text
    return {lo for lo, _ in change}, len(change)


def margin_of(old: ET.Element, new: ET.Element) -> ET.Element:
    """The old page with the new reading's marks: its margin notes, where it has more, their lines put on the old page's
    lines in proportion; and its italics, on the same words of the old text (italics_of)."""
    page = copy.deepcopy(old)
    italics_of(page, new, apply=True)
    if len(new.findall("marginalia/note")) <= len(old.findall("marginalia/note")):
        return page
    for m in page.findall("marginalia"):
        page.remove(m)
    marg = copy.deepcopy(new.find("marginalia"))
    no, nn = max(1, len(old.findall("main_text/l"))), max(1, len(new.findall("main_text/l")))
    for nt in marg.iter("note"):
        for k in ("line_from", "line_to"):
            if (nt.get(k) or "").isdigit():
                nt.set(k, str(min(no, max(1, round(int(nt.get(k)) * no / nn)))))
    at = list(page).index(page.find("main_text")) + 1 if page.find("main_text") is not None else len(page)
    page.insert(at, marg)
    return page


def keep(work: Path, root: ET.Element, scan: int, new_pg: ET.Element, new_dir: Path, why: str, mode: str = "page"):
    """The new page (mode page) or the old one with the new reading's margin notes and italics (mode marks) in place of
    the old one: in book.xml (root) and in pages/, the old files kept in before_reread/ (once)."""
    back = work / "before_reread"
    back.mkdir(exist_ok=True)
    for name in (f"p{scan:04d}.xml", f"p{scan:04d}.para.xml"):
        src = work / "pages" / name
        if src.is_file() and not (back / name).exists():
            shutil.copy2(src, back / name)
    for i, pg in enumerate(list(root)):
        if pg.tag == "page" and int(pg.get("n")) == scan:
            page = copy.deepcopy(new_pg) if mode == "page" else margin_of(pg, new_pg)
            w = ET.Element("warning", type="reread")
            w.text = f"read again with the current prompt (transcription/reread.py): {why}"
            page.insert(0, w)
            root.remove(pg)
            root.insert(i, page)
            if mode == "marks":   # the page as the book has it, with its new marks: a merge keeps them
                (work / "pages" / f"p{scan:04d}.xml").write_text(ET.tostring(page, encoding="unicode"), encoding="utf-8")
            break
    if mode == "page":
        for name in (f"p{scan:04d}.xml", f"p{scan:04d}.para.xml"):
            new = new_dir / "pages" / name
            if new.is_file():
                shutil.copy2(new, work / "pages" / name)


CHUNK = 40   # pages read again at a time: a deadline is looked at between them (W01185 alone has 368)


def run(work: Path, sel: dict, via: str, workers: int, dry: bool, log, runs: dict = None, until: float = 0) -> Counter:
    """Read the selected pages again, CHUNK at a time, until the deadline (epoch seconds; 0: none)."""
    count = Counter()
    scans = sorted(sel)
    for i in range(0, len(scans), CHUNK):
        if until and time.time() >= until:
            count["not yet"] += len(scans) - i
            break
        count.update(run_chunk(work, {n: sel[n] for n in scans[i:i + CHUNK]}, via, workers, dry, log, runs))
    return count


def run_chunk(work: Path, sel: dict, via: str, workers: int, dry: bool, log, runs: dict = None) -> Counter:
    return judge_read(work, sel, read_again(work, sorted(sel), via, workers), dry, log, runs)


def judge_read(work: Path, sel: dict, new_dir: Path, dry: bool, log, runs: dict = None) -> Counter:
    """Judge the pages of sel read again in new_dir (a folder as transcribe.py --out writes it for this work) against
    the book as it is now, and keep the better ones. Also for a reading done elsewhere: the desk's task herlezen
    (ops/cloud/werk_taken.py) brings it back from a worker."""
    count = Counter()
    try:
        new_root = ET.parse(new_dir / "book.xml").getroot()
    except (ET.ParseError, OSError):
        count["no new reading"] += len(sel)
        return count
    new_pages = {int(p.get("n")): p for p in new_root.iter("page")}
    root = ET.parse(work / "book.xml").getroot()
    old_pages = {int(p.get("n")): p for p in root.iter("page")}
    ocr = ocr_words(work)
    kept = 0
    for scan, why in sorted(sel.items()):
        mode, note = judge(old_pages.get(scan), new_pages.get(scan), ocr.get(scan), why, (runs or {}).get(scan, []))
        count["kept" if mode else "left"] += 1
        if mode:
            count[f"kept_{mode}"] += 1
        if log:
            log.write(f"{work.name[:6]}\t{scan}\t{','.join(why)}\t{'kept' if mode else 'left'}\t{note}\t{mode or ''}\n")
            log.flush()
        if mode and not dry:
            keep(work, root, scan, new_pages[scan], new_dir, note, mode)
            kept += 1
    if kept:
        back = work / "before_reread"
        if not (back / "book.xml").exists():
            shutil.copy2(work / "book.xml", back / "book.xml")
        put(work, root)
    return count


def put(work: Path, root: ET.Element):
    """book.xml and book.json written beside, then put in place: a build reading them sees the old file or the new one."""
    tmp = work / ".reread_write"
    tmp.mkdir(exist_ok=True)
    write(root, tmp)
    (tmp / "book.xml").replace(work / "book.xml")
    (tmp / "book.json").replace(work / "book.json")
    tmp.rmdir()


def undo(work: Path, scans: set, why: str, log=None) -> int:
    """Put back pages read again as they were before (before_reread/): in book.xml and in pages/, only those that carry
    a warning reread. The log calls them left, so they are not read again. (30-11, W01185: 47 pages kept for the Hebrew
    they gained, whose Latin came back worse beside the Opera.) How many it put back."""
    back = work / "before_reread"
    if not (back / "book.xml").is_file():
        return 0
    old = {int(p.get("n")): p for p in ET.parse(back / "book.xml").getroot().iter("page")}
    root = ET.parse(work / "book.xml").getroot()
    done = 0
    for i, pg in enumerate(list(root)):
        if pg.tag != "page" or int(pg.get("n")) not in scans or int(pg.get("n")) not in old:
            continue
        if not any(w.get("type") == "reread" for w in pg.findall("warning")):
            continue
        n = int(pg.get("n"))
        root.remove(pg)
        root.insert(i, old[n])
        for name in (f"p{n:04d}.xml", f"p{n:04d}.para.xml"):
            if (back / name).is_file():
                shutil.copy2(back / name, work / "pages" / name)
            else:   # the re-read brought it where there was none
                (work / "pages" / name).unlink(missing_ok=True)
        if log:
            log.write(f"{work.name[:6]}\t{n}\tundo\tleft\tundone: {why}\t\n")
            log.flush()
        done += 1
    if done:
        put(work, root)
    return done


def works_of(args) -> list:
    if args.all:
        return sorted(d for d in DATA.glob("W*") if (d / "book.xml").is_file())
    out = []
    for w in args.works:
        hit = sorted(DATA.glob(w + "*")) if len(w) <= 8 else [DATA / w]
        out += [d for d in hit if (d / "book.xml").is_file()][:1]
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["select", "run", "undo"])
    ap.add_argument("works", nargs="*", help="folder names in data/ (or their first six characters)")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--pages-from", type=Path, help="tab-separated: work, scan (a page another witness says lacks text)")
    ap.add_argument("--only", help="only pages with one of these reasons (comma-separated)")
    ap.add_argument("--via", choices=["api", "claude"], default="claude")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--limit", type=int, help="at most this many pages a work")
    ap.add_argument("--dry-run", action="store_true", help="read again and judge, but change nothing in the book")
    ap.add_argument("--log", type=Path, help="per page: work, scan, reasons, kept/left, why (appended); a page it calls "
                    "left is not read again")
    ap.add_argument("--until", type=float, default=0, help="begin no reading after this time (epoch seconds); exit 75 "
                    "when pages are left (the night queue runs it again)")
    ap.add_argument("--changed", type=Path, help="the works whose book changed, one a line (appended)")
    ap.add_argument("--scans", help="undo: the pages to put back (comma-separated scan numbers)")
    ap.add_argument("--why", default="", help="undo: why, for the log")
    a = ap.parse_args()
    if a.what == "undo":
        if not a.scans or len(a.works) != 1:
            ap.error("undo: one work and --scans")
        refuse_foreign(DATA)
        log = a.log.open("a", encoding="utf-8") if a.log else None
        for work in works_of(a):
            n = undo(work, {int(s) for s in a.scans.split(",") if s.strip()}, a.why or "undone by hand", log)
            print(work.name[:6], "put back:", n)
            if n and a.changed:
                with a.changed.open("a", encoding="utf-8") as fh:
                    fh.write(work.name + "\n")
        return
    listed, texts = defaultdict(set), defaultdict(lambda: defaultdict(list))
    if a.pages_from:
        for line in a.pages_from.read_text(encoding="utf-8").splitlines():
            p = line.split("\t")
            if len(p) >= 2 and p[1].strip().isdigit():
                listed[p[0][:6]].add(int(p[1]))
                if len(p) >= 3 and p[2].strip():
                    texts[p[0][:6]][int(p[1])].append(p[2].strip())
    if a.what == "run" and not a.dry_run:
        refuse_foreign(DATA)
    left = defaultdict(set)   # judged no better before: not read again
    if a.log and a.log.is_file():
        for line in a.log.read_text(encoding="utf-8").splitlines():
            p = line.split("\t")
            if len(p) >= 4 and p[3] == "left" and p[1].isdigit():
                left[p[0]].add(int(p[1]))
    total = Counter()
    log = a.log.open("a", encoding="utf-8") if a.log else None
    for work in works_of(a):
        if a.what == "run" and a.until and time.time() >= a.until:
            total["works not begun"] += 1
            continue
        sel = select(work, listed.get(work.name[:6], set()), left.get(work.name[:6], set()))
        if a.only:
            want = set(a.only.split(","))
            sel = {n: r for n, r in sel.items() if want & set(r)}
        if a.limit:
            sel = dict(sorted(sel.items())[:a.limit])
        if a.what == "select":
            c = Counter(r for rs in sel.values() for r in rs)
            if sel:
                print(work.name[:6], len(sel), dict(c), " ".join(map(str, sorted(sel)[:30])))
            total["pages"] += len(sel)
            total.update(c)
            continue
        if not sel:
            continue
        c = run(work, sel, a.via, a.workers, a.dry_run, log, texts.get(work.name[:6]), a.until)
        print(work.name[:6], dict(c), flush=True)
        total.update(c)
        if c["kept"] and a.changed and not a.dry_run:
            with a.changed.open("a", encoding="utf-8") as fh:
                fh.write(work.name + "\n")
    print(dict(total))
    if a.what == "run" and (total["not yet"] or total["works not begun"]):
        sys.exit(75)


if __name__ == "__main__":
    main()
