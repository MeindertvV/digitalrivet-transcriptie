"""A transcription corrected page by page beside its scan, the model giving only the corrections (owner, 1-12: W05886
with Sonnet, all pages, no selection beforehand and no Haiku sieve; common/llm.CORRECT_SONNET is the one place that
allows it).

Per page the model gets the scan and the transcription as it stands in book.xml, one numbered line per <l> ("01 ",
"02 ", ...; numbered()), with the margin notes as "M<line> text", and the fixed instruction prompts/correct_page.txt
(cached). It answers "=" or corrections, one a line (parse()):

  =                      the page is right
  <line> wrong>right     a word replaced              7 nécue>néue
  <line> -word           a word out                   1 -funt
  <line> +after:word     a word in, after "after"     3 +Dei:verbum      (+:word at the start of the line)
  M<line> text           a margin note, missing or read wrong        M5 1.Co.14.

Two steps, each on its own:
  ask     the answers go into <work>/corrections.json (AFSPRAAK.md, under book.xml), beside book.xml and apart from
          it: per scan the answer, the hash of the text it was asked about, model, usage and cost_usd (the process
          dashboard counts them). Over the Batch API; a run collects the batches of an earlier one first (their ids
          stand in the file), then sends what is not asked yet. Resumes where it stopped, page by page.
  apply   puts the corrections in book.xml (and book.json). A correction whose "wrong" or "after" is not on its line
          exactly once (whole words), or that crosses italics, is not applied; a page that changed since it was asked
          is not touched. Those go on the review list <work>/corrections_review.tsv. What a page was before and after
          stands in corrections.json, so that `undo` puts it back (where nobody changed the page since).

book.xml is the only copy that gets the corrections (as with reread.py and the repairs): a work merged again from its
pages/ loses them, and `apply` then refuses its pages as changed. The edition of a corrected work is out of date by
its book.xml (sitebuild/edition/edition_inputs.py) and is built again; its translation units of a changed paragraph
are stale until the next translation run.

  python transcription/correct.py ask W05886 [--pages 20-40] [--sync] [--wait] [--until EPOCH] [--out DIR]
  python transcription/correct.py apply W05886 [--dry-run] [--list FILE]
  python transcription/correct.py undo W05886 [--scans 21,22]
  python transcription/correct.py review [W05886 ...]          the review lists
  python transcription/correct.py cost [W05886 ...]

  python transcription/correct.py ask W05886 --via agy --model gemini-4-neon-high [--workers 3] [--min-quota 5]

--via agy (owner, 2-12: Google's models on the subscription): page by page through the Antigravity CLI (agy, logged in
once by hand), the scan as image files it reads, the answer held to the same list; no batches and no price per token,
but the subscription's quota, below --min-quota percent the run stops (75) and goes on next time. A run that writes a
work's corrections only for a work of common/llm.CORRECT_AGY; a trial (--out) for any.

--out DIR: a trial; the answers go to DIR/<work>/corrections.json and the book is left alone. --sync asks page by page
at the full price (for a trial) instead of in batches. --pieces 2 sends the scan in two overlapping halves, --max-px
the long edge of each image, --effort the model's effort.
"""

import argparse
import base64
import hashlib
import json
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # backend/: common/ and the other stages
from common import llm  # noqa: E402
from common.bookfile import write  # noqa: E402
from common.pagespec import parse_pages  # noqa: E402
from common.paths import DATA, PDF_DIR, PROMPTS, refuse_foreign  # noqa: E402

VERSION = 2                      # of the instruction and the answer's form: stands in corrections.json
PROMPT = PROMPTS / "correct_page.txt"
FILE = "corrections.json"        # in the work's folder
REVIEW = "corrections_review.tsv"
MAX_FIXES = 80                   # more on one page is no proofreading: the page goes to the review list whole
MAX_BAD = 3                      # lines of the answer that are no correction; more, and nothing of the page is applied
MAX_BATCH_BYTES = 150 * 1024 * 1024   # the API takes 256 MB a batch
# the trials of 1-12 (testset/work/correct, eight pages of W05886): at effort medium Sonnet wrote its doubts and drafts
# into six of the eight answers and found half as much; the whole page at high 81 corrections, in two halves at high
# 104, at $0.023 a page (half that in a batch). Even so it wrote words before its list on two pages of four, and not
# once when the answer is a list of the same lines (structured output), which found as much or more.
DEFAULTS = dict(max_px=2576, pieces=2, effort="high", max_tokens=16000, as_list=True)
NOT_THE_BOOK = re.compile(r"books\.google\.|Google Book Search|Zoeken naar boeken met Google|von Google im Rahmen", re.I)


# ================================================================ the text the model sees

def lines_of(page: ET.Element) -> list[tuple[int, ET.Element]]:
    """The lines of a page with their numbers: <l n> of the main text, or on a title page (no n) their places."""
    ls = page.findall("main_text/l") or page.findall("l")
    return [(int(l.get("n")) if (l.get("n") or "").isdigit() else k, l) for k, l in enumerate(ls, 1)]


def flat(el: ET.Element) -> str:
    return " ".join("".join(el.itertext()).split())


def numbered(page: ET.Element) -> str:
    """The page as the model reads it: "01 text" per line, then "M<line> text" per margin note."""
    rows = [f"{n:02d} {flat(l)}" for n, l in lines_of(page)]
    rows += [f"M{nt.get('line_from') or '?'} {flat(nt)}" for nt in page.findall("marginalia/note")]
    return "\n".join(rows)


def input_sha(page: ET.Element) -> str:
    return hashlib.sha256(numbered(page).encode("utf-8")).hexdigest()[:16]


# ================================================================ the answer

@dataclass
class Fix:
    kind: str        # replace, delete, insert, margin
    line: int
    old: str         # the wrong words; the word to take out; the word after which to insert
    new: str
    raw: str


LINE = re.compile(r"^(M?)0*(\d+)\s+(.+)$")


def parse(answer: str, full: bool = False):
    """The corrections in an answer, and the lines that look like a correction and are none ("=" and empty lines are
    neither). Words in between (a draft, then "here is my final answer") leave only the corrections after the last of
    them: what came before was taken back, and a list followed by doubts counts for nothing. With full, also whether
    there were such words."""
    fixes, bad, prose, seen = [], [], False, set()
    for raw in answer.splitlines():
        s = raw.strip()
        if not s or s == "=" or s.startswith("```"):
            continue
        if ">" not in s and "&gt;" in s:   # once in the trial: "05 poe-&gt;pœ-"
            s = s.replace("&gt;", ">", 1)
        m = LINE.match(s)
        if not m:
            fixes, bad, prose, seen = [], [], True, set()
            continue
        fix, margin, n, rest = None, m[1], int(m[2]), m[3].strip()
        if margin:
            note = rest.split(">", 1)[1].strip() if ">" in rest else rest
            fix = Fix("margin", n, "", note, s) if note and rest[0] not in "-+" else None
        elif ">" in rest:
            old, new = (p.strip() for p in rest.split(">", 1))
            if old and old == new:
                continue
            fix = Fix("replace", n, old, new, s) if old and new else None
        elif rest.startswith("-") and rest[1:].strip():
            fix = Fix("delete", n, rest[1:].strip(), "", s)
        elif rest.startswith("+") and ":" in rest:
            after, word = (p.strip() for p in rest[1:].split(":", 1))
            fix = Fix("insert", n, after, word, s) if word else None
        if fix is None:
            bad.append(s)
        elif (fix.kind, fix.line, fix.old, fix.new) not in seen:
            seen.add((fix.kind, fix.line, fix.old, fix.new))
            fixes.append(fix)
    return (fixes, bad, prose) if full else (fixes, bad)


# ================================================================ putting them in a page

def segments(el: ET.Element) -> list[tuple[ET.Element, str]]:
    """The pieces of text of an element in reading order: (element, "text" or "tail")."""
    out = [(el, "text")]
    for c in el:
        out += segments(c)
        out.append((c, "tail"))
    return out


def occurrences(text: str, word: str) -> list[int]:
    """Where word stands in text as whole words: no letter or digit glued to it where it begins or ends with one."""
    pre = r"(?<!\w)" if re.match(r"\w", word) else ""
    post = r"(?!\w)" if re.search(r"\w$", word) else ""
    return [m.start() for m in re.finditer(pre + re.escape(word) + post, text)]


def locate(el: ET.Element, start: int, end: int):
    """The piece of text that holds [start, end) of the element's text whole: (element, attribute, offset), or None."""
    pos = 0
    for node, attr in segments(el):
        s = getattr(node, attr) or ""
        if pos <= start and end <= pos + len(s) and (s or start == end):
            return node, attr, start - pos
        pos += len(s)
    return None


def edit(el: ET.Element, start: int, end: int, new: str) -> bool:
    where = locate(el, start, end)
    if where is None:
        return False
    node, attr, off = where
    s = getattr(node, attr) or ""
    setattr(node, attr, s[:off] + new + s[off + end - start:])
    return True


def fix_line(el: ET.Element, fix: Fix) -> str | None:
    """Apply one correction to a line; None if done, else why not."""
    text = "".join(el.itertext())
    word = fix.old
    if fix.kind == "insert" and not word:
        return None if edit(el, 0, 0, fix.new + " ") else "over opmaak heen"
    found = occurrences(text, word)
    if len(found) != 1:
        return f"{len(found)}×"
    s, e = found[0], found[0] + len(word)
    if fix.kind == "replace":
        return None if edit(el, s, e, fix.new) else "over opmaak heen"
    if fix.kind == "insert":
        where = locate(el, e - 1, e)   # the piece where "after" ends gets the word
        if where is None:
            return "over opmaak heen"
        node, attr, off = where
        t = getattr(node, attr)
        setattr(node, attr, t[:off + 1] + " " + fix.new + t[off + 1:])
        return None
    # delete: the word and one space beside it, in the same piece of text
    if e < len(text) and text[e] == " " and locate(el, s, e + 1):
        e += 1
    elif s > 0 and text[s - 1] == " " and locate(el, s - 1, e):
        s -= 1
    return None if edit(el, s, e, "") else "over opmaak heen"


def letters(s: str) -> str:
    return "".join(c for c in s.lower() if c.isalnum())


def move_note(nt: ET.Element, line: int) -> bool:
    """Put a note at the line where it begins on the scan, its span kept; whether it moved."""
    a = int(nt.get("line_from")) if (nt.get("line_from") or "").isdigit() else None
    if a == line:
        return False
    b = int(nt.get("line_to")) if (nt.get("line_to") or "").isdigit() else a
    nt.set("line_from", str(line))
    nt.set("line_to", str(line + max(0, (b or line) - (a or line))))
    return True


def line_of(nt: ET.Element) -> int | None:
    return int(nt.get("line_from")) if (nt.get("line_from") or "").isdigit() else None


NEAR = 3      # a note much like the answer's is that note read wrong only this many lines from it; further, another note


def fix_margin(page: ET.Element, fix: Fix, side: str | None) -> tuple[bool, str | None]:
    """A margin note: (changed, why not). The same text at that line changes nothing; the same text at another line is
    that note at the wrong line and moves there (owner, 2-12: notes often stand at the wrong line), but a note of a
    letter or two (a, 28.) or one twice on the page stays; a note much like it near that line is that note read wrong
    and gets the text (and the line); else the note is new, at its line."""
    notes = page.findall("marginalia/note")
    same = [nt for nt in notes if flat(nt) == fix.new]
    if any(line_of(nt) == fix.line for nt in same) or (same and len(fix.new) <= 3):
        return False, None
    if len(same) > 1:
        return False, f"kanttekening {len(same)}× op de pagina"
    if same:
        return move_note(same[0], fix.line), None
    letter = [nt for nt in notes if nt.get("line_from") == str(fix.line) and len(flat(nt)) == 1 and not len(nt)
              and fix.new.startswith(flat(nt) + " ")]
    if letter:   # a footnote, read beside the letter that refers to it
        letter[0].text = fix.new
        return True, None
    near = [nt for nt in notes if line_of(nt) is None or abs(line_of(nt) - fix.line) <= NEAR]
    ratio = lambda nt: SequenceMatcher(None, letters(flat(nt)), letters(fix.new)).ratio()
    like = max(near, key=ratio, default=None)
    if like is not None and ratio(like) >= 0.6:
        if len(like):
            return False, "kanttekening met opmaak"
        like.text = fix.new
        move_note(like, fix.line)
        return True, None
    margin = page.find("marginalia")
    if margin is None:
        margin = ET.Element("marginalia")
        main = page.find("main_text")
        page.insert(list(page).index(main) + 1 if main is not None else len(page), margin)
    note = ET.SubElement(margin, "note")
    if side:
        note.set("side", side)
    note.set("line_from", str(fix.line))
    note.set("line_to", str(fix.line))
    note.text = fix.new
    return True, None


def apply_page(page: ET.Element, fixes: list[Fix], side: str | None = None) -> tuple[list[str], list[dict]]:
    """Put the corrections in the page, in their order. Returns those applied (as given) and those refused, with why."""
    lines = {}
    for n, l in lines_of(page):
        lines.setdefault(n, []).append(l)
    done, refused = [], []
    for fix in fixes:
        if fix.kind == "margin":
            changed, why = fix_margin(page, fix, side)
            if why:
                refused.append({"fix": fix.raw, "why": why})
            elif changed:
                done.append(fix.raw)
            continue
        found = lines.get(fix.line, [])
        if len(found) != 1:
            refused.append({"fix": fix.raw, "why": f"geen regel {fix.line}" if not found else f"regel {fix.line} {len(found)}×"})
            continue
        why = fix_line(found[0], fix)
        if why:
            refused.append({"fix": fix.raw, "why": why})
        else:
            done.append(fix.raw)
    return done, refused


# ================================================================ the file of corrections

def load(folder: Path) -> dict:
    f = folder / FILE
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {"version": VERSION, "pages": {}, "batches": []}


def save(folder: Path, data: dict):
    tmp = folder / (FILE + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, folder / FILE)


def store_answer(folder: Path, n: int, sha: str, answer: str, model: str, usage, batch: bool, request: str,
                 stop: str = "end_turn", data: dict | None = None, settings: dict | None = None):
    """Keep the model's answer for scan n (and what it cost). With data, in that dict, written by the caller."""
    own = data is None
    data = load(folder) if own else data
    u = {k: getattr(usage, k, None) or 0 for k in
         ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "thinking_tokens")}
    data["pages"][str(n)] = {"answer": answer, "input": sha, "model": model, "usage": u,
                             "cost_usd": round(llm.cost_of(model, usage, batch), 6), "batch": batch,
                             "request": request, "stop": stop, "version": VERSION, "settings": settings or {},
                             "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if own:
        save(folder, data)


def cost(folder: Path) -> dict:
    data = load(folder)
    ps = [p for p in data["pages"].values() if "answer" in p]
    return {"pages": len(ps), "usd": round(sum((p.get("cost_usd") or 0) + (p.get("failed_usd") or 0)
                                               for p in data["pages"].values()), 6),
            "applied": sum(1 for p in ps if p.get("applied") is not None),
            "fixes": sum(len(p.get("applied") or []) for p in ps), "refused": sum(len(p.get("refused") or []) for p in ps)}


def side_of(root: ET.Element) -> dict:
    """Per page parity (0 even scans, 1 odd) the side most of the book's margin notes stand on."""
    count = {0: Counter(), 1: Counter()}
    for pg in root.iter("page"):
        if (pg.get("n") or "").isdigit():
            count[int(pg.get("n")) % 2].update(nt.get("side") for nt in pg.findall("marginalia/note") if nt.get("side"))
    return {k: (c.most_common(1)[0][0] if c else None) for k, c in count.items()}


def put_back(page: ET.Element, parts: dict):
    """Replace the page's main text and margin notes (or its loose lines, on a title page) by parts."""
    if "l" in parts:   # a title page: its lines straight under <page>
        for l in page.findall("l"):
            page.remove(l)
        for x in parts.get("lines") or []:
            page.append(ET.fromstring(x))
        return
    for tag in ("main_text", "marginalia"):
        old = page.find(tag)
        new = ET.fromstring(parts[tag]) if parts.get(tag) else None
        if old is not None and new is not None:
            page[list(page).index(old)] = new
        elif old is not None:
            page.remove(old)
        elif new is not None:
            main = page.find("main_text")
            page.insert(list(page).index(main) + 1 if main is not None else len(page), new)


def snapshot(page: ET.Element) -> dict:
    if page.find("main_text") is None:
        return {"l": True, "lines": [ET.tostring(l, encoding="unicode") for l in page.findall("l")]}
    return {tag: (ET.tostring(page.find(tag), encoding="unicode") if page.find(tag) is not None else None)
            for tag in ("main_text", "marginalia")}


def apply_work(folder: Path, dry_run: bool = False) -> dict:
    """Put the answered, not yet applied corrections of a work in its book.xml. Returns the counts."""
    data = load(folder)
    root = ET.parse(folder / "book.xml").getroot()
    pages = {int(p.get("n")): p for p in root.iter("page") if (p.get("n") or "").isdigit()}
    sides = side_of(root)
    applied = refused = touched = 0
    for key in sorted(data["pages"], key=int):
        rec = data["pages"][key]
        if rec.get("applied") is not None or "answer" not in rec:
            continue
        pg = pages.get(int(key))
        if pg is None or input_sha(pg) != rec["input"]:
            rec["refused"] = [{"fix": "*", "why": "transcriptie veranderd sinds de vraag"}]
            refused += 1
            continue
        fixes, bad, prose = parse(rec["answer"], full=True)
        if len(bad) > MAX_BAD or len(fixes) > MAX_FIXES:
            rec["refused"] = [{"fix": "*", "why": f"antwoord niet in de vorm ({len(bad)} regels) of te lang ({len(fixes)})"}]
            refused += 1
            continue
        before = snapshot(pg)
        notes = pg.findall("marginalia/note")
        side = Counter(nt.get("side") for nt in notes if nt.get("side")).most_common(1)
        done, no = apply_page(pg, fixes, side[0][0] if side else sides[int(key) % 2])
        no += [{"fix": b, "why": "geen correctie"} for b in bad]
        if prose:
            no.append({"fix": "*", "why": "uitleg in het antwoord: alleen de laatste lijst genomen"})
        rec["applied"], rec["refused"] = done, no
        if done:
            rec["before"], rec["after"] = before, snapshot(pg)
            rec["after_input"] = input_sha(pg)
            touched += 1
        applied += len(done)
        refused += len(no)
    review = [f"{k}\t{r['fix']}\t{r['why']}" for k in sorted(data["pages"], key=int)
              for r in data["pages"][k].get("refused") or []]
    result = {"pages": len(data["pages"]), "applied": applied, "refused": refused, "changed": touched}
    if dry_run:
        return result
    if touched:
        refuse_foreign(folder)
        write(root, folder)
    (folder / REVIEW).write_text("scan\tcorrectie\twaarom niet\n" + "".join(r + "\n" for r in review), encoding="utf-8")
    save(folder, data)
    return result


def undo_work(folder: Path, scans: set[int] | None = None) -> list[int]:
    """Put the pages back as they were before their corrections, where nobody changed them since. Returns the scans
    left as they are because they changed."""
    data = load(folder)
    root = ET.parse(folder / "book.xml").getroot()
    pages = {int(p.get("n")): p for p in root.iter("page") if (p.get("n") or "").isdigit()}
    kept, changed = [], False
    for key, rec in data["pages"].items():
        if rec.get("applied") is None or (scans and int(key) not in scans):
            continue
        pg = pages.get(int(key))
        if rec.get("before"):
            if pg is None or snapshot(pg) != rec["after"]:
                kept.append(int(key))
                continue
            put_back(pg, rec["before"])
            changed = True
        for k in ("applied", "refused", "before", "after", "after_input"):
            rec.pop(k, None)
    if changed:
        refuse_foreign(folder)
        write(root, folder)
    save(folder, data)
    return sorted(kept)


# ================================================================ asking

def to_ask(folder: Path, root: ET.Element, wanted: set[int] | None = None, pending: set[int] = frozenset()) -> list[int]:
    """The scans to ask about: every page with text that has no answer yet (none chosen beforehand), but the
    scanner's notice in front of the book."""
    answered = {int(k) for k, r in load(folder)["pages"].items() if "answer" in r}
    out = []
    for pg in root.iter("page"):
        n = int(pg.get("n")) if (pg.get("n") or "").isdigit() else None
        if n is None or n in answered or n in pending or (wanted and n not in wanted):
            continue
        if pg.get("type") in ("empty", "missing") or not lines_of(pg) or NOT_THE_BOOK.search(numbered(pg)):
            continue
        out.append(n)
    return out


def images(doc, n: int, max_px: int, pieces: int) -> list[bytes]:
    """Scan n as JPEG in grey: whole, or in pieces from top to bottom that overlap by a twentieth of the page."""
    import pymupdf
    page = doc[n - 1]
    r = page.rect
    out = []
    for k in range(pieces):
        lap = r.height / 20 if pieces > 1 else 0
        clip = pymupdf.Rect(r.x0, max(r.y0, r.y0 + r.height * k / pieces - lap), r.x1,
                            min(r.y1, r.y0 + r.height * (k + 1) / pieces + lap))
        zoom = min(4.0, max_px / max(clip.width, clip.height))
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=clip, colorspace=pymupdf.csGRAY, alpha=False)
        out.append(pix.tobytes("jpeg", jpg_quality=85))
    return out


# the answer as a list of those same lines (structured output): no room for words around them
SCHEMA = {"type": "object", "properties": {"corrections": {"type": "array", "items": {"type": "string"}}},
          "required": ["corrections"], "additionalProperties": False}


def request(text: str, imgs: list[bytes], model: str, effort: str = DEFAULTS["effort"],
            max_tokens: int = DEFAULTS["max_tokens"], as_list: bool = DEFAULTS["as_list"]) -> dict:
    content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                            "data": base64.standard_b64encode(b).decode()}} for b in imgs]
    head = "The scan of this page" + (f", in {len(imgs)} pieces from top to bottom" if len(imgs) > 1 else "")
    tail = ("\n\nGive the corrections as the list \"corrections\", one string per correction in the forms above; "
            "an empty list when the page is right.") if as_list else ""
    content.append({"type": "text", "text": f"{head}, above. Its transcription:\n\n{text}{tail}"})
    config = {"effort": effort}
    if as_list:
        config["format"] = {"type": "json_schema", "schema": SCHEMA}
    return dict(model=model, max_tokens=max_tokens,
                system=[{"type": "text", "text": PROMPT.read_text(encoding="utf-8"), "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": content}],
                output_config=config)


def answer_of(msg) -> str:
    """The answer as the lines of the form above ("=" for none), also when it came as a list."""
    text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip()
    if text.startswith("{"):
        try:
            got = json.loads(text)["corrections"]
            return "\n".join(str(c).strip() for c in got if str(c).strip()) or "="
        except (ValueError, KeyError, TypeError):
            pass
    return text


# ================================================================ through agy (Google's models on the subscription)

AGY_TAIL = ("\n\nGive the corrections as the list \"corrections\", one string per correction in the forms above; "
            "an empty list when the page is right.")
QUOTA_WORDS = re.compile(r"quota|rate limit|limit reached|resource.?exhausted|429", re.I)


def agy_prompt(text: str, scans: list[Path]) -> str:
    """The question through agy: the fixed instruction first (the same start each time, which the model's cache
    keeps), then where the scan is, then the transcription."""
    head = (f"The scan of this page, in {len(scans)} pieces from top to bottom, is in these image files; read them in "
            f"this order: " if len(scans) > 1 else "The scan of this page is the image file ")
    return (PROMPT.read_text(encoding="utf-8") + "\n\n" + "=" * 20 + "\n\n" + head
            + ", ".join(str(s) for s in scans) + (". Look at it with the tool that views a file; use no other tool, run no command, write no file; "
               "then answer.")
            + f"\n\nIts transcription:\n\n{text}{AGY_TAIL}")


def agy_answer(result: dict) -> str | None:
    """The answer in the lines of the form ("=" for none) from agy's JSON, or None when agy did not succeed."""
    if result.get("status") != "SUCCESS":
        return None
    got = result.get("structured_output")
    if got is None:
        try:
            got = json.loads((result.get("response") or "").strip())
        except ValueError:
            return (result.get("response") or "").strip() or None
    try:
        return "\n".join(str(c).strip() for c in got["corrections"] if str(c).strip()) or "="
    except (KeyError, TypeError):
        return None


def ask_agy(work_dir: Path, out_dir: Path, args, root, pages, doc, wanted, settings, data) -> int:
    """Ask page by page through agy, a few at a time; 0 when every page is answered, 75 when some wait (quota, time)."""
    import shutil
    import subprocess
    import tempfile
    from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
    model = llm.correct_agy(work_dir.name, args.model, trial=bool(args.out))
    todo = to_ask(out_dir, root, wanted)
    print(f"{work_dir.name[:6]}: {len(todo)} pages through agy, {model}", flush=True)
    scratch = Path(tempfile.mkdtemp(prefix="agy_", dir=out_dir))   # on disk beside the answers, gone at the end
    (scratch / "cwd").mkdir()
    stop, sent = None, 0

    def quota_ok() -> bool:
        try:
            got = subprocess.run([str(llm.AGY), "usage"], capture_output=True,
                                 text=True, timeout=120, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            return True
        q = llm.agy_quota(got.stdout)
        return not q or min(q.values()) >= args.min_quota

    def one(n, files):
        cmd = llm.agy_command(agy_prompt(numbered(pages[n]), files), model, add_dirs=[files[0].parent], schema=SCHEMA,
                              timeout_s=args.timeout)
        t = time.time()
        try:
            run = subprocess.run(cmd, cwd=scratch / "cwd", capture_output=True, text=True, stdin=subprocess.DEVNULL,
                                 timeout=args.timeout + 60)
            out, err = run.stdout, run.stderr
        except subprocess.TimeoutExpired:
            out, err = "", "timeout"
        finally:
            for f in files:
                f.unlink(missing_ok=True)
        try:
            result = json.loads(out)
        except ValueError:
            result = {"status": "ERROR", "response": (out or "")[-500:]}
        result["_err"], result["_s"] = (err or "")[-500:], round(time.time() - t, 1)
        return n, result

    try:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            running, queue = set(), list(todo)
            while queue or running:
                while queue and len(running) < args.workers and stop is None:
                    if args.until and time.time() > args.until:
                        stop = "tijd"
                        break
                    if sent % 10 == 0 and not quota_ok():   # each page takes some 0.8% of the five hours
                        stop = "quotum"
                        break
                    n = queue.pop(0)
                    files = []
                    for k, b in enumerate(images(doc, n, args.max_px, args.pieces), 1):
                        f = scratch / f"p{n:04d}_{k}.jpg"
                        f.write_bytes(b)
                        files.append(f)
                    running.add(pool.submit(one, n, files))
                    sent += 1
                if stop and not running:
                    break
                if not running:
                    break
                done, running = wait(running, return_when=FIRST_COMPLETED)
                for fut in done:
                    n, result = fut.result()
                    answer = agy_answer(result)
                    if answer is None:
                        rec = data["pages"].setdefault(str(n), {})
                        why = (result.get("response") or "") + " " + result["_err"]
                        rec["failed"] = f"{result.get('status')}: {why.strip()[:200]}"
                        if QUOTA_WORDS.search(why):
                            stop = "quotum"
                        print(f"  {n}: mislukt ({rec['failed'][:80]}); de volgende keer opnieuw", flush=True)
                    else:
                        store_answer(out_dir, n, input_sha(pages[n]), answer, model, llm.agy_usage(result), False,
                                     result.get("conversation_id", ""), "end_turn", data,
                                     dict(settings, via="agy", seconds=result["_s"]))
                        data["pages"][str(n)].pop("failed", None)
                        print(f"  {n}: {answer[:70]!r} {result['_s']}s", flush=True)
                    save(out_dir, data)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    left = to_ask(out_dir, root, wanted)
    print(f"{work_dir.name[:6]}: {len(left)} waiting" + (f" (gestopt: {stop})" if stop else ""), flush=True)
    return 75 if left else 0


def folder_of_work(work: str) -> Path:
    found = sorted(p for p in DATA.glob(f"{work}*") if p.is_dir() and (p / "book.xml").is_file()
                   and p.name.split("_")[0] == work.split("_")[0])
    if len(found) != 1:
        sys.exit(f"{work}: {len(found)} work folders with a book.xml")
    return found[0]


def ask(work_dir: Path, out_dir: Path, args) -> int:
    """Ask about the pages of one work; 0 when every page is answered, 75 when some wait."""
    root = ET.parse(work_dir / "book.xml").getroot()
    pages = {int(p.get("n")): p for p in root.iter("page") if (p.get("n") or "").isdigit()}
    settings = {"max_px": args.max_px, "pieces": args.pieces, "effort": args.effort, "as_list": args.as_list}
    out_dir.mkdir(parents=True, exist_ok=True)
    data = load(out_dir)
    if args.via == "agy":
        import pymupdf
        doc = pymupdf.open(PDF_DIR / f"{work_dir.name}.pdf")
        wanted = set(parse_pages(args.pages, len(pages) + 10)) if args.pages else None
        settings.pop("effort")
        return ask_agy(work_dir, out_dir, args, root, pages, doc, wanted, settings, data)
    model = llm.correct_model(work_dir.name)
    client = llm.client(max_retries=4)
    import pymupdf
    doc = pymupdf.open(PDF_DIR / f"{work_dir.name}.pdf")
    wanted = set(parse_pages(args.pages, len(pages) + 10)) if args.pages else None

    def keep(n, msg, batch, req):
        if msg.stop_reason not in ("end_turn", "stop_sequence"):   # asked again next time; what it cost is kept
            rec = data["pages"].setdefault(str(n), {})
            rec["failed"] = f"{msg.stop_reason} ({req})"
            rec["failed_usd"] = round(rec.get("failed_usd", 0) + llm.cost_of(msg.model or model, msg.usage, batch), 6)
            return
        store_answer(out_dir, n, input_sha(pages[n]), answer_of(msg), msg.model or model, msg.usage, batch, req,
                     msg.stop_reason, data, settings)

    if args.sync:
        from concurrent.futures import ThreadPoolExecutor

        import anthropic
        todo = to_ask(out_dir, root, wanted)
        print(f"{work_dir.name[:6]}: {len(todo)} pages, one by one")

        def one(n):
            params = request(numbered(pages[n]), images(doc, n, args.max_px, args.pieces), model, args.effort,
                             as_list=args.as_list)
            try:
                with client.messages.stream(**params) as s:
                    return n, s.get_final_message()
            except (anthropic.APIStatusError, anthropic.APIConnectionError) as e:
                return n, e
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            for n, msg in pool.map(one, todo):
                if isinstance(msg, Exception):
                    print(f"  {n}: {msg} (next time again)", flush=True)
                    continue
                keep(n, msg, False, msg.id)
                save(out_dir, data)
                print(f"  {n}: {answer_of(msg)[:70]!r} ${data['pages'][str(n)].get('cost_usd', 0):.4f}", flush=True)
        return 0

    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
    from anthropic.types.messages.batch_create_params import Request

    def collect() -> int:
        """Collect the batches that ended; the number still running."""
        running = 0
        for b in list(data["batches"]):
            info = client.messages.batches.retrieve(b["id"])
            if info.processing_status != "ended":
                running += 1
                continue
            got = 0
            for res in client.messages.batches.results(b["id"]):
                n = int(res.custom_id[1:])
                if res.result.type == "succeeded" and n in pages:
                    keep(n, res.result.message, True, b["id"])
                    got += 1
            data["batches"].remove(b)
            save(out_dir, data)
            print(f"  batch {b['id']}: {got} of {len(b['pages'])} answered", flush=True)
        return running

    running = collect()
    pending = {n for b in data["batches"] for n in b["pages"]}
    todo = to_ask(out_dir, root, wanted, pending)
    print(f"{work_dir.name[:6]}: {len(todo)} pages to send, {len(pending)} in {running} running batch(es)", flush=True)
    chunk, size = [], 0

    def submit():
        nonlocal chunk, size
        if chunk:
            b = client.messages.batches.create(requests=[r for _, r in chunk])
            data["batches"].append({"id": b.id, "pages": [n for n, _ in chunk], "settings": settings,
                                    "sent": datetime.now(timezone.utc).isoformat(timespec="seconds")})
            save(out_dir, data)
            print(f"  sent batch {b.id}: {len(chunk)} pages", flush=True)
        chunk, size = [], 0

    for n in todo:
        imgs = images(doc, n, args.max_px, args.pieces)
        params = request(numbered(pages[n]), imgs, model, args.effort, as_list=args.as_list)
        need = sum(len(b) * 4 // 3 for b in imgs) + 16_000
        if size + need > MAX_BATCH_BYTES:
            submit()
        chunk.append((n, Request(custom_id=f"p{n:04d}", params=MessageCreateParamsNonStreaming(**params))))
        size += need
    submit()
    while args.wait and data["batches"] and (not args.until or time.time() < args.until):
        time.sleep(args.poll)
        collect()
    left = to_ask(out_dir, root, wanted)
    c = cost(out_dir)
    print(f"{work_dir.name[:6]}: {c['pages']} pages answered, ${c['usd']:.2f}; {len(left)} waiting", flush=True)
    return 75 if left else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("ask")
    a.add_argument("works", nargs="+")
    a.add_argument("--pages", help="scans, e.g. 20-40,55 (default: all)")
    a.add_argument("--sync", action="store_true", help="one by one at the full price, for a trial")
    a.add_argument("--workers", type=int, default=4)
    a.add_argument("--wait", action="store_true", help="wait for the batches to end")
    a.add_argument("--until", type=float, default=0, help="stop waiting at this time (epoch seconds)")
    a.add_argument("--poll", type=float, default=60)
    a.add_argument("--out", type=Path, help="a trial: the answers in OUT/<work>/, the book left alone")
    a.add_argument("--max-px", type=int, default=DEFAULTS["max_px"])
    a.add_argument("--pieces", type=int, default=DEFAULTS["pieces"], choices=(1, 2, 3))
    a.add_argument("--effort", default=DEFAULTS["effort"], choices=("low", "medium", "high", "xhigh", "max"))
    a.add_argument("--as-list", action=argparse.BooleanOptionalAction, default=DEFAULTS["as_list"],
                   help="the answer as a JSON list of the same lines (structured output)")
    a.add_argument("--via", choices=("api", "agy"), default="api",
                   help="agy: Google's models through the Antigravity CLI on the subscription (with --model)")
    a.add_argument("--model", help="with --via agy: one of common/llm.AGY_MODELS, e.g. gemini-4-neon-high")
    a.add_argument("--timeout", type=int, default=600, help="with --via agy: seconds a page may take")
    a.add_argument("--min-quota", type=int, default=5, help="with --via agy: stop below this percent of quota left")
    p = sub.add_parser("apply")
    p.add_argument("works", nargs="+")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--list", type=Path, help="append the works whose book changed to this file")
    u = sub.add_parser("undo")
    u.add_argument("work")
    u.add_argument("--scans", help="only these scans (21,22)")
    for name in ("review", "cost"):
        s = sub.add_parser(name)
        s.add_argument("works", nargs="*")
    args = ap.parse_args()

    if args.cmd == "ask":
        rc = 0
        for w in args.works:
            folder = folder_of_work(w)
            out = args.out / folder.name if args.out else folder
            if not args.out:
                refuse_foreign(folder)
            rc = max(rc, ask(folder, out, args))
        sys.exit(rc)
    if args.cmd == "apply":
        for w in args.works:
            folder = folder_of_work(w)
            res = apply_work(folder, args.dry_run)
            print(f"{folder.name[:6]}: {res['applied']} corrections on {res['changed']} pages, {res['refused']} refused "
                  f"(review: {folder / REVIEW}){' (dry run)' if args.dry_run else ''}")
            if res["changed"] and args.list and not args.dry_run:
                with args.list.open("a") as f:
                    f.write(folder.name[:6] + "\n")
        return
    if args.cmd == "undo":
        folder = folder_of_work(args.work)
        kept = undo_work(folder, {int(s) for s in args.scans.split(",")} if args.scans else None)
        print(f"undone; left as they are (changed since): {kept or 'none'}")
        return
    folders = [folder_of_work(w) for w in args.works] or sorted(p.parent for p in DATA.glob(f"W*/{FILE}"))
    for folder in folders:
        if args.cmd == "cost":
            c = cost(folder)
            print(f"{folder.name[:6]}\t{c['pages']} pages\t${c['usd']:.2f}\t{c['fixes']} applied\t{c['refused']} refused")
        elif (folder / REVIEW).is_file():
            for line in (folder / REVIEW).read_text(encoding="utf-8").splitlines()[1:]:
                print(f"{folder.name[:6]}\t{line}")


if __name__ == "__main__":
    main()
