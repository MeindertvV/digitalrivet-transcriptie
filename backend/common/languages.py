"""The languages of the translations, in one place (REFACTOR_PLAN.md step 69).

TRANSLATED is what translate.py makes, named as its prompts name them; the duplicates gate (common/dubbel.py) counts
a translation by it. LABELS is how the (Dutch) reader shows a language; other codes are shown as they are.
frontend/assets/zoeken.js has its own names, for the browser.
"""

import re

TRANSLATED = {"en": "English", "nl": "Dutch"}
LABELS = {"nl": "Nederlands", "en": "Engels", "de": "Duits", "fr": "Frans", "oc": "Opera Calvini", "tcp": "EEBO-TCP",
          "tw": "Zelfde tekst", "vw": "Verzameld werk", "vul": "Vulgaat", "kt": "Kritische tekst"}
# the prints of Tremellius and Junius, each beside the print of 1603 (W99009; bible_text/junius_site.py PRINTS)
LABELS |= {"jt80": "Londen 1580", "jt90": "Genève 1590", "jt03": "Hanau 1603", "jt73": "Zürich 1673"}
# the texts set beside ours in the form of a translation that are no translation but a control text: the Opera Calvini
# (opera_calvini/write_site.py), EEBO-TCP (tcp_check/write_site.py), and a twin in the library: the same text in another
# work, or the collected work a work is part of (duplicates/twins.py), and the Vulgate beside another Latin Bible
# (bible_text/vulgate_beside.py), and the critical text of the same Bible (bible_text/junius_site.py);
# frontend/assets/lib/control.js says the same
CONTROL = ("oc", "tcp", "tw", "vw", "vul", "kt", "jt80", "jt90", "jt03", "jt73")
# an old translation by a person, proofread (old_translations/texts.py; owner, 14-12): <language>-<translator>, en-allen.
# A translation in the reader, with its own label and who made it (meta.json translations[code].hist), but no language
# of the site: not in the start page's lists and search, not kept as the reader's language for other works
HISTORICAL = re.compile(r"[a-z]{2}-(?!lezen$)[a-z0-9]+")


def historical(code: str) -> bool:
    return bool(HISTORICAL.fullmatch(code or ""))
