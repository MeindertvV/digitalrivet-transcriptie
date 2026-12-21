# Contents of the naslagwerken, rebuilt from the print

`kersten-dogmatiek-1.toc.json`: the contents of Kersten, *De gereformeerde dogmatiek* deel 1
(lezen?naslag=kersten-dogmatiek-1), redone (owner, 21-12: "Herdoe de … inhoudsopgave"). The list on the site
(meta.json `toc`, source `naslag`) has 366 entries from the OCR's headings: levels that jump (a chapter part at
level 1, "Van den Heiligen Geest" above "Van God den Zoon"), many lines that only lead into Bible texts ("Hij weet
wat op aarde geschiedt:", "voor Zijn volk,"), and no "Van Gods Besluit" or "Van God den Vader" at all.

The new list has 196 entries:

- level 1: the 23 chapters of the book's own INHOUD (scan 426, after p. 421), with their titles as printed there;
- below them the lines the print sets as headings: centred capitals ("I. De noodzakelijkheid van den Middelaar"),
  right-aligned italic ("§ 2. De inspiratie der Heilige Schrift"), an italic line of its own at the margin
  ("Het kosmologisch bewijs"). Italic is measured on the scan (`slant.py`), as the site's text often lacks it.
  Where the typography is the same, the level follows what the text says the parts are
  (`kersten-dogmatiek-1.ovr.json`, e.g. "drie daden, n.l. de onderhouding, de medewerking en de regeering");
- left out: lines that only lead into Bible texts in small print, and items of a list in the text;
- 10 headings are on the scan but not in the site's text (the top line of a page, taken for a running head):
  `not_in_text`. Their entry points at the first line below them (`p146.1`).

`toc` has the form of meta.json's `toc`: `[place, title, "bl. N", level]`, with a place (`p146.1`, page.line) as
anchor. The reader takes it as it is (tried in the browser with meta.json replaced: 23 chapters, every jump lands on
its line, shown mid-screen as a place is). For the jump to the top of the screen and the chapter in view, the build
on the server marks those lines as headings (h-anchors) at these levels; `headings` gives per entry its current
anchor, if it has one, and `in_text`.

Rebuild (python3 with pymupdf and numpy; downloads the pages and the scan from the site):

```bash
naslag/inhoud/run.sh kersten-dogmatiek-1 /tmp/k1
```

`build.py` holds what is particular to this volume (the INHOUD, the headings not in the text); for another volume
those and an `.ovr.json` are made anew.
