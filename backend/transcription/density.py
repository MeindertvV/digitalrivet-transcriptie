"""How much text stands on a page of a scanned work, and so which model reads it (owner, 23-12: "ja bouw in. Zoek uit
waar de overgang zit kwaliteitsgewijs").

DeepSeek takes in an image as a nearly fixed number of tokens, however much is printed on it, so on a densely printed
page it has little to see each letter by. Measured on the works that are twice in the library, read by both models
(testset/work/dubbel_deepseek/overgang, reading errors per 1,000 words, some 10,000 pages):

  letters on a page    under 800   800-1400   1400-1600   1600-2000   over 2000
  the better model     DeepSeek*   DeepSeek   about even  Haiku       Haiku, nearly always

The border that gives the fewest errors over those works is 1,400 letters in the text layer (between 1,350 and 1,670 it
hardly matters): 12.8 errors, against 15.7 with Haiku alone and 17.1 with DeepSeek alone (54 of the 56 pairs).
* by little, and not in every work.

The measure is the number of letters and digits a page has in the separate OCR layer, or in the scan's own text layer
where there is none: the median over SAMPLE pages between 20% and 80% of the book, pages with hardly any text left
out. No model, no credit.

  python transcription/density.py W07913_... [W...]      # letters per page, and the model that reads the work
"""

import statistics
import sys
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # backend/: common/ and the other stages
from common.paths import PDF_DIR, ocr_layer  # noqa: E402
from common.works import layer_if_same  # noqa: E402

SAMPLE = 24
DENSE = 1400      # letters on a page from where Haiku reads the work (see above)
FEW = 200       # letters: a plate, a title page or a blank says nothing about the book
ENOUGH = 6      # pages with text needed for a verdict


def letters_of(text: str) -> int:
    return sum(c.isalnum() for c in text)


def letters(pdf: Path) -> int | None:
    """The median number of letters on a page of the work, or None when too few pages have a text layer."""
    with pymupdf.open(pdf) as doc:
        n = doc.page_count
        layer = layer_if_same(ocr_layer(pdf.stem) / pdf.name, n)
        got = []
        for i in sorted({int(n * (0.2 + 0.6 * k / (SAMPLE - 1))) for k in range(SAMPLE)}):
            v = letters_of(layer[i].get_text()) if layer is not None else 0   # first: a scan may lie far away (R2)
            if v < 20:
                v = letters_of(doc[i].get_text())
            if v >= FEW:
                got.append(v)
    return round(statistics.median(got)) if len(got) >= ENOUGH else None


def route(pdf: Path) -> tuple[str | None, int | None]:
    """(who reads the work, its letters a page): "api" (Haiku) for a densely printed work, "sail" (DeepSeek) for any
    other, and None for a work whose text layer says too little: it needs its OCR layer first."""
    v = letters(pdf)
    return (None if v is None else "api" if v >= DENSE else "sail"), v


NO_LAYER = "te weinig tekstlaag om te zien hoe dicht het werk gedrukt is: eerst een OCR-laag (ops/night/ocr_layers.py)"


if __name__ == "__main__":
    for w in sys.argv[1:]:
        pdf = next(iter(sorted(PDF_DIR.glob(f"{w}_*.pdf"))), PDF_DIR / f"{w}.pdf")
        via, v = route(pdf) if pdf.exists() else (None, "geen PDF")
        print(w, v, {"api": "Haiku", "sail": "DeepSeek"}.get(via, "-"), sep="\t", flush=True)
