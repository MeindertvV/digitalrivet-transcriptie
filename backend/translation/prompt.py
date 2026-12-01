"""The prompts of the translation as they are sent: the text in prompts/ with the language, the book and the
glossary filled in. translate.py (paragraphs, running heads) and translate_toc.py (contents lists) take them here,
so the three ask for the same words.

How to translate and which words to use follow one authority (owner, 25 November 2026): the Synopsis Purioris
Theologiae, Latin text and English translation (ed. Te Velde, Van den Belt and others, translated by R.A. Faber;
Brill, 2014-2016), disputations 1-42. Its way (each author's tone kept, recurring terms rendered the same
everywhere) is in prompts/translate.txt, with the owner's corrections after the first trial: reasonably close, not
as close as possible; a sentence that runs well matters more than closeness; no word that only looks like the Latin
one where the language has a better. Its renderings, counted per thesis with Latin and English side by side
(1,476 theses), are in prompts/glossary_en.txt, and prompts/glossary_nl.txt gives the Dutch for the same terms
(tests/test_translation_prompt.py holds the two lists to the same terms). The authority is for the translation
itself, not for how it is shown: the tags, the references as printed and the Greek in square brackets stay ours.
"""
from pathlib import Path

from common.languages import TRANSLATED
from common.paths import PROMPTS


def filled(prompt: Path, lang: str, about: str, glossary: Path | None = None) -> str:
    """`prompt` with {language}, {about} and {glossary} filled in (the glossary of `lang` unless one is given)."""
    words = (glossary or PROMPTS / f"glossary_{lang}.txt").read_text(encoding="utf-8").strip()
    return (prompt.read_text(encoding="utf-8").replace("{language}", TRANSLATED[lang]).replace("{about}", about)
            .replace("{glossary}", words))
