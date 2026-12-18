"""Split the paragraph units of translation_<lang>.json into sentence units (prototype).

translate.py translates a paragraph or a heading at a time, so the reader marks a whole paragraph
(Latin, translation and scan). This script cuts every paragraph into sentences, pairs the Latin and
the translated sentences with Bertalign (LaBSE embeddings) and writes a file in the same format, with
one unit per sentence pair. The unit's "lines" are cut to the printed lines the sentence runs over,
with the letter offsets counted from the sentence start. build_reader.py finds the line and the offset
where the Latin starts and sets the sentences of a paragraph in the block of the paragraph, so the
reader marks the Latin, the translation and the scan boxes of one sentence.

A paragraph whose Latin and translation have the same number of sentences is paired one to one,
without the model. Otherwise Bertalign aligns that paragraph; a Latin or English sentence with no
partner is joined to its neighbour, so no unit is left without text.

The result is sentences_<lang>.json, next to translation_<lang>.json (which stays as translate.py wrote it).
Needs bertalign, which is not in the project's venv (torch, sentence-transformers, LaBSE):

  python sentences/sentence_units.py --all                     # every book that needs it
  python sentences/sentence_units.py translation_en.json sentences_en.json
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # backend/: sentences/
from sentences.split import CLAUSE, COLON, END, LONG, SHORT, clauses, sentences  # noqa: E402,F401  (step 91)

ISL = re.compile(r"[^\W\d_]")   # a letter, as build_reader.letters counts them


def nletters(s: str) -> int:
    return len(ISL.findall(re.sub(r"</?i>", "", s)))   # the italics tags are no letters


def pair(la: list[str], en: list[str], encoder) -> list[tuple[list[int], list[int]]]:
    """Beads (Latin indices, English indices), every sentence in exactly one, none empty."""
    if len(la) == len(en):
        return [([i], [i]) for i in range(len(la))]
    from bertalign import Bertalign
    b = Bertalign("\n".join(la), "\n".join(en), is_split=True, max_align=4, model=encoder)
    beads = [(list(map(int, s)), list(map(int, t))) for s, t in b.align_sents()]
    out = []
    for s, t in beads:
        if (not s or not t) and out:   # a sentence without a partner: onto the previous bead
            out[-1] = (out[-1][0] + s, out[-1][1] + t)
        else:
            out.append((s, t))
    if out and (not out[0][0] or not out[0][1]) and len(out) > 1:   # ...or the next one, at the start
        s, t = out.pop(0)
        out[0] = (s + out[0][0], t + out[0][1])
    return out


def split_unit(u: dict, encoder) -> list[dict]:
    la, tr = u["la"], re.sub(r"^#+\s*", "", u["tr"]).strip()
    lsp, tsp = sentences(la), sentences(tr)
    # a title page is set in lines, not sentences: no split where the Latin has line breaks
    if u["heading"] or "\n" in la or not u.get("lines") or len(lsp) < 2 or not tsp:
        return [u]
    beads = pair([la[a:b] for a, b in lsp], [tr[a:b] for a, b in tsp], encoder)
    if len(beads) < 2:
        return [u]
    # letters before every printed line start, as translate.py counts them
    offs = [int(x[2]) for x in u["lines"]]
    out = []
    for n, (si, ti) in enumerate(beads, 1):
        a, b = lsp[si[0]][0], lsp[si[-1]][1]
        first, last = nletters(la[:a]), nletters(la[:b])      # the sentence covers letters [first, last)
        keep = [i for i, o in enumerate(offs)
                if (offs[i + 1] if i + 1 < len(offs) else 10 ** 9) > first and o < last]
        if not keep:
            return [u]
        lines = [[u["lines"][i][0], u["lines"][i][1], max(offs[i] - first, 0)] for i in keep]
        out.append({**u, "id": f"{u['id']}.{n}", "start": lines[0][:2], "end": lines[-1][:2], "lines": lines,
                    "la": la[a:b], "tr": " ".join(tr[tsp[j][0]:tsp[j][1]] for j in ti),
                    "off": max(first - offs[keep[0]], 0),
                    "cont": n > 1})   # a later sentence of the paragraph: the reader keeps it in the paragraph's block   # letters into its first line where it starts
    return out


def align_file(src: Path, dst: Path, encoder):
    data = json.loads(src.read_text(encoding="utf-8"))
    units, before = [], len(data["units"])
    for u in data["units"]:
        parts = split_unit(u, encoder)
        if len(parts) > 1:   # the paragraph the sentences came from: the reader falls back on it where it was corrected
            parts = [{**x, "para": u["id"]} for x in parts]
        units += parts
    data["units"] = units
    dst.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print(f"{src.parent.name[:40]} {src.name}: {before} paragraph units -> {len(units)} sentence units", flush=True)


def sentences_file(src: Path) -> Path:
    return src.with_name(src.name.replace("translation_", "sentences_", 1))


def main(args: list[str]):
    """One file: src dst. Or --all [data folder]: sentences_<lang>.json next to every translation_<lang>.json
    that has none or an older one (sitebuild/build.py runs this before building the books)."""
    if args and args[0] == "--all":
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from common.paths import DATA, refuse_foreign
        root = Path(args[1]) if len(args) > 1 else DATA
        refuse_foreign(root)
        todo = [f for f in sorted(root.glob("W*/translation_*.json"))
                if not sentences_file(f).is_file() or sentences_file(f).stat().st_mtime < f.stat().st_mtime]
        print(f"{len(todo)} translations to cut into sentences", flush=True)
        if not todo:
            return
        pairs = [(f, sentences_file(f)) for f in todo]
    else:
        pairs = [(Path(args[0]), Path(args[1]))]
    from bertalign.encoder import get_encoder
    encoder = get_encoder("LaBSE")
    for src, dst in pairs:
        try:
            align_file(src, dst, encoder)
        except Exception as e:   # one book must not stop the others; it stays on its paragraphs
            print(f"{src}: {e!r}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
