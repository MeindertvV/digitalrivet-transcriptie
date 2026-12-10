"""The languages of the translations, in one place (REFACTOR_PLAN.md step 69).

TRANSLATED is what translate.py makes, named as its prompts name them; the duplicates gate (common/dubbel.py) counts
a translation by it. LABELS is how the (Dutch) reader shows a language; other codes are shown as they are.
frontend/assets/zoeken.js has its own names, for the browser.
"""

TRANSLATED = {"en": "English", "nl": "Dutch"}
LABELS = {"nl": "Nederlands", "en": "Engels", "de": "Duits", "fr": "Frans", "oc": "Opera Calvini", "tcp": "EEBO-TCP",
          "tw": "Zelfde tekst", "vw": "Verzameld werk"}
# the texts set beside ours in the form of a translation that are no translation but a control text: the Opera Calvini
# (opera_calvini/write_site.py), EEBO-TCP (tcp_check/write_site.py), and a twin in the library: the same text in another
# work, or the collected work a work is part of (duplicates/twins.py); frontend/assets/lib/control.js says the same
CONTROL = ("oc", "tcp", "tw", "vw")
