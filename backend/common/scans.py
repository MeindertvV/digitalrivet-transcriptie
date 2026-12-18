"""Which scan a link points at, whatever page of it the link opens: "gb:<Google Books id>", "ia:<archive.org
identifier>", "erara:<number>", "bsb:<number>", ... Two links with a key in common show the same scan. An archive.org
copy of a Google Books scan (bub_gb_<id>) is that scan. subjects/rbo.py names the scans of reformedbooksonline.com
with it, the front page those of the catalogue's copies."""
import re

PATTERNS = (
    (r"archive\.org/(?:details|stream|download|embed)/bub_gb_([\w-]{12})\b", "gb"),
    (r"books\.google\.[^/]+/books(?:/[^?]*)?\?(?:.*&)?id=([\w-]{12})", "gb"),
    (r"books\.google\.[^/]+/books/edition/[^/]+/([\w-]{12})", "gb"),
    (r"play\.google\.com/.*?[?&]id=([\w-]{12})", "gb"),
    (r"archive\.org/(?:details|stream|download|embed)/([^/?#&]+)", "ia"),
    (r"e-rara\.ch/.*?/(\d{5,})", "erara"),
    (r"\bbsb(\d{8})", "bsb"),
    (r"quod\.lib\.umich\.edu/e/eebo2?/([AB]\d{5})", "eebo"),
    (r"name\.umdl\.umich\.edu/([AB]\d{5})", "eebo"),
    (r"idno=([AB]\d{5})", "eebo"),
    (r"hathitrust\.org/.*?[?&]id=([\w.$:/-]+)", "ht"),
    (r"diglib\.hab\.de/(?:drucke|wdb\.php\?dir=drucke)/([\w.-]+?)(?:/|$)", "hab"),
    (r"PPN(\d{6,}[\dX]?)", "ppn"),
    (r"gallica\.bnf\.fr/ark:/12148/(\w+)", "gallica"),
)
KEEP_CASE = {"gb", "ppn"}


def keys(url) -> list[str]:
    """The keys of the scan url points at (most often one; none for a link that is no scan)."""
    out = []
    for pat, tag in PATTERNS:
        m = re.search(pat, url or "", re.I)
        if m and not (tag == "ia" and any(k.startswith("gb:") for k in out)):
            k = f"{tag}:{m[1] if tag in KEEP_CASE else m[1].lower()}"
            if k not in out:
                out.append(k)
    return out
