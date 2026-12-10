"""The characters of the transcriptions and what becomes of them, from one table: common/tekens.tsv
(backend/docs/TEKENS.md; owner, 4-12: "Heb je goed helder en een plan voor alle ligaturen en andere afkortingen ...
want ik leer steeds weer nieuwe"). What two steps need: transcription/answer.py writes every new answer of the
model by it, transcription/repairs/fix_tekens.py what was transcribed before, and the nightly report lists every
letter that is in neither the table nor an allowed script, so that a new kind of character shows the first night.

    apply(text)     -> (text with the rules of the table done, {character: times})
    unknown(text)   -> {character: times} of the letters the table does not know and no allowed script has
"""

import re
import unicodedata
from collections import Counter
from functools import lru_cache
from pathlib import Path

TABLE = Path(__file__).with_name("tekens.tsv")
LETTER = r"[^\W\d_]"
GREEK = "Ͱ-Ͽἀ-῿"
WHEN = {   # where the character stands for the rule to hold; {c} is the character
    "altijd": "{c}",
    "voor_t": "{c}(?=t)",
    "los": rf"(?<!{LETTER}){{c}}(?=(?:ff?\.?|\.)?(?!{LETTER}))",
    "los_punt": rf"(?<!{LETTER}){{c}}(?=f?\.)",
    "na_q": rf"(?<=[qQ]){{c}}(?!{LETTER})",
    "in_grieks": rf"(?<=[{GREEK}]){{c}}|{{c}}(?=[{GREEK}])",
    # just before a verse number, maybe with f. (and following) between: "Psal.19. ¥.8.", "♆f.10"; or the last verse,
    # "Deut.12. ∀.ult." (7-12)
    # also over the end of a line: "Joan. 14. ♆.</l><l>23." (white space and tags between count as nothing)
    "voor_vers": r"{c}(?=(?:\s|<[^>]*>)*(?:ff?|ſ|s)?\.?(?:\s|<[^>]*>)*\.?(?:\s|<[^>]*>)*(?:\d|ult\b))",
}
KEPT = ("bewaard", "nakijken")
# scripts that are text of the library (polyglots, orientalists, a German or Dutch preface): never unknown
SCRIPTS = ("LATIN", "GREEK", "HEBREW", "ARABIC", "SYRIAC", "ARMENIAN", "SAMARITAN", "ETHIOPIC", "CYRILLIC")


@lru_cache(maxsize=1)
def table() -> list[tuple[str, str, str, str]]:
    """[(character, what it becomes, when, group)] of tekens.tsv; '#' lines are comments."""
    out = []
    for line in TABLE.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        f = (line.split("\t") + ["", "", "", ""])[:4]
        if f[2] not in WHEN and f[2] not in KEPT:
            raise ValueError(f"{TABLE.name}: unknown 'wanneer' {f[2]!r} for {f[0]!r}")
        out.append(tuple(f))
    return out


@lru_cache(maxsize=1)
def _rules() -> list[tuple[str, re.Pattern, str]]:
    return [(c, re.compile(WHEN[when].format(c=re.escape(c))), new) for c, new, when, _ in table() if when in WHEN]


@lru_cache(maxsize=1)
def known() -> frozenset:
    return frozenset(r[0] for r in table())


def apply(text: str) -> tuple[str, Counter]:
    """The text with every rule of the table done, and how often each character was written otherwise."""
    done = Counter()
    for c, rule, new in _rules():
        if c in text:
            text, n = rule.subn(new, text)
            if n:
                done[c] += n
    return text, done


def ascii_letter(c: str) -> bool:
    """A letter that is a plain letter with accents (é, ū, č), or written small and raised (Maᵗᵃˢ, 1ª, 4º): the search
    finds it already."""
    base = unicodedata.normalize("NFKD", c)[0]
    return base.isascii() and base.isalpha()


def unknown(text: str) -> Counter:
    """The letters and symbols of a text that the table does not name, that are no plain letter with accents, and of
    no script the library has (an allowed script still counts when it is a letter-like sign of another block). Symbols
    count since 7-12: the verse sign was written as ¥, ♆, ∛, ₣ and more, which a list of letters did not see."""
    out = Counter()
    for c in set(text):
        if c.isascii() or c in known() or unicodedata.category(c)[0] not in "LS" or ascii_letter(c):
            continue
        if unicodedata.category(c) == "Sk" or c in "°±×÷§¶†‡¢£¤€¦¬®¯´¸":   # accents alone, and the common signs of print
            continue
        name = unicodedata.name(c, "")
        if name.startswith(SCRIPTS) and not name.startswith("LATIN"):
            continue
        out[c] = text.count(c)
    return out
