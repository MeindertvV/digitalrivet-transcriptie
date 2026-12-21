# Contents of the naslagwerken, rebuilt from the print

The contents of Kersten, *De gereformeerde dogmatiek*, redone (owner, 21-12: "Herdoe de … inhoudsopgave", then
"Doe deel 2"):

| file | the site now (meta.json `toc`, source `naslag`) | new |
|---|---|---|
| `kersten-dogmatiek-1.toc.json` | 366 entries | 201: 23 chapters, levels 1–5, 10 headings not in the text |
| `kersten-dogmatiek-2.toc.json` | 241 entries, 109 of them at level 1 | 167: 11 chapters, levels 1–5, 6 headings not in the text |

The lists on the site come from the OCR's headings: levels that jump (a part of a chapter at level 1, "Van den
Heiligen Geest" above "Van God den Zoon"), many lines that only lead into Bible texts ("Hij weet wat op aarde
geschiedt:", "voor Zijn volk,"), whole sentences ("Een schrikkelijk oordeel heeft de Heere uitgesproken over de
steden …"), and headings missing ("Van Gods Besluit", "Van God den Vader", "Kerk en Overheid").

The new lists:

- level 1: the chapters of the book's own INHOUD (deel 1 scan 426, deel 2 scan 367), with their titles as printed
  there;
- below them the lines the print sets as headings: centred capitals ("V. De staten des Middelaars"), right-aligned
  italic ("Van den staat der verhooging"), an italic line of its own at the margin ("Het kosmologisch bewijs"), and
  the end of a sentence set apart on the right in italic ("Tenslotte komen wij tot | *de rechtvaardigmaking door het
  geloof.*"). Italic is measured on the scan (`slant.py`), as the site's text often lacks it. Where the typography
  is the same, the level follows what the text says the parts are (`levels` in `inhoud/<work>.json`, e.g. the
  humiliation and exaltation of the Mediator, "drie daden, n.l. de onderhouding, de medewerking en de regeering");
- left out: lines that only lead into Bible texts in small print, and items of a list in the text;
- headings on the scan that the site's text lacks (the top line of a page, taken for a running head): `not_in_text`.
  Their entry points at the first line below them (`p146.1`). One printed line of deel 2 holds two headings
  ("*Naam* … *De Hel.*", p. 352): both are in the list, "De hel" above "Naam".

`toc` has the form of meta.json's `toc`: `[place, title, "bl. N", level]`, with a place (`p146.1`, page.line) as
anchor. The reader takes it as it is (tried in the browser with meta.json replaced: all chapters at the top, every
jump lands on its line, shown mid-screen as a place is). For the jump to the top of the screen and the chapter in
view, the build on the server marks those lines as headings (h-anchors) at these levels; `headings` gives per entry
its current anchor, if it has one, and `in_text`.

Not in the lists: deel 2's "Register der voornaamste zaken" (after p. 363), which is not in the site's text.

Rebuild (python3 with pymupdf and numpy; downloads the pages and the scan from the site):

```bash
naslag/inhoud/run.sh kersten-dogmatiek-2 /tmp/k2
```

What is particular to a volume is in `inhoud/<work>.json` (the INHOUD, the headings not in the text, the titles of
the capitals, the levels and the lines left out; `build.py` says what each key is). Another volume gets such a file
and, if its scan's pages are not its printed pages plus 3, `OFF=<n>`.
