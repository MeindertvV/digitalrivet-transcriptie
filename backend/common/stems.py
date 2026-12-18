"""The words of a text that count, each cut to its stem, in one spelling: what a verse of the Bible and a paragraph that
repeats it are compared by (references/lemma.py: where a commentary treats which verse; bible_text/beza.py: which
paragraph of Beza's New Testament is which verse).

A stem is the first five letters of a word of six or more (dilexit, dilexerunt), in one spelling: lower case, no
accents, u for v, i for j, e for ae and oe; a Greek word without its accents and breathings; a Hebrew word without
its points and accents, a final letter as the letter it is, and without its waw and yod: the commentators read the
text of Bomberg's Rabbinic Bible (Venice 1524-25, in its reprints and in Plantin's and Buxtorf's), which differs from
the Leningrad codex the site has mostly in what is written full or defective. Short and common words do not count (a Latin or Greek or
Dutch word of fewer than four letters, a Hebrew one of fewer than three; STOP), nor the words that label a place.
"""
import re
import unicodedata

STOP = frozenset("""autem enim quod quia quae quam sunt esse erat eius eorum illis illud ipse ipsi omnes omnia sicut super atque etiam
    inter propter ergo igitur nunc tunc uero ille illa illi haec hunc hanc nobis uobis apud ante post unde ideo tamen quidem
    eram eris erit fuit sint esset quoque quibus cuius
    uers uerf uersu uersus uersum uersiculus uersiculo caput capite capitis
    ende niet want maar zijn heeft hebben haar hare hunne deze dese alle ooc ook daer daar gelijk""".split())   # and what labels a place
WORD = re.compile(r"[a-z]+|[α-ω]+|[א-ת]+")
_FINALS = str.maketrans("ךםןףץ", "כמנפצ")


def fold(s: str) -> str:
    """One spelling: lower case, no accents or points, u for v, i for j, e for ae, oe, æ and œ, s for ſ, σ for ς."""
    s = unicodedata.normalize("NFKD", s.lower().replace("ſ", "s").replace("æ", "e").replace("œ", "e"))
    s = "".join(c for c in s if not unicodedata.combining(c)).replace("ς", "σ").translate(_FINALS)
    return s.replace("j", "i").replace("v", "u").replace("ae", "e").replace("oe", "e")


def stems(text: str, limit: int | None = None) -> list[str]:
    """The words of a text that count, in their order, each cut to its stem; at most `limit` of them."""
    out = []
    for w in WORD.findall(fold(text)):
        hebrew = "א" <= w[0] <= "ת"
        if len(w) >= (3 if hebrew else 4) and w not in STOP:
            if hebrew:   # written full or defective (with or without its waw and yod): the prints differ in that
                w = bare if len(bare := w.replace("ו", "").replace("י", "")) >= 2 else w
            out.append(w if hebrew or len(w) < 6 else w[:5])
            if limit and len(out) >= limit:
                break
    return out
