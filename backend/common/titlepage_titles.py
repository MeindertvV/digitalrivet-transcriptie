"""The title of a work as its title page has it: main title and subtitle (owner, 14-12: "Laat een titel van een boek de
titel zoals op de titelpagina volgen ... hoofdtitel en ondertitel/volledige titel").

The catalogue's titles come from many libraries, each with its own way (cut off with "...", the author's genitive in
front, "Theses mor.", a statement of responsibility after a slash). The title page set anew (titlepages/make.py) has
the printed lines; titlepages/titles.py has Haiku split them into main title and subtitle, spelled one way for all
works, and writes them here. Read by sitebuild/build_frontpage.py.

The file (paths.titlepage_titles()): a TSV with a header, werk / hoofdtitel / ondertitel / model, a row per work or
volume (W07610-02) in the order of the numbers.
"""
import csv
import re
import unicodedata
from pathlib import Path

from common.paths import titlepage_titles

FIELDS = ["werk", "hoofdtitel", "ondertitel", "model"]


def read(path: Path | None = None) -> dict[str, tuple[str, str, str]]:
    """{work: (main title, subtitle, model)}; {} without the file."""
    path = path or titlepage_titles()
    try:
        with path.open(encoding="utf-8", newline="") as f:
            return {r["werk"]: (r["hoofdtitel"], r["ondertitel"], r["model"]) for r in csv.DictReader(f, delimiter="\t")}
    except FileNotFoundError:
        return {}


def write(rows: dict, path: Path | None = None) -> None:
    """All rows, in place of the file (written beside it, then moved: a reader never sees half)."""
    path = path or titlepage_titles()
    one = lambda s: " ".join(str(s).split())   # a tab or a line break in a title is a space
    part = path.with_name(path.name + ".part")
    with part.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
        w.writerow(FIELDS)
        for work in sorted(rows):
            w.writerow([work, *map(one, rows[work])])
    part.replace(path)


def fold(s: str) -> str:
    """Letters only, the way a modern edition and the printer may differ left out: case, æ œ, long s, u/v, i/j,
    accents, the hyphen of a word broken over two lines."""
    s = s.lower().replace("æ", "ae").replace("œ", "oe").replace("ſ", "s").replace("ß", "ss")
    s = "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))
    return re.sub(r"[^\w]|_|\d", "", s.replace("v", "u").replace("j", "i").replace("w", "uu"))


def grounded(title: str, lines: list[str]) -> bool:
    """Whether every word of the title stands on the title page, in order of reading not required: a title made up or
    reworded is refused. Numbers are no words here (III. and 3). The printer's abbreviations count written out: a
    stroke or tilde over a vowel for its m or n (accō-modata, cōcinnata), q; for que."""
    page = re.sub(r"q;", "que", "".join(lines))
    pages = {fold(unicodedata.normalize("NFD", page).replace("\u0304", x).replace("\u0303", x)) for x in "mn"}
    return all(any(fold(w) in p for p in pages) for w in title.split() if fold(w))
