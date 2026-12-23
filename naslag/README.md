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

1. `naslag/inhoud/run.sh <work> <dir>`. Without `inhoud/<work>.json` it stops after four drafts in `<dir>`:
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
   - `pages.json`: printed pages the site lacks (`pages.py`), below.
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

## Checked: titles and levels right, some pages not

Bavinck, *Gereformeerde dogmatiek* (1895–1901), deel 1 to 4 (owner, 22-12: "Bavinck GD deel 2", "Deel 3 en 4
controleren"): the contents on the site have the headings of the print, with their titles and levels, and no more:
deel 1 54 of 54, deel 2 22 of 22, deel 3 15 of 15, deel 4 13 of 13 in the text (its "Breedere inhoudsopgave" and
registers, from p. 530, are as printed too, checked on the scan: the tools do not read a register's two columns).
`missing.py` finds no heading lacking in their text, and every centred line of the scans is one of these headings:
the §§ of this edition are parted only by numbered paragraphs without a title (§ 27 of deel 2 runs 86 pages).
`inhoud/bavinck-gd-<n>.json` rebuilds them, for a check after a change on the server. Nothing to redo in the
contents, but 13 of their entries have a page one too low, for the reason below.

## Pages the site lacks

`missing-pages.json`: printed pages that are not on the site, in all works whose scan has a page list (owner, 22-12:
"Alle werken controleren"). `meta.json`'s `naslag.scan.at` has the pages before and after them, not them, and the
scan has them; the reader then gives the text on them the number of the page before, and shows the wrong scan beside
it. How: `inhoud/survey.py` finds them from the works' `meta.json` alone (of the site's 3,396 volumes, the 593 from
Internet Archive, Delpher, the Neo-Calvinism Research Institute, Project Gutenberg, Wikisource and the Bayerische
Staatsbibliothek, and five of each other source, whose texts come without a scan: 111 have a page list, and in 38
of them it lacks pages that the scan has); `inhoud/lacking.sh <work> <dir>` fetches
what `inhoud/pages.py` needs and runs it, which reads each page on the scan and looks for its text on the site. In
37 works, 409 pages are lacking:

| kind | pages | what it is |
|---|---|---|
| on the page before | 79 in 13 works | the Bavinck case: a chapter's first page, without a page number at its head; its text is on the site's page before, from `begins_at` on. Split there, page, scan and contents are right again: 93 entries of the contents have a page too low, listed in `contents` (Kuyper's *E voto* 40, *De leer der verbonden* 19, Bavinck GD 13, *Encyclopaedie* deel 2 7, *Revisie der revisie-legende* 6, …) |
| not on the site | 91 in 4 works | text the site does not have: Kuyper, *Encyclopaedie der heilige godgeleerdheid* deel 2, pp. 511–591 (and p. 510 and the top of p. 592: the site's "p. 510" is p. 592; it lacks the end of § 51 and §§ 52–64, see `note`); Kuyper, *E voto* pp. 357–362 (and p. 356 from its chapter heading: Zondag XIII, hoofdstuk IV); Scholten, *De leer der Hervormde Kerk* deel 2 pp. 182, 499, 544; Heppe, *Dogmatik* p. 109. All four are read again from the scan, in `herlees/` (below). |
| contents or register | 103 in 9 works | the printed table of contents (A. A. Hodge, Miller, Alexander, Schweizer) or register (Scholten, most of its pp. 647–729; Hodge, *Constitutional History* pp. 512–515), which the site leaves out or has only in part |
| elsewhere | 4 in 3 works | endnotes, which the site puts under the page that refers to them; nothing to do |
| blank | 132 in 21 works | an empty page, a plate, or a title page whose title the site has as the heading of the text after it (Warfield's essays: a title page and an empty page before each); nothing to do |

`at_slips` (6 small works of Bavinck, articles in parts in a periodical): 12 entries of `at` with a scan out of order,
mostly one the PDF does not have (*De navolging van Christus* p. 203 on scan 103 of 37); the right scan is the one
between the scans of the pages around it (p. 203 on scan 14, checked on the scan). In these works the site's page
numbers jump (pp. 43–47, 90–95, 184–193): those are the periodical's, and right.

Some pages `survey.py` gives are not looked at: where the scan has fewer pages than the print between two pages
(a leaf lacking in the scan, or the print skipping numbers: Schweizer, Warfield's *Lord of Glory*), which is no fault
of the site's. Kersten deel 1 and 2 lack none.

## Pages read again from the scan

`herlees/herlees.py` reads printed pages the site lacks from the scan (owner, 22-12: "Herlees de ontbrekende
bladzijden van de Encyclopaedie van de scan", then "… ook … van E voto" and "… van Scholten en Heppe"): Haiku over
the subscription (`claude -p`, as `cloud/run.py`; never the API) with `herlees/prompt.txt` (the book as printed: the
spelling of each of its languages, italics as `<i>`, Greek in Greek letters), from the scan's image with the PDF's
text layer beside it. It checks each reading against that layer, and puts right from the scan's layout what the
model does not always get right; its docstring and `tidy()` say how. Blocks, each [kind, text]: H a heading, C the
text going on from the page before, P a paragraph (whole, its broken words joined), N a footnote (its mark "1)" also
in the text; a note going on from the page before has none), Q a quotation set apart (a motto under a heading; its
reference a Q of its own), F a box of a diagram or a cell of a table (from the top down, left to right).

```bash
python3 naslag/herlees/herlees.py <work> <scan.pdf> <pages> <dir> [options]
```

`<pages>`: "510-592@524" (pp. 510–592 on scans 524 on) or "182@200,499@519". Options: `--book` what book it is
(for the prompt; by default a Dutch book of 1880–1910), `--upto`/`--from` for a last or first page the site has in
part, `--toc` for the headings that go in the contents, `--sentence-case` for headings in capitals that the site's
contents give in small letters, `--zoom` for pages in small type (the page's halves as well, twice as large),
`--note` for a remark checked by hand on the scan.

`herlees/kuyper-encyclopaedie-2-1.json`: Kuyper, *Encyclopaedie der heilige godgeleerdheid* deel 2, pp. 510–592
(scans 524–606), the end of § 51 and §§ 52–64: 83 pages, 174 blocks, some 30,000 words, one footnote (p. 571).
Read with `510-592@524 --upto "§ 65."`. For the site:

- Its p. 510 is the print's p. 592 from the heading of § 65 on. Of p. 592 only the first `lacking_blocks` (3) are
  lacking: the end of § 64, and the heading of chapter V ("HOOFDSTUK V." and its title), which the site's text
  leaves out, as all its chapter headings (also those of chapters III and IV here, pp. 518 and 554).
- `contents`: §§ 52–64 in the site's form, to go between § 51 (bl. 508) and § 65, whose page is bl. 592, not bl. 510.
- The scan's `at` gets pp. 510–592 on scans 524–606 (the site's "510" becomes 592).
- Checks: of the layer's words, the reading has 0.97 (the median) and at least 0.91 on every page but pp. 535, 539
  and 588 (0.83–0.88), whose layer garbles their Greek; those three are right on the scan. Tidied: 4 paragraphs that
  the print does not begin joined to the one before (pp. 520, 524, 529, 549), the first block of 5 pages made C, 2
  running heads left out, the headings as printed. `remarks`: p. 589 ends in "geworden," in print, and the reading
  has a full stop there; it is left as read (the reading is the script's), to be put right in the site's text.

`herlees/kuyper-e-voto-1.json`: Kuyper, *E voto Dordraceno* deel 1, pp. 356–362 (scans 366–372), Zondag XIII
chapter IV ("Heere"): 7 pages, 68 blocks, all but the first two lacking on the site (some 2,800 words). Read with
`356-362@366 --from "VIERDE HOOFDSTUK" --toc "HOOFDSTUK=2" --sentence-case`. For the site:

- Its p. 356 has the first two paragraphs of p. 356 (`lacking_from`: 2), and from its line 3 on p. 363 (Zondag XIV;
  `missing-pages.json` has that, with the contents' page of "Zondagsafdeeling XIV." and its "Eerste hoofdstuk.").
  The heading "VIERDE HOOFDSTUK.", its motto (Hand. 2: 36) and pp. 357–362 go in between.
- `contents`: "Vierde hoofdstuk." (bl. 356, level 2), after Zondag XIII's "Derde hoofdstuk." (bl. 349).
- The scan's `at` gets pp. 357–363 on scans 367–373.
- Checks: of the layer's words, the reading has 0.95–0.98 on every page; each page's paragraphs are the ones
  indented on the scan (two of them one short line, pp. 359 and 362); no remarks.

`herlees/scholten-leer-hervormde-kerk-2.json`: Scholten, *De leer der Hervormde Kerk* deel 2, pp. 182, 499 and 544
(scans 200, 519, 564): 3 pages, 8 blocks, some 800 words. Read with `182@200,499@519,544@564 --toc "^[IVXL]+\.=1"
--book "a Dutch book printed about 1860 (theology), with Latin, German and French quotations in its footnotes"`, and
again with `--zoom`; the file has the closer of the two readings of each page on the scan (p. 499 the zoomed one).
For the site:

- P. 182 is chapter VI's first page: its heading (one H) and the first lines of its first paragraph, which the
  site's p. 183 goes on with ("doch bleef, bij" / "gebrek aan wijsgeerige"). `contents`: "VI. DE BELIJDENIS VAN
  GODS VOLSTREKTE OPPERHEERSCHAPPIJ, OP PROTESTANTSCHEN BODEM GEHANDHAAFD TEGEN DE MISKENNING VAN HET
  SOCINIANISME." (bl. 182, level 1), between V (bl. 131) and VII (bl. 271).
- P. 499: three lines of the text (C, after the site's p. 498 "…en die derhalve de"), the end of a note from p. 498
  (N without a mark: "hominis arbitrio, p. 185: …") and the beginning of note 1) ("Wat Episcopius zegt: …"), which
  goes on on p. 500. The site's p. 500 lacks its first word: the print has "eene <i>noodzakelijkheid</i>", the site
  "noodzakelijkheid".
- P. 544: the text (C, ending in "souve-", which the site's p. 545 goes on with: "reiniteit") and the end of the
  note that the site's p. 543 breaks off in "Ro" (N without a mark: "mang: …", Romang).
- The scan's `at` gets pp. 182, 499, 544 on scans 200, 519, 564.
- Checks: of the layer's words, the reading has 0.95, 0.83 and 0.89. Below 0.85 on p. 499 for its small type and
  quotations in four languages; checked on the scan line by line, it has four slips, in `remarks` with the two of
  p. 544 (as "Charakteristik" for the print's "Characteristik", "meespreken" for "meêspreken"; italics), left as
  read. Author's names in spaced letters are not in `<i>`, as on the site.
- Scholten's register (most of pp. 647–729, "contents or register" in `missing-pages.json`) is not read again: the
  site leaves registers out.

`herlees/heppe-dogmatik-1.json`: Heppe, *Die Dogmatik der evangelisch-reformirten Kirche*, p. 109 (scan 121): 30
blocks, some 220 words. Read with `109@121 --zoom --book "a German book printed in 1861 (theology), whose pages quote
Latin sources"`. For the site:

- The page has two lines of the text (C: "pro salute eorum … repugnet,"), between the site's p. 108 ("…quartum de
  missione Christi") and p. 110 ("et viris magnis…"), and under the notes' rule Beza's chart "Summa totius
  Christianismi": 29 F, a box each, from the top down and from left to right, the last its line under the chart ("O'
  altitudo iudiciorum Dei! … Rom. 2, 36."). The chart is the end of the footnote "* Im supralapsarischen Sinne stellt
  am vollständigsten Beza den ordo rerum decretarum … in folgender Weise dar:", which the site has on its p. 110:
  it goes after that note. A chart of boxes and lines is not text: the boxes in this order, as the note's lines,
  keep its words; the scan beside it shows the chart.
- The scan's `at` gets p. 109 on scan 121.
- Checks: of the layer's words, the reading has 0.87. On the scan, one slip: "multantis" for the print's
  "mulctantis" ("mul-ctantis"), in `remarks`, left as read; "Chrito" and "pollutuio" are as printed.
