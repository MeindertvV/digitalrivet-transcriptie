"""Is this a Latin word? Whitaker's Words (whitakers_words, requirements.txt) with every inflection.

known() looks a word up as an early modern print spells it: ſ as s, æ/œ as ae/oe, accents and the macron of an
abbreviation dropped, u/v and i/j as Whitaker takes them anyway. Its sqlite database is read, not loaded whole (the
module's default import holds the whole dictionary in memory, too much on the server). Every frequency and every age is
admitted: a rare or late word is a word. A few common words Whitaker lacks are added (EXTRA), and a comparative or
superlative of an adjective it has where it lacks that degree (insipidior).

lemmas() gives the dictionary words a form can be of: two forms of one word share one.

Used by transcription/latin_words.py and bible_text/vulgate_beside.py; tested in tests/test_latin_words.py. Over 39 Latin works (13 November 2026) it
knew 89% of the words; most of the rest are names, abbreviations (lib., tit.) and words of the trades.
"""
import functools
import itertools
import re
import threading
import unicodedata

EXTRA = {"fuisse", "fuere", "necesse", "foret", "forent", "fieret", "fierent", "quot", "totidem", "sese"}
_local = threading.local()   # sqlite may be used only in the thread that opened it: a parser per thread (16-12:
                             # in the threads of ocr/ocr_plus.py every lookup failed and counted as "not a word")


def _whitaker():
    parser = getattr(_local, "parser", None)
    if parser is None:
        from whitakers_words.parser import Parser
        parser = _local.parser = Parser(database=True, frequency="Z", age="H")
    return parser


def norm(word: str) -> str:
    """The spelling Whitaker looks up: lower case, no ligatures, no long s, no accents."""
    w = word.replace("æ", "ae").replace("Æ", "Ae").replace("œ", "oe").replace("Œ", "Oe").replace("ſ", "s")
    w = "".join(c for c in unicodedata.normalize("NFD", w) if unicodedata.category(c) != "Mn")
    return w.lower()


@functools.lru_cache(maxsize=500_000)
def _known(w: str) -> bool:
    if w in EXTRA:
        return True
    if not re.fullmatch(r"[a-z]+", w):
        return False
    try:
        if len(_whitaker().parse(w).forms) > 0:
            return True
    except Exception:   # the parser raises on what it cannot take apart
        pass
    return _compared(w)


# a comparative or superlative and the endings of its positive: Whitaker has insipidus, not insipidior (W01193)
DEGREE = re.compile(r"(.{3,}?)(?:i(?:or|us|oris|ori|orem|ore|ores|orum|oribus|ora)"
                    r"|issim(?:us|a|um|i|ae|o|am|os|as|is|orum|arum|e))")


def _compared(w: str) -> bool:
    """Is w a degree of an adjective Whitaker has, its own forms left out?"""
    m = DEGREE.fullmatch(w)
    return bool(m) and any(_known(m.group(1) + e) for e in ("us", "is"))


def known(word: str) -> bool:
    """Is word (one word, as printed) a form of a Latin word?"""
    return _known(norm(word))


@functools.lru_cache(maxsize=200_000)
def _lemmas(w: str) -> frozenset:
    if not re.fullmatch(r"[a-z]+", w):
        return frozenset()
    try:
        forms = _whitaker().parse(w).forms
    except Exception:
        return frozenset()
    # the irregular words (esse, deus in one case) all have the number 0: told apart by what they mean
    return frozenset(a.lexeme.id or "; ".join(a.lexeme.senses or []) for f in forms for a in f.analyses.values())


def lemmas(word: str) -> frozenset:
    """The dictionary words (Whitaker's numbers) that word can be a form of; empty when it knows none."""
    return _lemmas(norm(word))


def long_s_word(word: str, s: str = "s") -> str | None:
    """word with the f that stands for a long s written s (s is "s" or "ſ"), or None: when word is known, has no such
    f, or more than one way makes a word. Was in transcription/latin_words.py; here since 16-12, for OCR+ as well."""
    if known(word):
        return None
    spots = [i for i, ch in enumerate(word[:-1]) if ch == "f"]
    if not spots or len(spots) > 4:
        return None
    for k in range(1, len(spots) + 1):
        hits = []
        for comb in itertools.combinations(spots, k):
            v = "".join(s if i in comb else ch for i, ch in enumerate(word))
            if known(v):
                hits.append(v)
        if hits:
            return hits[0] if len(hits) == 1 else None
    return None
