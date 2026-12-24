# Transcription in the cloud (a minimal copy of DigitalRivet's transcription step)

The only job here: the works of `works.tsv` (scanned Latin books, 16th–17th c.) through the steps of `cloud/run.py`
(transcription, failed pages again, OCR line check, contents, English translation), and push the results. The owner's rules:

- **Haiku only.** Every step runs `claude -p --model haiku` (`--via claude`, the subscription). Never Sonnet or
  Opus, never `--model`, never the API (`ANTHROPIC_API_KEY` is removed from the run). You do not read or transcribe
  pages yourself: the script does.
- Do not change the prompt or the code in `backend/`. If something breaks, stop and report it.
- The printed verse sign is a plain `v` (the prompt says so).

## Run

```bash
pip install -r requirements.txt -r requirements-interlinear.txt   # the second list for step 6
python cloud/run.py --shard 0 --of 1 --workers 4 --base "$PDF_BASE"
```

Run it in the background and keep it going; it pushes each finished work to the branch `results-<shard>`.
It stops by itself when the subscription's usage limit is reached; report how many works and pages were done.
Check first with `--limit 1` that a work comes through (book.json in out/<work>/, pages ok in its transcribe.log).
More shards (`--shard i --of N`) or more `--workers` only while pages stay ok and nothing hits a rate limit.

The list (10-12): `works.tsv` holds the works with only an OCR layer that are free to transcribe, plain ones first, then
columns, then heavy margin notes, the smallest first. `run.py` reads the works of `profile_works.tsv` with `--profile` by
itself, and fetches the OCR layer of the works of `layer_works.tsv` (their PDF has no text) from `$PDF_BASE/ocr_layers/`.

A second session on shards that already run (owner, 1-12: more of the weekly credit): the same `--shard i --of N`
with `--reverse`. It works each shard from the bottom up and pushes to the same `results-<shard>`; before every work
it takes the other session's pushes, so the two meet in the middle and stop there.

## DeepSeek at Sail (owner, 18-12: "Transcribeer zo snel mogelijk", "Doe dit via een cloud sessie")

The works of `sail_works.tsv` (plain works without a transcription, the smallest first) are read by DeepSeek V4.1
Flash in batch at Sail Research, not by Haiku: `transcribe.py --via sail` (`backend/common/via_sail.py`). This is the
one exception to "Haiku only" above, on the owner's word, for every step that asks a model. The key is `SAIL_API_KEY` in the environment of the session;
it is never written to a file or to git. Without it the run stops at once.

```bash
uv venv -p 3.14 .venv && . .venv/bin/activate && uv pip install -r requirements.txt   # Python 3.14, as on the server
python cloud/run.py --via sail --shard 0 --of 4 --base "$PDF_BASE"
```

Python 3.14 is needed: `backend/` is the server's code, and on 3.13 it fails at import (an annotation in
`pdf_source.py`, 18-12). `run.py` refuses an older Python.

It pushes each work to the branch `results-sail-<shard>`, which the server takes in every hour. The whole pipeline runs (owner, 18-12: "voortaan ook altijd zw-compressie en wat er hoort bij de pijplijn"): a PDF
without a text layer first gets its OCR layer (Tesseract, as `cloud/ocr.py`; pushed with the work), then the
transcription, the failed pages once more, the OCR line check, the contents and the English translation (also
DeepSeek at Sail: owner, 18-12, "alles via Deepseek sail"; the subscription is not used) and the interlinear links.
Black and white follows on the server: its
desk gives the newly transcribed works first. A work of `profile_works.tsv` is left out. Sail fails many requests
("task failed during processing"): `run_sail` sends such a page again, up to three rounds; a page that stays failed
is in `failed.txt` and goes again in step 2. Most of the time is waiting for Sail, so more shards (other sessions,
`--shard i --of N`) make it faster; each work's pages go as batches of 40. The run stops when Sail refuses for lack of
credit (402): report how many works and pages were done, and the cost (the sum of `cost_usd` in `out/*/raw/*.json`).
Check first with `--limit 1` that a work comes through (book.json in out/<work>/, "ok" pages in its transcribe.log).

### The round of $100 without translation (owner, 19-12: "Start een pijplijn ronde, zonder vertaling, voor 100 dollar")

The works of `ronde_works.tsv`: plain works without a transcription on the server, ranked by the influence of their
author. The server keeps that list up to date (its `testset/work/ronde100/lus.py`): as room comes free on its disk it
fetches the next scans from the libraries and pushes the longer list to main. So a shard does not stop when its works
are done: with `--follow` it takes main again every ten minutes and goes on with the new ones.

```bash
python cloud/run.py --via sail --no-translate --follow --budget 10 --tag ronde --shard 0 --of 10 --list ronde_works.tsv --base "$PDF_BASE"
```

- `--no-translate`: no English translation, and so no interlinear links (the owner's word for this round). The
  OCR layer, the transcription, the failed pages again, the OCR line check and the contents run as above.
- `--budget 10`: ten shards of $10. A shard begins no new work once the works on its branch cost $10 (the sum of
  `cost_usd` in `out/*/raw/*.json`; a restart counts what the branch already has).
- `--follow`: the works are shared out by name, so a list that grows keeps each work in one shard. It stops at its
  budget, when Sail refuses for lack of credit (402), or after 48 hours without a new work. "waiting for new works on
  main" in the log is normal: the server is fetching scans, or waiting for room on its disk.
- Densely printed works (1,400 letters a page or more, `backend/transcription/density.py`) are not read: DeepSeek reads
  them worse than Haiku (server, 23-12). The shard writes `out/<work>/dicht.txt` and goes on; the server reads them.
- "download failed": a new scan may not be in R2 yet; with `--follow` the shard tries it again ten minutes later.
- `--tag ronde`: the results go to `results-ronde-<shard>`, which the server takes in every hour.

Check first with `--limit 1` that a work comes through. Report the works and pages done, the dollars spent (the last
"spent:" line, or the sum of `cost_usd`), the pages left in `failed.txt`, and why it stopped.

## The dense works with Haiku (haiku_works.tsv)

The works the round left out as too dense for DeepSeek (owner, 24-12), read with Haiku on the subscription:

```
python cloud/run.py --no-translate --tag haiku --shard 0 --of 10 --workers 6 --list haiku_works.tsv --base "$PDF_BASE"
```

First the whole shard without the translation, then the same command without `--no-translate` (English, also Haiku on
the subscription). The file `haiku_stop` on main stops the run within five minutes, also halfway a work: the server
puts it there when the week's usage reaches 85%. Then do not start again; pages read are on the branch.

## OCR layers (a second, separate job)

`cloud/ocr.py` makes Tesseract OCR layers (no model, no credit) for the works of `ocr_works.tsv`: invisible text
only, Latin, with `cloud/tessdata/lat.traineddata`. It needs only `pip install pymupdf` (PyMuPDF has Tesseract
built in). Do not change `scan_dpi` or `ocr_page`: they are the same as on the server.

```bash
pip install pymupdf
python cloud/ocr.py --shard 0 --of 4 --base "$PDF_BASE"
```

Run it in the background and keep it going; it pushes each finished layer to the branch `ocr-<shard>`. Check first
with `--limit 1` that a work comes through (a line with pages, words and s/p.). `--workers` defaults to the number
of cores. Report how many works and pages were done, and the seconds per page.

## Interlinear links (a third, separate job)

`cloud/interlinear_prep.py` links the works already translated for the interlinear text, without a model (owner,
2-12): it pairs the Latin and English sentences and links each Latin word to the English word it is rendered by
(`backend/sentences/link.py`: first the sure words, whose dictionary senses are in the English, then the rest). No
model, no credit, no LaBSE, only `requirements.txt`. `cloud/run.py` does the same for new works as step 6. No model
is asked here, also not Haiku. Do not change the code in `backend/`.

```bash
pip install -r requirements.txt
python cloud/interlinear_prep.py --shard 0 --of 4 --base "$PDF_BASE"
```

Run it in the background and keep it going; it pushes each finished work to the branch `interlinear-<shard>`
(`interlinear_out/<work>/links.json.gz`, a few hundred kB). It runs the works of its shard `--workers` at a time
(default: the cores but one; ~250 MB each) in this one process: never start a second `interlinear_prep.py` in the
same clone (they would switch each other's branch); for more speed, another session with another `--shard`.
Check first with `--limit 1` (a line with rc=0 links=True). Report how many works were done, how many failed, and
the minutes per 100,000 words.

## Black and white (a fourth, separate job; now also a task of the work orders below)

`cloud/zw.py` makes the PDFs of `zw_works.tsv` (works whose transcription is complete, the biggest first) 1-bit black
and white, with `PRDL/scripts/pdf_zw.py`, the same code as on the server (owner, 11-12). No model, no credit. Do not
change `pdf_zw.py`, `zw.py` or the list. It needs `pip install pymupdf numpy pillow` and two variables of the
environment: `PDF_BASE` and `ZW_SECRET` (the key of the server's upload address). Without `ZW_SECRET` it stops.

```bash
pip install pymupdf numpy pillow
python cloud/zw.py --shard 0 --of 3 --base "$PDF_BASE"
```

Per PDF it asks the server whether it is still to do, downloads it, converts and checks it, and sends it to the
server's upload address (https://calvintomoor.com/api/zw/), which checks it again before it takes the original's
place. Nothing goes to git. A stopped run just starts again: the server knows what it has. `--workers` defaults to the
cores but one (a big PDF takes a GB or two of memory each). Check first with `--limit 1` (a line ending in
"verstuurd"). Report what the last line ("done: ...") says, and the lines with "fout".

## Work orders (a fifth, general job; owner, 11-12)

`werker.py` does the work orders of the server's desk (https://calvintomoor.com/api/werk/, the server's
ops/cloud/WERK.md): editions, black-and-white PDFs, probes of OCR-only works and pages read again. Per order it fetches
the server's own code of that moment (do not change anything in it), does the order in it, and sends the result back;
the server checks every result before it goes into the site. Nothing goes to git. It needs `WERK_SECRET` (or the
`ZW_SECRET` of the fourth job) in the environment, and `git` for the first install.

```bash
python3 werker.py --taken edities,zwartwit,proef_ocr,herlezen --parallel 2 --max 1     # first: one order
python3 werker.py --taken edities,zwartwit,proef_ocr,herlezen --parallel 2 --blijf     # then keep going
```

- On its first order it installs the server's requirements itself (pip, once per version of the list).
- `proef_ocr` and `herlezen` ask a model: `claude -p` with Haiku over the subscription, as `cloud/run.py` does; the
  script does it, you do not read pages yourself. Never the API (`ANTHROPIC_API_KEY` is removed). At the usage limit
  those orders fail and go to another worker: leave them out of `--taken` until the limit resets.
- `--parallel`: an edition or a big PDF takes one or two GB; 2 is safe, more only with the memory for it.
- Run it in the background and keep it going. Each order is one line ("verstuurd", "gemeld: ...", "fout: ...");
  report the last line ("klaar: ...") and the lines with "fout". With `--blijf` it asks again every five minutes when
  the desk has nothing; without it, it stops.
- The fourth job (`cloud/zw.py`) is the task `zwartwit` here: use this one.
