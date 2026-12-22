# Contents of the naslagwerken, rebuilt from the print

The contents of Kersten, *De gereformeerde dogmatiek*, redone (owner, 21-12: "Herdoe de … inhoudsopgave", then
"Doe deel 2"; 22-12: "Verwerk je ook dit alles met het oog op andere boeken?"):

| file | the site now (meta.json `toc`, source `naslag`) | new |
|---|---|---|
| `kersten-dogmatiek-1.toc.json` | 366 entries | 201: 23 chapters, levels 1–5, 10 headings not in the text |
| `kersten-dogmatiek-2.toc.json` | 241 entries, 109 of them at level 1 | 170: 11 chapters, levels 1–5, 9 headings not in the text |

(The work has two volumes: deel 2 ends with the last things and the register.)

The lists on the site come from the OCR's headings: levels that jump (a part of a chapter at level 1, "Van den
Heiligen Geest" above "Van God den Zoon"), many lines that only lead into Bible texts ("Hij weet wat op aarde
geschiedt:", "voor Zijn volk,"), whole sentences ("Een schrikkelijk oordeel heeft de Heere uitgesproken over de
steden …"), and headings missing ("Van Gods Besluit", "Kerk en Overheid", "DE EEUWIGE RAMPZALIGHEID EN
GELUKZALIGHEID").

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
- headings on the scan that the site's text lacks (the top line of a page, taken for a running head; once the end of
  a sentence, "heeft als vrucht | *de actieve heiligmaking.*"): `not_in_text`. Their entry points at the first line
  below them (`p146.1`). One printed line of deel 2 holds two headings ("*Naam* … *De Hel.*", p. 352): both are in
  the list, "De hel" above "Naam".

`toc` has the form of meta.json's `toc`: `[place, title, "bl. N", level]`, with a place (`p146.1`, page.line) as
anchor. The reader takes it as it is (tried in the browser with meta.json replaced: all chapters at the top, every
jump lands on its line, shown mid-screen as a place is). For the jump to the top of the screen and the chapter in
view, the build on the server marks those lines as headings (h-anchors) at these levels; `headings` gives per entry
its current anchor, if it has one, and `in_text`; the server's text should get the lines of `not_in_text` back.

Not in the lists: deel 2's "Register der voornaamste zaken" (after p. 363), which is not in the site's text.

## Rebuild

python3 with pymupdf and numpy; it downloads the pages and the scan from the site:

```bash
naslag/inhoud/run.sh kersten-dogmatiek-2 /tmp/k2
```

What is particular to a volume is in `inhoud/<work>.json`; `build.py` says what each key is.

## Another book

The tools take any naslagwerk of the site whose scan has a text layer (`meta.json`: `naslag.scan.pdf`; some works, such as
Bavinck's second edition, have no scan). Nothing in them is Kersten's but the measures, and those are scaled to each book's own
body text (`book.py`: the height of its lines and the width of a full line), and which scan holds which page comes
from `naslag.scan.at`. Tried on Bavinck, *Gereformeerde dogmatiek* deel 1 (1895; a page less than half Kersten's
size, OCR boxes taller than its letters, headings centred in roman): with a `<work>.json` of its chapters and
`"enum_levels": {"§": 2, "upper": 3}` it gives 52 of the 54 headings of its (proofread) contents, with the same
titles and levels; the two others are the preface (a chapter of `inhoud` too) and a heading that fills the whole
line (a `levels` entry).

## Checked: nothing to redo

The contents on the site of these agree with their print, entry for entry (title, page, level); `inhoud/<work>.json`
rebuilds them, for a check after a change on the server:

- `bavinck-gd-1` (owner, 22-12: as a trial): 54 of 54.
- `bavinck-gd-2` (owner, 22-12: "Bavinck GD deel 2"): 22 of 22. Its INHOUD has only the chapters and the §§, and the
  scan sets no other line apart (every centred line of its 570 pages is one of the 22); § 27 (86 pages) and § 28 (72)
  are parted only by numbered paragraphs without a title, as all of Bavinck's §§ in this edition. `missing.py`: no
  heading lacking in the text.

1. `naslag/inhoud/run.sh <work> <dir>`. Without `inhoud/<work>.json` it stops after three drafts in `<dir>`:
   - `inhoud.txt`: the printed INHOUD read from the scan (`inhoud.py`): `[title, page]`, and `[…, page, "group"]` for
     a centred line above the entries ("HOOFDSTUK II. PRINCIPIUM EXTERNUM"). The OCR's errors in the titles
     ("PRINcIPLUIL EXTERNTYAl") are to be put right on the scan, and a page of the print can be another page on the
     site, where the site joins pages (Bavinck's p. 140 is in its p. 139): the site's page counts.
   - `missing.txt`: lines of print that look like headings and are not in the text (`missing.py`). It finds 17 of the
     19 in Kersten (3 of them ones I had missed by eye); it misses a heading whose words open the text below it ("A. Het
     profetisch ambt." above "Het profetisch ambt van Christus is …"), and some of what it gives are OCR errors or
     lines that are in the text after all. Look at each on the scan.
   - `kinds.json`: each candidate with its kind (`classify.py`): `chapter`, `caps`, `right`, `center`, `side`,
     `runin`, or rejected (`-wrapped`, `-small`, `-leadin`, `-roman`, `-nomatch`).
2. Write `inhoud/<work>.json`: at least `inhoud` (the chapters, with the site's page); `missing` from the checked
   drafts; `enum_levels` where the numbering says the level (§, A., a.); `caps` for titles in capitals.
3. Run it again: `outline.txt` shows the contents with levels and kinds. Read the book where the levels are not
   clear from the print, and set them in `levels` (`"page.line": level`, 0 to leave out); `titles` for a title
   to set right, `split` for two headings on one line, `series` for a heading whose line runs on into a list.
4. Try it in the reader with meta.json's `toc` replaced (Playwright: route `…/<work>/meta.json`), and look at the
   jumps.

What the print of another book may do that these tools do not know: headings in bold, or in the margin beside the
text, or in small capitals at the start of a paragraph; a heading that fills the whole line in roman (only its
number tells it); running heads with the chapter's title (`missing.py` leaves out a line that comes back on three
pages or more, but `cands.py` does not look at them).
