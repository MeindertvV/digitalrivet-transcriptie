"""The probe of every work with only an OCR layer (owner, 9-12: "Transcribeer van de alle 904 ocr edities de eerste 10
paginas om te checken of ie dubbel is"): transcribe.py --alleen-proef for each, a few at a time, until an end time or
a budget. Each work gets its probe (common/same_text.py: 12 pages from a quarter into the book, where title pages and
front matter no longer differ between prints and the library's cover sheets are past) and the verdict: the same text
as a work transcribed (the list of works stopped: the gate holds it, duplicates/twins.py merges it), or not (kept in
proef.json, which a later full transcription goes on from, following a work it found 80 % or more in).

No book.json is made: a work stays one with only an OCR layer until it is transcribed whole.

  python transcription/probe_run.py [--parallel 2] [--workers 4] [--budget 25] [--until EPOCH] [--only W00001,...]
                                    [--via claude]
  python transcription/probe_run.py --dry-run          # only how many, and the estimate

Which works: a folder in data/ with ocr_layer/book.json, no book.json and no proef.json (or one of a probe whose pages
failed, failed()), whose PDF is there; the smallest first. Spend is the sum of "Spent this run" of each transcribe.py; no work starts once the budget is reached.
Ends 0 with all done, 75 with works left (the end time, or the budget). Each work's output in
logs/probe_run_<date>/<work>.log; a summary line per work in logs/probe_run.tsv.
"""

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # backend/
from common import same_text  # noqa: E402
from common.paths import DATA, LOGS, PDF_DIR, refuse_foreign  # noqa: E402

TRANSCRIBE = Path(__file__).with_name("transcribe.py")
PER_PAGE = 0.0013   # $ a page with Haiku, sync (measured on W05886, 9-12: 6,000 tokens in, 1,400 out)
SUMMARY = LOGS / "probe_run.tsv"


def failed(folder: Path, count: int) -> bool:
    """A proef.json that is no verdict: it found no twin, and too many of the probe pages of this book of count pages
    were never read (same_text.failed_probe). Also the desk's test (ops/cloud/werk_taken.py, ProefOcr.needed)."""
    try:
        v = json.loads((folder / "proef.json").read_text(encoding="utf-8"))
    except ValueError:
        return True
    return same_text.failed_probe(v, same_text.missing_probe_pages(folder, count), len(same_text.probe_pages(count)))


def todo(only: set | None = None) -> list[tuple[str, Path, int]]:
    """(work, its PDF, its pages) of the works to probe, the smallest first."""
    out = []
    for d in sorted(DATA.iterdir()):
        if not d.is_dir() or not d.name.startswith("W") or (d / "book.json").exists():
            continue
        if only and d.name.split("_")[0] not in only:
            continue
        ocr, pdf = d / "ocr_layer" / "book.json", PDF_DIR / f"{d.name}.pdf"
        if not ocr.exists() or not pdf.exists():
            continue
        try:
            pages = len(json.loads(ocr.read_text(encoding="utf-8")).get("pages", []))
        except ValueError:
            continue
        if (d / "proef.json").exists() and not failed(d, pages):
            continue
        out.append((d.name, pdf, pages))
    return sorted(out, key=lambda t: (t[2], t[0]))


def probe(name: str, pdf: Path, workers: int, logdir: Path, via: str = "api") -> tuple[float, str]:
    """Run the probe of one work: ($ spent, the verdict in a line)."""
    log = logdir / f"{name.split('_')[0]}.log"
    with log.open("w", encoding="utf-8") as fh:
        rc = subprocess.run([sys.executable, str(TRANSCRIBE), str(pdf), "--alleen-proef", "--workers", str(workers),
                             "--via", via],
                            stdout=fh, stderr=subprocess.STDOUT, cwd=TRANSCRIBE.parents[1],
                            env={**os.environ, "PYTHONIOENCODING": "utf-8", "PRDL_WRITE_LIVE": "1"}).returncode
    text = log.read_text(encoding="utf-8", errors="replace")
    spent = sum(float(x) for x in re.findall(r"Spent this run: \$([\d.]+)", text))
    verdict = [l[7:] for l in text.splitlines() if l.startswith("Proef: ") and "eerst" not in l[:14]]
    return spent, (verdict[-1] if verdict else f"geen oordeel (afsluitcode {rc})")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--parallel", type=int, default=2, help="works at a time")
    ap.add_argument("--workers", type=int, default=4, help="requests at a time in each work")
    ap.add_argument("--budget", type=float, default=25.0, help="$ at most in this run")
    ap.add_argument("--until", type=int, help="the end time (seconds since the epoch): no work begun after it")
    ap.add_argument("--only", help="only these works (W00001,W00002)")
    ap.add_argument("--via", choices=["api", "claude"], default="api",
                    help="claude: through the subscription (transcribe.py --via claude), when the API credit is out")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    works = todo(set(a.only.split(",")) if a.only else None)
    pages = sum(len(same_text.probe_pages(n)) for _, _, n in works)
    print(f"{len(works)} werken met alleen een OCR-laag zonder proef; {pages} pagina's, geschat ${pages * PER_PAGE:.2f}", flush=True)
    if a.dry_run or not works:
        return 0
    refuse_foreign(DATA)
    if not same_text.INDEX.exists():
        sys.exit(f"geen index {same_text.INDEX}: eerst duplicates/scan.py")
    logdir = LOGS / f"probe_run_{dt.date.today():%Y-%m-%d}"
    logdir.mkdir(parents=True, exist_ok=True)
    spent, done, stops, parts, left = 0.0, 0, 0, 0, list(works)
    with ThreadPoolExecutor(a.parallel) as pool, SUMMARY.open("a", encoding="utf-8") as summary:
        running = {}
        while left or running:
            while left and len(running) < a.parallel:
                name, pdf, n = left[0]
                reserve = len(same_text.probe_pages(n)) * PER_PAGE * 2
                if (a.until and time.time() >= a.until) or spent + reserve > a.budget:
                    break
                left.pop(0)
                running[pool.submit(probe, name, pdf, a.workers, logdir, a.via)] = name
            if not running:
                break
            finished, _ = wait(running, return_when=FIRST_COMPLETED)
            for f in finished:
                name = running.pop(f)
                cost, verdict = f.result()
                spent += cost
                done += 1
                stops += verdict.startswith(tuple("0123456789")) and "staat in" in verdict
                # its text whole in a bigger work (a disputation in a collection, a volume of collected works)
                parts += verdict.startswith("niet dezelfde") and any(float(x) >= same_text.SAME_PCT for x in re.findall(r"([\d.]+)% \(x", verdict))
                summary.write(f"{dt.datetime.now():%Y-%m-%d %H:%M}\t{name.split('_')[0]}\t{cost:.3f}\t{verdict}\n")
                summary.flush()
                print(f"{done}/{len(works)} {name.split('_')[0]} ${cost:.3f}: {verdict}", flush=True)
    print(f"{done} werken gedaan: {stops} dezelfde tekst als een getranscribeerd werk (gestopt, samengevoegd), {parts} "
          f"een deel van een groter getranscribeerd werk; ${spent:.2f}; {len(left)} over", flush=True)
    return 75 if left else 0


if __name__ == "__main__":
    sys.exit(main())
