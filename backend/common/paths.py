"""Where everything lives. Every script imports its folders from here, so a move is one edit.

data/<work>/            one folder per work (W06290_Rivet_…_1634), named after its PDF:
  book.xml book.json    the transcription (transcription/transcribe.py)
  ocr_layer/            the PDF's own OCR as book.xml, untranscribed (ocr/ocr_naar_xml.py)
data/_library/          the answers Haiku was paid for that belong to no single work (library(), below)
rag_index/ (next to data/)  the passages of the translations and their vectors, for the search on meaning (semantic_search/)
phrase_index/ (next to data/)  the text of every edition with the place of every word (phrase_search/)
"""

import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
PROMPTS = BACKEND / "prompts"
KEYS = BACKEND / "keys"
LOGS = BACKEND / "logs"
FRONTEND = BACKEND.parent / "frontend"
PILOT = BACKEND / "contents" / "reviewed"   # <work>/structuur.json: the reviewed contents lists (contents/structure.py reads them first)
if sys.platform == "win32":
    DATA = Path("E:/DigitalRivetSSD/backend/data")   # on the SSD; backend/data is a junction to it
    PDF_DIR = Path("E:/PRDL_pdfs")
    TESSDATA = Path("E:/tessdata")                   # lat.traineddata for PyMuPDF's Tesseract
else:                                                # the Linux server: /data/prdl/DigitalRivet
    DATA = BACKEND / "data"
    PDF_DIR = FRONTEND / "pdfs"                      # symlink to /data/prdl/pdfs
    TESSDATA = Path("/data/prdl/tessdata")
if os.environ.get("PRDL_DATA"):                       # elsewhere: a copy of some books, for tests and trial runs
    DATA = Path(os.environ["PRDL_DATA"])
if os.environ.get("PRDL_PDFS"):                       # elsewhere: the PDFs of a work order (ops/cloud/werk_taken.py)
    PDF_DIR = Path(os.environ["PRDL_PDFS"])
RAG = DATA.resolve().parent / "rag_index"            # next to the data: the passages and their vectors (semantic_search/)
if os.environ.get("RAG_INDEX"):                      # elsewhere: the search service's container (semantic_search/serve.py)
    RAG = Path(os.environ["RAG_INDEX"])
PHRASES = Path(os.environ.get("PHRASE_INDEX") or DATA.resolve().parent / "phrase_index")   # text.db: where every word stands (phrase_search/)
# OCR layers made on the PC (ops/night/ocr_layers_pc.py) wait here until ops/night/ocr_layers.py takes them in
OCR_INBOX = Path(os.environ.get("PRDL_OCR_INBOX", "/data/prdl/ocr_inbox"))
# transcription/reread.py: a page read again waits here, beside its book, until it is judged the better reading
REREAD = Path(os.environ.get("PRDL_REREAD", "/data/prdl/reread"))
OPERA = Path("/data/prdl/opera_calvini")              # the Opera Calvini's own tree, outside the books (opera_calvini/)
OPERA_PDFS = OPERA / "pdfs"                          # the tomes as scanned
OPERA_DATA = OPERA / "data"                          # what the steps of opera_calvini/ make of them
OPERA_TOMES = OPERA_DATA / "tomes"                   # extract.py: the text of each tome (t<NN>.json.gz)
OPERA_ALIGNED = OPERA_DATA / "al_blocks"             # align.py's out folder, with the cache of the tomes' words
OPERA_COMPARED = OPERA_DATA / "cmp_blocks"           # compare.py's out folder, as write_site.py read it
OPERA_CHECK = OPERA_DATA / "check"                   # what holds of the scan check: oc_fixes.json, verdicts.json, confusions.json
OPERA_CHOICE = OPERA_DATA / "check_choice"           # check_haiku.py run --choice: its items and results
TCP_SRC = Path("/data/prdl/tcp/xml")                 # the EEBO-TCP texts as fetched (tcp_check/fetch.py): <TCP id>.xml
REFERENCE_SRC = Path("/data/prdl/naslag/src")       # the reference works' scans as fetched (reference_works/fetch_pdfs.py)
LATER_LATIN_SEARCH = Path("/data/prdl/testset/work/latijn_1700_1880")   # the search for Latin works of 1701-1880: resultaten/*.jsonl, pdfs/ as downloaded
LATER_LATIN_SRC = Path("/data/prdl/latijn_1880/src")   # their scans once numbered (later_latin/add_scans.py), hard-linked into PDF_DIR
LATER_LATIN_CATALOG = BACKEND / "later_latin" / "works.json"   # their catalogue: W10001 and on (later_latin/catalog.py)
LATER_LATIN_NAMES = BACKEND / "later_latin" / "auteursnamen.csv"   # one man, one name: PRDL's form -> the workbook's (catalog.read_names)
LATER_LATIN_MILL = BACKEND / "later_latin" / "molen.json"   # PRDL's search to the library in numbers (catalog.mill(), the sankey)
NORMEN = BACKEND / "normen"   # the authority files (owner, 16-12): persons, printers, places, prints' numbers, roles, genres (normen/README.md)
NORMEN_WORK = Path(os.environ.get("PRDL_NORMEN_WORK", "/data/prdl/testset/work/normen"))   # what the services answered (cache/), doubts, samples
RESEARCH_NETWORK = Path(os.environ.get("PRDL_RESEARCH_NETWORK", "/data/prdl/testset/work/onderzoek_artikelen/kanten.tsv"))   # who the research texts about one library author cite (netwerk.py): the modern arrows of sitebuild/build_invloed.py
CITATEN_LOOP = Path(os.environ.get("PRDL_CITATEN_LOOP", "/data/prdl/testset/work/citaten_lus"))   # the rounds of reference_texts/citaten.py: a sample, its hits and what was looked at
AUTHORS_JS = FRONTEND / "assets" / "lib" / "authors.js"   # the Dutch and Latin names of the authors (NAMES by hand, READ by Haiku): reference_texts/citaten.py reads them as data
STAMBOOM = Path(os.environ.get("PRDL_STAMBOOM", "/data/prdl/Stamboom"))   # the pedigree of theologians: its Wikidata matches of PRDL authors (normen/personen)
TEXT_VERSIONS = DATA / "_library" / "versies.json"   # per work every version of its text and translations, with the date it came (sitebuild/build_versies.py)
SITE_VERSIONS = FRONTEND / "data" / "versies"   # <W0xx>.json: the date and version of each work's text, for the reader and citing
MELDINGEN = Path(os.environ.get("PRDL_MELDINGEN", "/data/prdl/meldingen"))   # what readers send: fout-*.jsonl, leeg-*.jsonl (ops/meld/)
SITE_OPEN = FRONTEND / "data" / "open"   # the catalogue as open data: werken.csv, drukken.csv, auteurs.csv, catalogus.json, the zip (sitebuild/build_opendata.py)
SITE_IIIF = FRONTEND / "data" / "iiif"   # <W0xx>.json: per print the IIIF manifests of its copies, at the libraries that scanned them
SITE_NORMEN = FRONTEND / "data" / "normen"   # <W0xx>.json and index.json: the authority files for the work's page (sitebuild/build_normen.py)
REFERENCE_TEXT_SRC = Path("/data/prdl/naslag")   # <work>/src/: the proofread texts of the naslagwerken as fetched (reference_texts/fetch.py)
NEOCALVINISM_DATA = Path("/data/prdl/neocalvinism/data")   # <author>/<id>/: toc.html, ch###.html, scan.pdf of sources.neocalvinism.org as fetched for the selection (/data/prdl/neocalvinism/tools/fetch_nc.py)
DBNL_KB_ZIP = REFERENCE_TEXT_SRC / "dbnl_kb" / "xml_pd.zip"   # the KB's dataset of the DBNL's public-domain titles: <title>_01.xml, the TEI of each (reference_texts/fetch.py)
DUTCH_WORDS = REFERENCE_TEXT_SRC / "woordenlijst" / "opentaal-wordlist.txt"   # the words of today's Dutch (OpenTaal), for reference_texts/wordlist.py
LEXICON_SRC = REFERENCE_TEXT_SRC / "lexicon" / "src"   # the Greek and Hebrew word lists as fetched (reference_texts/lexicon.py)
LEXICON = REFERENCE_TEXT_SRC / "lexicon" / "lexicon.json"   # their dictionary of the naslag reader: {"grc"|"he"|"hep": {key: [[lemma, meaning, source]]}}
SITE_LATIN_WORDS = FRONTEND / "data" / "words"   # the site's Latin lexicon, <prefix>_.json {"f": {form: …}}: which words of a reference text are Latin
SITE_EDITIONS = FRONTEND / "data" / "editions"   # the reader's editions: where reference_texts/citations.py finds a cited page
RESEARCH_SITE = FRONTEND / "data" / "onderzoek"   # the research library on the site (sitebuild/build_onderzoek.py)
SITE_WORKS = FRONTEND / "data" / "works.json"   # the catalogue of the site, for the same
REFERENCE_TEXT_SITE = FRONTEND / "data" / "naslag"   # index.json and <work>/<unit>.json: the naslagwerken on the site (sitebuild/build_naslag.py)
NASLAG_PDF = PDF_DIR / "naslag"   # <work>-<n>.pdf: the scans of a naslagwerk laid out beside them (reference_texts/ocr_layout.py)
NASLAG_PDF_URL = "pdfs/naslag"   # the same on the site, from its root
BIBLE_SRC = Path("/data/prdl/bijbel/src")           # the Bible's texts as fetched (bible_text/fetch.py)
BIBLE_TEXT = FRONTEND / "data" / "bible"            # <book 0..65>/<chapter>.json: the verses in five versions (bible_text/build.py)
JUNIUS_SITE = FRONTEND / "data" / "junius"          # the critical Tremellius-Junius (bible_text/junius_site.py)
JUNIUS_CRITICAL = Path("/data/prdl/testset/work/jtbijbel/krit")   # junius_prints.py's folder of the critical text: edition/, notes/
SV_JT = Path("/data/prdl/bijbel/sv_jt")             # the Statenvertaling and Tremellius-Junius compared (bible_text/sv_jt.py)
SV_JT_SITE = FRONTEND / "data" / "sv_jt"            # the study on the site (sitebuild/build_sv_jt.py)
INTERLINEAR_SITE = FRONTEND / "data" / "interlinear"   # <work>/<lang>/: the reader's interlinears (sitebuild/build_interlinear.py)
BIBLE_BOOK_OVERRIDES = BACKEND / "contents" / "bible_books_overrides.tsv"   # a work's Bible books where the catalogue errs
VERSIFICATION = BACKEND / "references" / "versification.json"   # the numberings, in the repo (bible_text/build.py --table)
GOLD = BACKEND / "eval" / "gold"                    # what was judged by hand, in the repo: the measure of a step
# the commentaries' places as judged on 30-11-2026 (600 of 120 works): sitebuild/check_places.py --gold holds a register against them
COMMENTARY_PLACES_GOLD = GOLD / "commentaries" / "places_2026-11-30.json"


def ocr_layer(work: str) -> Path:
    """data/<work>/ocr_layer/: book.xml, book.json, pdf_boxes.json from the PDF's OCR (ocr_naar_xml.py)."""
    return DATA / work / "ocr_layer"


def bible_books_of(folder: Path) -> Path:
    """data/<work>/bible_books.json: the Bible books a commentary volume treats (contents/bible_books.py); the
    catalogue (sitebuild/build_frontpage.py) takes them over Haiku's."""
    return folder / "bible_books.json"


def ocr_formatted(work: str) -> Path:
    """data/<work>/ocr_layer/formatted/: pages/ and raw/ cleaned by a text model (ocr/ocr_plus.py, OCR+)."""
    return ocr_layer(work) / "formatted"


ROOT = BACKEND.parent   # this checkout

# --- beside the code and outside git: what is kept between runs ---
# Each takes the checkout it belongs to, ROOT unless given. A build script in sitebuild/ passes the folder above
# it, as it always took its folders from where it stands: tests/golden/site.py runs copies of them in a small
# tree of their own, with a cache and title pages of its own.


def build_cache(root: Path = ROOT) -> Path:
    """.build_cache/: the workbook as read, word counts, page counts, the register per book, the duplicates scan.
    All of it can be made again without a model; what was paid for is in library()."""
    return root / ".build_cache"


def library() -> Path:
    """data/_library/: what a model was paid for and belongs to no single work, kept with the books so that the
    backup has it (REFACTOR_PLAN.md step 70; it was in .build_cache/). Its name is no work number, so no script takes
    it for a work."""
    return DATA / "_library"


def reference_texts() -> Path:
    """data/_naslag/<work>/: the naslagwerken read from their proofread text (reference_texts/): deel<N>.json, and the
    Latin that Haiku translated (latijn.json). Its name is no work number, so no script takes it for a work."""
    return DATA / "_naslag"


def research() -> Path:
    """data/_onderzoek/<part>.json: the research on Reformed orthodoxy, its authors and their works with a link, no
    text (owner, 14-12: "Maak een bibliotheek voor alles wat de gereformeerde orthodoxie op een bepaalde manier
    verwerkt"); sitebuild/build_onderzoek.py puts it on the site."""
    return DATA / "_onderzoek"


def genre_answers() -> Path:
    """Subject and kind of every work as Haiku read them: subjects/genre_haiku.py writes it, the catalogue, the
    commentary contents and the duplicates scan read it."""
    return library() / "haiku_genres.json"


def loci_answers() -> Path:
    """The locus Haiku read at each heading: subjects/loci_haiku.py writes it, the register reads it."""
    return library() / "loci_haiku.json"


def synopsis() -> Path:
    """The disputations of the Leiden Synopsis (W06042) and their loci: subjects/synopsis.py writes it, the register reads it."""
    return library() / "synopsis.json"


def rbo() -> Path:
    """data/_library/rbo/: reformedbooksonline.com as subjects/rbo.py fetched it (raw/, its WordPress pages) and read
    it (entries.json); the front page reads the entries. Not paid for, but the site changes: fetched again it is another."""
    return library() / "rbo"


def rbo_loci(home: Path = ROOT) -> Path:
    """Which locus of the register each subject of reformedbooksonline.com is (subjects/rbo.py), by hand."""
    return home / "backend" / "subjects" / "rbo_loci.tsv"


def titlepages(root: Path = ROOT) -> Path:
    """The typeset title pages, beside the checkout (/data/prdl/Titelpage maker/PRDL_titlepages): the reader's."""
    return root.parent / "Titelpage maker" / "PRDL_titlepages"


def titlepages_cli(root: Path = ROOT) -> Path:
    """What titlepages/make.py makes, beside the reader's (/data/prdl/Titelpage maker/PRDL_titlepages_cli), to look at
    before they go there."""
    return titlepages(root).with_name("PRDL_titlepages_cli")


# --- the gate against writing from another checkout (REFACTOR_PLAN.md P4) ---
# In the dev copy backend/data and frontend/data link to the live ones: a script run there would write in the live
# data with code that is not live. Every script that writes books asks first.

WRITE_LIVE = "PRDL_WRITE_LIVE"   # =1: write anyway


def checkout_of(path: Path) -> Path | None:
    """The checkout a path lies in once resolved (the first folder above it with backend/, PRDL/ and .git), or None."""
    path = Path(path).resolve()
    return next((p for p in (path, *path.parents)
                 if (p / "backend").is_dir() and (p / "PRDL").is_dir() and (p / ".git").exists()), None)


def refuse_foreign(*places: Path) -> None:
    """Stop the script if one of the places it is about to write in lies in another checkout than this code's: from
    the dev copy, the live data. A copy elsewhere (PRDL_DATA, a test's folder) lies in none and passes;
    PRDL_WRITE_LIVE=1 lets the run write anyway."""
    if os.environ.get(WRITE_LIVE) == "1":
        return
    for place in places:
        home = checkout_of(place)
        if home is not None and home != ROOT:
            sys.exit(f"{place} is the data of {home}, not of this checkout ({ROOT}): run it there, "
                     f"or on a copy (PRDL_DATA), or with {WRITE_LIVE}=1")


# --- the files of the duplicates (backend/docs/DUBBELEN.md), below a checkout ---
# The gate (common/dubbel.py) reads them in the checkout that owns the books (owner()), the scan (duplicates/scan.py)
# writes them in its own: two bases, kept as they were.


def owner() -> Path:
    """The checkout that owns the books: the one whose backend/data DATA is (the dev copy links its backend/data to
    the live one), else this one (DATA is a copy elsewhere, PRDL_DATA)."""
    found = DATA.resolve().parents[1]
    return found if (found / "backend").is_dir() and (found / "PRDL").is_dir() else ROOT


def duplicate_candidates(home: Path = ROOT) -> Path:
    """The candidate pairs of the last scan (duplicates/scan.py)."""
    return home / "backend" / "enrich" / "dubbelen_kandidaten.csv"


def duplicates_seen(home: Path = ROOT) -> Path:
    """The works whose text the last full scan read, with their PDF: what is new for the gate."""
    return home / "backend" / "enrich" / "dubbelen_gezien.txt"


def twin_figures(home: Path = ROOT) -> Path:
    """The candidate pairs with both sides transcribed, compared word for word (duplicates/twins.py)."""
    return home / "backend" / "enrich" / "tweelingen_woorden.csv"


def twin_forms(home: Path = ROOT) -> Path:
    """Per pair of twins the word pairs that are an abbreviation or a long s read as f (duplicates/twins.py), and the
    table of all of them (enrich/tweelingen_vormen.tsv, read by enrich/vormen.py)."""
    return build_cache(home) / "dubbelen" / "tweelingen"


def forms_table(home: Path = ROOT) -> Path:
    return home / "backend" / "enrich" / "tweelingen_vormen.tsv"


def abbreviations_list(home: Path = ROOT) -> Path:
    """Every abbreviated word form of the transcriptions with what it stands for (enrich/vormen.py)."""
    return home / "backend" / "enrich" / "afkortingen.tsv"


def f_s_list(home: Path = ROOT) -> Path:
    """Words in which f and s are read for one another (enrich/vormen.py)."""
    return home / "backend" / "enrich" / "f_s_woorden.tsv"


def same_text_index(home: Path = ROOT) -> Path:
    """The sampled shingles of every transcribed work, for the probe of a transcription (common/same_text.py; written
    by duplicates/scan.py)."""
    return build_cache(home) / "dubbelen" / "_zelfde_tekst.npz"


def same_text_stops(home: Path = ROOT) -> Path:
    """The works whose transcription stopped: their text is another's (common/same_text.py, transcribe.py):
    werk;zelfde_als;gevonden;woorden;geschat;woorden_ander;proef;datum. The gate holds them, twins.py merges them."""
    return home / "backend" / "enrich" / "transcriptie_gestopt.csv"


def merges(home: Path = ROOT) -> Path:
    """The works the site shows as one: werk;hoort_bij;reden (duplicates/twins.py, read by build_frontpage.py)."""
    return home / "backend" / "enrich" / "samenvoegen.csv"


def duplicate_decisions(home: Path = ROOT) -> Path:
    """The owner's decisions on the screen of duplicates/screen.py."""
    return home / "PRDL" / "dubbelen_besluiten.csv"


def held_duplicates(home: Path = ROOT) -> Path:
    """The fixed list of step 0: works the gate holds as duplicates when there are no candidates."""
    return home / "backend" / "transcription" / "vasthouden_dubbel.tsv"


def titlepage_titles(home: Path = ROOT) -> Path:
    """Main title and subtitle of a work as its set title page has them (titlepages/titles.py, read by
    build_frontpage.py)."""
    return home / "backend" / "enrich" / "titelpagina_titels.tsv"


def no_translate(home: Path = ROOT) -> Path:
    """Works translate.py does not translate: each is the same book as another work, whose reading edition is."""
    return home / "backend" / "translation" / "niet_vertalen.tsv"


def special_layout(home: Path = ROOT) -> Path:
    """Works with a layout the transcription prompt is not made for (columns, a table, notes beside the text)."""
    return home / "backend" / "transcription" / "special_layout.tsv"


# --- the claude command, for the subscription (common/via_claude.py) ---
CLAUDE_LOCAL = Path.home() / ".local" / "bin" / ("claude.exe" if os.name == "nt" else "claude")   # the native installer's
# The desktop app on Windows is an MSIX package: outside the app its %APPDATA% lives under Packages\Claude_*.
CLAUDE_DESKTOP = (r"%APPDATA%\Claude\claude-code\*\*\claude.exe",
                  r"%LOCALAPPDATA%\Packages\Claude_*\LocalCache\Roaming\Claude\claude-code\*\*\claude.exe")
# --- the agy command (Antigravity CLI), for Google's models on the subscription (common/llm.agy_command) ---
AGY = Path(os.environ.get("AGY") or Path.home() / ".local" / "bin" / ("agy.exe" if os.name == "nt" else "agy"))
