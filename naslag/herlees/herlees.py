"""Printed pages that the site's text lacks, read again from the scan (owner, 22-12: "Herlees de ontbrekende bladzijden
van de Encyclopaedie van de scan", then "Herlees ook de ontbrekende bladzijden van E voto" and "… van Scholten en
Heppe").

    python3 naslag/herlees/herlees.py <work> <scan.pdf> <pages> <dir> [--book "a German book printed in 1861 …"]
        [--upto "§ 65."] [--from "VIERDE HOOFDSTUK"] [--toc "HOOFDSTUK=2"] [--sentence-case] [--zoom]

<pages>: the printed pages with the scan of the first, "510-592@524" (pages 510 to 592, p. 510 on scan 524), or
single pages, "182@200,499@519,544@564". --book: what the book is, for the prompt (its first sentence; default
"a Dutch book printed in the years 1880-1910 (theology)"). --zoom: for pages in small type (footnotes, a
diagram), the upper and lower half of the page as well, twice as large. --note TEXT (more than once): a remark
checked by hand on the scan, for the file's "remarks".

Each page is read by Haiku over the subscription (`claude -p`, backend/common/via_claude.py, as cloud/run.py does;
never the API) with prompt.txt here, from the scan's image (and its foot, with the footnotes, larger) with the PDF's
own text layer (an OCR reading) beside it: the page as printed, as blocks (H heading, C the text going on from the
page before, P a paragraph, N a footnote, Q a quotation set apart, F a box or cell of a diagram or table). A reading
is checked against the text layer: the share of the layer's words (of four letters or more) that it has, and the
share of its words that the layer has. Below 0.85, or with lines it cannot parse, the page is read once more and the
better reading is kept; a page that comes back without text (the model declining) up to four times. The answers are
kept in <dir>/raw/<page>.<n>.txt, so a stopped run goes on where it was, and a second run only does tidy() and the
file again.

tidy() puts right from the scan's layout what the model does not always get right (see there), and says so in the
page's "tidied". Writes <dir>/<work>.json: the pages with their blocks and their check, the headings, the §§ as
entries of the contents in the site's form ([title, "bl. N", 1]), and "remarks": what is still to look at (a page
ending in a full stop before a page that goes on in lower case). --upto: the last page lacks only up to the heading
that begins with this (the site has the rest); its record says how many blocks ("lacking_blocks"). --from: the first
page lacks only from the heading that begins with this; its record says from which block ("lacking_from").
--toc PATTERN=LEVEL (more than once): the headings that go in the contents, at that level (default "^§=1"); a
heading that is only a number ("VI.") goes with the one after it ("VI. DE BELIJDENIS …"); --sentence-case: a title
in capitals as some of the site's contents write it ("VIERDE HOOFDSTUK.": "Vierde hoofdstuk.").
"""
import base64, json, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pymupdf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "backend"))
from common import via_claude  # noqa: E402

MODEL = "claude-haiku-5-5"            # Haiku only (CLAUDE.md)
GOOD = 0.85

args = sys.argv[1:]
upto = since = None
book = "a Dutch book printed in the years 1880-1910 (theology)"
sentence = zoom = False
toc = []                                               # (pattern, level) of the headings that go in the contents
notes = []                                             # remarks checked by hand on the scan, for the file
while any(a.startswith("--") for a in args):
    i = next(i for i, a in enumerate(args) if a.startswith("--"))
    if args[i] in ("--sentence-case", "--zoom"):
        sentence |= args[i] == "--sentence-case"; zoom |= args[i] == "--zoom"; del args[i]; continue
    opt, val = args[i], args[i + 1]; del args[i:i + 2]
    if opt == "--upto": upto = val
    elif opt == "--from": since = val
    elif opt == "--book": book = val
    elif opt == "--note": notes.append(val)
    elif opt == "--toc": pat, _, lvl = val.rpartition("="); toc.append((pat, int(lvl)))
    else: sys.exit("unknown option " + opt)
toc = toc or [("^§", 1)]
work, pdf, spec, out = args[0], args[1], args[2], Path(args[3])
SCAN = {}                                              # printed page: its scan (1-based)
for part in spec.split(","):
    pp, _, s0 = part.partition("@"); a, _, b = pp.partition("-")
    for pg in range(int(a), int(b or a) + 1): SCAN[pg] = int(s0) + pg - int(a)
(out / "raw").mkdir(parents=True, exist_ok=True)
SYSTEM = (HERE / "prompt.txt").read_text(encoding="utf-8").replace("{book}", book)
doc = pymupdf.open(pdf)


HEAD = re.compile(r"^(?!\W*§)\W*\d{1,3}\b|\b\d{1,3}\W*$|Afd\.|Hfd?st|Hf\W?t\.")


def rows(scan, head=False):
    """The lines of the scan's text layer from its word boxes, [y of the middle, x0, x1, text, y0, y1] from the top,
    without the running head: the first of the top three lines that has a page number at one end (or "Afd.",
    "Hfst."), with the bits of it the layer gives as lines of their own ("§", ";") and anything above it. head: that
    line's text."""
    ws = sorted(doc[scan - 1].get_text("words"), key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    lines = []
    for w in ws:
        cy = (w[1] + w[3]) / 2
        if lines and abs(lines[-1][0] - cy) < 4:
            ln = lines[-1]; ln[1], ln[2] = min(ln[1], w[0]), max(ln[2], w[2]); ln[3].append(w)
        else: lines.append([cy, w[0], w[2], [w]])
    lines = [[cy, x0, x1, " ".join(w[4] for w in sorted(ws, key=lambda w: w[0])), min(w[1] for w in ws),
              max(w[3] for w in ws)] for cy, x0, x1, ws in lines]
    top = doc[scan - 1].rect.height * 0.15
    hl = next((ln for ln in lines[:3] if ln[0] < top and HEAD.search(ln[3])), None)
    if head: return hl[3] if hl else ""
    return [ln for ln in lines if hl is None or ln[0] > hl[0] + 6]


def layer(scan):
    """The PDF's text layer of a scan (1-based), without its running head, words broken at a line's end joined."""
    return re.sub(r"-\s*\n\s*", "", "\n".join(ln[3] for ln in rows(scan)))


def words(s, markup=False):
    """The words of four letters or more; markup: a reading's, without its <i> (the text layer has no markup, but
    its garbled Greek can have < and >)."""
    if markup: s = re.sub(r"</?i>", "", s)
    return set(re.findall(r"[^\W\d_]{4,}", s.lower()))


def parse(text):
    """The blocks of an answer, and the lines that are none."""
    blocks, bad = [], []
    for line in text.strip().splitlines():
        m = re.match(r"^([HCPNQF])\t+(.+)$", line.strip("\ufeff")) or re.match(r"^([HCPNQF])\s{2,}(.+)$", line)
        if m: blocks.append([m.group(1), m.group(2).strip()])
        elif line.strip(): bad.append(line)
    return blocks, bad


def check(blocks, ocr):
    own, theirs = words(" ".join(t for _, t in blocks), True), words(ocr)
    return {"layer_words": round(len(theirs & own) / max(1, len(theirs)), 3),
            "own_words": round(len(own & theirs) / max(1, len(own)), 3)}


def foot(scan):
    """Where the footnotes begin: the short rule above them (a dark line a tenth to almost half the text's width, alone
    on its row, with white above it, beginning at the text's left edge: not a rule set in the middle, as above a
    chapter's heading) in the lower part of the scan, in points; or None."""
    pix = doc[scan - 1].get_pixmap(dpi=150, colorspace=pymupdf.csGRAY)
    a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width) < 200
    w = pix.width; a = a[:, int(0.06 * w):int(0.94 * w)]          # not the scan's dark edges
    full = [np.flatnonzero(r)[0] for r in a if r.sum() > 0.1 * w]
    left = sorted(full)[len(full) // 2] if full else 0                # the text's left edge
    for y in range(int(pix.height * 0.4), pix.height - 3):
        row = a[y]
        if not row.any(): continue
        ch = np.flatnonzero(np.diff(np.r_[0, row.astype(np.int8), 0]))
        n = int(np.argmax(ch[1::2] - ch[0::2])); r = int(ch[2 * n + 1] - ch[2 * n])
        if 0.1 * w <= r <= 0.45 * w and row.sum() <= 1.3 * r and a[y - 12:y - 3].sum() < 0.05 * w \
                and ch[2 * n] <= left + 0.04 * w:
            return y * 72 / 150
    return None


def layout(scan):
    """The lines of the scan's text layer, as (indent in points, its words in plain letters), without the running head
    (rows()) and the lines narrower than 0.4 of the measure (a printer's mark, a paragraph's last line, centred
    headings); the indent from the left edge of the lines around it. A paragraph's first line is indented 5 to 30
    points. (Measured on the image instead, the edges came out worse: 23-12.)"""
    lines = rows(scan)
    if len(lines) < 6: return []
    W = max(ln[2] - ln[1] for ln in lines)
    wide = [(ln[1], plain(ln[3])) for ln in lines if ln[2] - ln[1] >= 0.4 * W]
    # the margin where the line is (the scan can be askew, and short paragraphs have as many first lines as others):
    # the second leftmost of the lines around it, not the leftmost (a speck before a line, read as a character)
    edge = lambda xs: sorted(xs)[1] if len(xs) > 2 else min(xs)
    return [(x0 - edge([x for x, _ in wide[max(0, i - 4):i + 5]]), w) for i, (x0, w) in enumerate(wide)]


def plain(s):
    return re.findall(r"[^\W\d_]+", re.sub(r"<[^>]+>", "", s).lower())


def starts(a, b):
    """Whether the words b begin with the words a (two words, or one long one; the layer's letters may be off)."""
    from difflib import SequenceMatcher
    a = a[:2] if len(a) > 1 and len(a[0]) < 6 else a[:1]
    return len(b) >= len(a) and all(SequenceMatcher(None, x, y).ratio() >= 0.75 for x, y in zip(a, b))


GREEK = re.compile(r"<i>([\u0370-\u03ff\u1f00-\u1fff\s.,;:·'’()\-]+)</i>")
PARA = (5, 30)


def tidy(blocks, scan):
    """What the model does not always get right, from the scan, said in what it returns:
    - a heading the model gave as more H, one per printed line (one not ending in . ! ? or :), is one H;
    - a running head read as a heading is left out: with "Afd." or "Hfst.", or the page's number, or as the first
      block the words of the scan's running head (not a §: the Encyclopaedie's running head names its §);
    - the first block is C or P by the indent of the page's first line (the model takes a page's first line for a
      paragraph's where the sentence of the page before goes on);
    - a P whose first words begin no indented line of the scan goes on the block before it (the model begins a
      paragraph at a sentence that begins a line, or even in a line). (An indented line that begins no block was said
      as well, at first: on four books it was a false alarm each time, from the text layer's errors; left out.)
    - the headings as printed: "HOOFDSTUK IV." in capitals (small capitals in print), a § with its title in italics
      ("§ 52. <i>Wat de aard van het principium eischt.</i>"); Greek, in Greek type in print, not in <i>."""
    said, keep = [], []
    joined = []                                        # a heading over more lines given as more H: one H
    for k, t in blocks:
        if k == "H" and joined and joined[-1][0] == "H" and not re.search(r"[.!?:](?:</i>)?$", joined[-1][1]):
            said.append("heading joined: " + joined[-1][1] + " / " + t); joined[-1][1] += " " + t
        else: joined.append([k, t])
    blocks = joined
    rh, pn = set(plain(rows(scan, head=True))), str(page_of(scan))
    for i, (k, t) in enumerate(blocks):
        hw = plain(t)
        if k == "H" and (re.search(r"Afd\.|Hfd?st\.", t) or re.match(r"^\d+\.?\s*§", t) or pn in re.findall(r"\d+", t)
                         or i == 0 and "§" not in t and hw and len([w for w in hw if w in rh]) >= 0.8 * len(hw)):
            said.append("running head left out: " + t); continue
        keep.append([k, t])
    lines = layout(scan)
    if keep and keep[0][0] in "CP" and lines:
        ind = lines[0][0]
        k = "P" if PARA[0] <= ind <= PARA[1] else "C" if abs(ind) <= 2.5 else keep[0][0]
        if k != keep[0][0]:
            said.append("first block %s, not %s (indent %.1f pt)" % (k, keep[0][0], ind)); keep[0][0] = k
    out = []
    for i, (k, t) in enumerate(keep):
        if k == "P" and i > 0 and out and out[-1][0] in "CP" and lines:
            w = plain(t)
            at = [ind for ind, lw in lines if starts(w, lw)]
            if at and not any(PARA[0] <= x <= PARA[1] for x in at) or not at and any(
                    starts(w, lw[j:]) for _, lw in lines for j in range(1, len(lw))):
                said.append("not a new paragraph (no indent on the scan): " + t[:40])
                out[-1][1] += " " + t; continue
        out.append([k, t])
    for b in out:
        if b[0] == "H":
            t = re.sub(r"^(?:<i>)?hoofdstuk\s+([ivxl]+\.?)(?:</i>)?$", lambda m: "HOOFDSTUK " + m.group(1).upper(),
                       b[1], flags=re.I)
            m = re.match(r"^(?:<i>)?§\s*(\d+)\.\s*(.+?)$", t)
            if m:
                title = re.sub(r"</?i>", "", m.group(2)).strip()
                t = "§ %s. <i>%s</i>" % (m.group(1), title)
            if t != b[1]: said.append("heading as printed: " + t); b[1] = t
        g = GREEK.sub(r"\1", b[1])
        if g != b[1]: b[1] = g
    return out, said


def image(pix):
    return {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                        "data": base64.b64encode(pix.tobytes("png")).decode()}}


def ask(page, scan, n):
    pg = doc[scan - 1]
    ocr = layer(scan)
    content = [image(pg.get_pixmap(dpi=round(1520 * 72 / max(pg.rect.width, pg.rect.height))))]   # ~1520 px
    if zoom:                                           # small type: the upper and lower half as well, twice as large
        r = pg.rect
        for name, clip in (("upper", pymupdf.Rect(0, 0, r.width, r.height * 0.55)),
                           ("lower", pymupdf.Rect(0, r.height * 0.45, r.width, r.height))):
            content += [{"type": "text", "text": "The page's %s half, larger:" % name},
                        image(pg.get_pixmap(dpi=round(1520 * 72 / max(clip.width, clip.height)), clip=clip))]
    y = None if zoom else foot(scan)
    if y is not None:                                  # the footnotes' small type, larger
        clip = pymupdf.Rect(0, y - 4, pg.rect.width, pg.rect.height)
        content += [{"type": "text", "text": "The foot of the page, with its footnotes, larger:"},
                    image(pg.get_pixmap(dpi=300, clip=clip))]
    content.append({"type": "text", "text": "The text layer of this scan (OCR), as a help:\n\n" + ocr})
    for attempt in range(3):
        try:
            msg = via_claude.ask(SYSTEM, content, MODEL, timeout=600)
            break
        except via_claude.UsageLimit:
            raise
        except RuntimeError as e:
            if attempt == 2: raise
            print("  p%d: %s; again" % (page, str(e)[:120]), flush=True); time.sleep(30)
    text = msg.content[0].text
    (out / "raw" / ("%d.%d.txt" % (page, n))).write_text(text, encoding="utf-8")
    return text


def page_of(scan):
    return next(pg for pg, s in SCAN.items() if s == scan)


def read(page):
    scan = SCAN[page]
    ocr = layer(scan)
    tries = []
    for n in (1, 2, 3, 4):
        f = out / "raw" / ("%d.%d.txt" % (page, n))
        text = f.read_text(encoding="utf-8") if f.exists() else ask(page, scan, n)
        blocks, bad = parse(text)
        c = check(blocks, ocr)
        tries.append((not bad and bool(blocks), min(c.values()), n, blocks, bad, c))
        if not bad and blocks and min(c.values()) >= GOOD: break
        if n >= 2 and blocks: break                     # a third and fourth only for a page not read at all
    ok, score, n, blocks, bad, c = max(tries, key=lambda t: (t[0], t[1]))
    blocks, said = tidy(blocks, scan)
    rec = {"page": page, "scan": scan, "blocks": blocks, "check": dict(c, readings=len(tries), kept=n)}
    if said: rec["tidied"] = said
    if bad: rec["unparsed"] = bad
    print("p%d scan %d: %d blocks, layer %.2f own %.2f%s%s" % (
        page, scan, len(blocks), c["layer_words"], c["own_words"], " (read %d times)" % len(tries) if len(tries) > 1
        else "", " UNPARSED %d" % len(bad) if bad else ""), flush=True)
    return rec


with ThreadPoolExecutor(4) as pool:
    pages = list(pool.map(read, sorted(SCAN)))
if upto:
    r = pages[-1]
    n = [i for i, (k, t) in enumerate(r["blocks"]) if k == "H" and t.startswith(upto)]
    r["lacking_blocks"] = n[0] if n else len(r["blocks"])
if since:
    r = pages[0]
    n = [i for i, (k, t) in enumerate(r["blocks"]) if k == "H" and t.lower().startswith(since.lower())]
    r["lacking_from"] = n[0] if n else 0
remarks = []
for a, b in zip(pages, pages[1:]):
    body = [t for k, t in a["blocks"] if k != "N"]
    if b["page"] == a["page"] + 1 and body and b["blocks"] and b["blocks"][0][0] == "C" \
            and re.sub(r"<[^>]+>", "", body[-1]).rstrip().endswith(".") \
            and re.match(r"(?:<i>)?[a-zà-ÿ]", b["blocks"][0][1]):
        remarks.append("p. %d ends in a full stop, but p. %d goes on in lower case: a comma or semicolon read as a "
                       "full stop?" % (a["page"], b["page"]))
plain = lambda t: re.sub(r"\s+", " ", re.sub(r"</?i>", "", t)).strip()
heads = [[plain(t), "bl. %d" % r["page"]] for r in pages for k, t in r["blocks"] if k == "H"]
site = lambda t: t[0] + t[1:].lower() if sentence and t.upper() == t else t   # "VIERDE HOOFDSTUK.": "Vierde hoofdstuk."
level = lambda t: next((lvl for pat, lvl in toc if re.search(pat, t, re.I)), None)
titles = []                                            # a heading that is only a number, with the one after it
for i, (t, p) in enumerate(heads):
    if titles and titles[-1][2] and titles[-1][1] == p: titles[-1][:3] = [titles[-1][0] + " " + t, p, False]
    else: titles.append([t, p, bool(re.fullmatch(r"[IVXLC\d]+\.?", t))])
contents = [[site(t), p, level(t)] for t, p, _ in titles if level(t)]
res = {"work": work, "pages": pages, "headings": heads, "contents": contents, "remarks": remarks + notes}
(out / (work + ".json")).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
low = [r["page"] for r in pages if min(r["check"]["layer_words"], r["check"]["own_words"]) < GOOD or "unparsed" in r]
print("%d pages, %d headings; below %.2f or unparsed: %s" % (len(pages), len(heads), GOOD, low or "none"))
for x in remarks: print("remark:", x)
