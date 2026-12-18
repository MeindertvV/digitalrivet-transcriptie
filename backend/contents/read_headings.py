"""Numbered headings the transcription left out, read on the scans (owner, 15-12: "Alleen koppen laten lezen").

numbering.fill() adds a numbered heading that Haiku's outline missed when it stands in the text. Some do not: the
transcription left the heading line out (Gwalther's HOMILIA LXXXIII is not on scan 905 of the text, nor in the PDF's
text layer). For each number still missing after fill(), this asks Haiku on the scans between its two neighbours
whether its heading is printed there (prompts/read_headings.txt): the heading as printed and the first words of the
text after it. The answers stand in data/<work>/koppen_gelezen.json, the model's own in koppen_gelezen/raw/ (asked once:
run again, a kept answer costs nothing). fill() adds a heading found there, at the line where those words begin; the
text itself does not change, nor its translations.

Not asked: a gap of more than LEAP numbers (numbering.walk calls it no gap), neighbours more than MOST_SCANS scans apart
(the number may stand anywhere between), and a commentary on chosen chapters, where "Caput X." follows "Caput I." and
nothing is missing: a work is named on the command line, none is chosen here.

    python contents/read_headings.py W03187 W04406                  # ask, with the API key (Haiku)
    python contents/read_headings.py --list works.txt
    python contents/read_headings.py W03187 --dry                   # only what would be asked; no model
    python contents/read_headings.py W03187 --via claude            # on the subscription, as toc_context.py asks
"""

import argparse
import base64
import datetime as dt
import json
import sys
from pathlib import Path

from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.paths import DATA, PROMPTS  # noqa: E402
from common.works import folder_of  # noqa: E402
from contents import headings as T  # noqa: E402
from contents import numbering  # noqa: E402
from contents import toc_context  # noqa: E402

OUT_NAME = "koppen_gelezen.json"
RAW = "koppen_gelezen/raw"
PROMPT = PROMPTS / "read_headings.txt"
MOST_SCANS = 6


def read(root) -> list[dict]:
    """The headings read on the scans of this book (data/<work>/koppen_gelezen.json), or []."""
    source = root.get("source")
    path = DATA / Path(source).stem / OUT_NAME if source else None
    if path is None or not path.is_file():
        return []
    return [h for h in json.loads(path.read_text(encoding="utf-8")).get("koppen", []) if h.get("found")]


def wanted(outline: list[dict], pages: list[dict]) -> list[dict]:
    """Each number still missing after fill() (numbering.missing: not in the contents at another level either): its
    series, level, number, the scans between its neighbours, and the neighbours' titles; [] for none. Neighbours more
    than MOST_SCANS scans apart are left out."""
    out, filled = [], numbering.fill(outline, pages)
    for kind, level, seq, found in numbering.numbered(filled):
        for f in found:
            if f["soort"] != "gat":
                continue
            a, b = seq[f["na_i"]], seq[f["bij_i"]]
            lo, hi = a[1] or 0, b[1] or 0
            if hi - lo + 1 > MOST_SCANS:
                continue
            for m in numbering.missing(filled, kind, seq, f):
                out.append({"reeks": kind, "niveau": level, "nummer": m, "scans": list(range(lo, hi + 1)),
                            "voor": a[2], "na": b[2]})
    return out


def sought(w: dict) -> str:
    """The heading sought, in words for the model: the label of its neighbour and the number."""
    word = "" if w["reeks"] == numbering.BARE else (w["voor"].split() or [""])[0].rstrip(".,")
    return f"{word} {numbering.roman(w['nummer'])}".strip() + f" (number {w['nummer']})"


def ask(folder: Path, xml: Path, ws: list[dict], title: str) -> tuple[list[dict], float]:
    """Each wanted heading asked on its scans: the records for koppen_gelezen.json, and the cost."""
    scans = T.Scans(folder, xml)
    raw = folder / RAW
    raw.mkdir(parents=True, exist_ok=True)
    out, cost = [], 0.0
    try:
        for w in ws:
            text = (f"Book: {title}\nThe heading sought: {sought(w)}\nThe heading before it: {w['voor']}\n"
                    f"The heading after it: {w['na']}\n")
            content = [{"type": "text", "text": text}]
            for n in w["scans"]:
                image = scans.image(n, px=toc_context.LOOK_PX)
                if image:
                    content += [{"type": "text", "text": f"Scan {n}:"},
                                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                             "data": base64.b64encode(image).decode()}}]
            reply = toc_context.ask(PROMPT, content, raw, f"{title}\0{text}\0{w['scans']}")
            cost += reply.get("cost") or 0
            a = reply["answer"]
            ok = bool(a.get("found")) and a.get("scan") in w["scans"] and bool(a.get("title"))
            out.append({**{k: w[k] for k in ("reeks", "niveau", "nummer", "scans")}, "found": ok,
                        **({"scan": a["scan"], "title": " ".join(a["title"].split()),
                            "after": " ".join(str(a.get("after") or "").split())} if ok else {})})
    finally:
        if scans.doc is not None:
            scans.doc.close()
    return out, cost


def run(work: str, dry: bool = False) -> dict | None:
    folder = folder_of(work)
    xml = folder / "book.xml"
    structure = folder / "structure.json"
    if not xml.is_file() or not structure.is_file():
        print(f"{work}: no book.xml or structure.json", flush=True)
        return None
    root = etree.parse(str(xml), etree.XMLParser(recover=True)).getroot()
    pages = numbering.pages_of(root)
    ws = wanted(json.loads(structure.read_text(encoding="utf-8"))["outline"], pages)
    if dry or not ws:
        for w in ws:
            print(f"{folder.name}: {sought(w)} on scans {w['scans'][0]}-{w['scans'][-1]}", flush=True)
        print(f"{folder.name}: {len(ws)} to ask", flush=True)
        return None
    found, cost = ask(folder, xml, ws, root.get("source", folder.name))
    path = folder / OUT_NAME
    before = json.loads(path.read_text(encoding="utf-8")).get("koppen", []) if path.is_file() else []
    asked = {(h["reeks"], h["nummer"], tuple(h["scans"])) for h in found}
    kept = [h for h in before if (h["reeks"], h["nummer"], tuple(h["scans"])) not in asked]
    result = {"work": folder.name, "made": dt.datetime.now().isoformat(timespec="seconds"), "model": toc_context.MODEL,
              "koppen": kept + found}
    path.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{folder.name}: {sum(h['found'] for h in found)} of {len(found)} found, ${cost:.4f}", flush=True)
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("works", nargs="*", help="work ids (W03187)")
    ap.add_argument("--list", type=Path, help="a file with a work id per line")
    ap.add_argument("--dry", action="store_true", help="only list what would be asked")
    ap.add_argument("--via", choices=["api", "claude"], default="api")
    args = ap.parse_args()
    toc_context.VIA = args.via
    works = args.works + (args.list.read_text().split() if args.list else [])
    for work in works:
        run(work, args.dry)


if __name__ == "__main__":
    main()
