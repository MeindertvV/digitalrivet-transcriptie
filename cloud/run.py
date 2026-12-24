"""Transcribe the works of works.tsv in a cloud session: Haiku only, through `claude -p` (--via claude).
Or the works of sail_works.tsv with DeepSeek in batch at Sail Research (--via sail; owner, 18-12: "Transcribeer zo snel
mogelijk", "Doe dit via een cloud sessie"): the key comes from SAIL_API_KEY in the environment, never from git. With
--via sail (owner, 18-12: "voortaan ook altijd zw-compressie en wat er hoort bij de pijplijn") a PDF without a text
layer first gets its OCR layer here (Tesseract, as cloud/ocr.py), so the pages are cut into printed lines at once; the
layer is pushed with the work. The next work is downloaded and OCR'd while Sail reads the current one. The contents
and the translation (steps 4-5) are asked of DeepSeek at Sail too (owner, 18-12: "alles via Deepseek sail"), so the
subscription is not used.
A work of profile_works.tsv is left out (its layout standard reads with Haiku only). Black and white comes after: the
server's desk gives the newly transcribed works first (ops/cloud/werk_taken.Zwartwit).

  python cloud/run.py --shard 0 --of 4 [--workers 4] [--base https://.../pdfs]
  python cloud/run.py --via sail --shard 0 --of 4 [--base https://.../pdfs]

Each shard takes every N-th work of works.tsv (from the top), downloads its PDF and runs the steps after
one another into out/<work>/, all with Haiku on the subscription (claude -p):
  1. transcribe.py --via claude (pictures are cut as part of it); a work of profile_works.tsv (columns, heavy margin
     notes) with --profile: Haiku first chooses its layout standard from a few pages (layout_profile.json)
  2. the pages in failed.txt once more
  3. ocr_check/line_compare.py: every line beside the scan's OCR (ocr_regels.json; no model)
  4. contents/toc_context.py: the contents (toc_context.json)
  5. translation/translate.py --lang en --via claude (translation_en.json); skipped with --no-translate
  6. sentences/interlinear.py --via none --pair lexical --links-only: the interlinear links without a model (owner,
     2-12): the sentences paired and each Latin word linked to the English, the sure words first, then the rest
     (interlinear_en/links.json.gz, prep.json; no model, no credit, no LaBSE). The server makes the reader's files.
A work of layer_works.tsv has a PDF without (all of) its text: its OCR layer comes from <base>/ocr_layers/ into
out/<work>/ocr_layer/, where the steps look for it, and is not pushed; without it the work is not begun.
Then it deletes the PDF, and commits and pushes out/<work>/ to the branch results-<shard> (also after step 1,
so a stop loses little). A step that fails is logged in out/<work>/<step>.log; the next steps still run. A work whose out/<work>/book.json is already there is skipped,
so a stopped run just starts again. Stops when the subscription's usage limit is reached.
Two sessions may share a shard, the second with --reverse: each takes the other's pushes before every work, so
they meet in the middle. At its start it merges origin/main into results-<shard>, so the code of backend/ is main's, not that of the day
the branch began.
"""
import argparse, os, signal, subprocess, sys, time, urllib.request
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out"
PDFS = Path(os.environ.get("PDF_CACHE", "/tmp/pdfs"))
DEFAULT_BASE = os.environ.get("PDF_BASE", "")
DONE = ("book.json", "ocr_regels.json", "toc_context.json", "translation_en.json")   # a work with all of these is skipped
WAIT = 600          # --follow: seconds between two looks at main for new works
WAIT_MAX = 48 * 3600   # --follow: stop after this long without a new work
HALT = "haiku_stop"    # --via claude: this file on main stops every run, also halfway a work (owner, 24-12: "ga door tot
                       # weektegoed op 85%"); the server puts it there (testset/work/haiku_dicht/rem.sh), see halted()
HALT_EVERY = 300       # seconds between two looks for it


def spent(cache: dict) -> float:
    """The dollars the works in out/ cost (the sum of cost_usd in out/*/raw/*.json). A work is counted once and kept
    in cache: take a work out of cache after it is read, so the next count has all of it."""
    import json
    total = 0.0
    for d in OUT.iterdir() if OUT.exists() else ():
        if d.name in cache:
            total += cache[d.name]
            continue
        c = 0.0
        for f in (d / "raw").glob("*.json"):
            try:
                c += float(json.loads(f.read_text()).get("cost_usd") or 0)
            except (ValueError, OSError, AttributeError):
                pass
        cache[d.name] = c
        total += c
    return total


def shard_of(work: str, of: int) -> int:
    """--follow: the shard of a work by its name, so a list that grows and shrinks keeps each work in one shard."""
    import hashlib
    return int(hashlib.md5(work.encode()).hexdigest(), 16) % of


def sh(*cmd, check=True):
    return subprocess.run(cmd, cwd=ROOT, check=check, text=True, capture_output=True)


def push(work: str, branch: str, layer: bool = False) -> None:
    """layer: the OCR layer was made here (--via sail), so it goes with the work; one fetched from the server is its own."""
    sh("git", "add", "-f", "--", f"out/{work}", *([] if layer else [f":(exclude)out/{work}/ocr_layer"]))
    if sh("git", "diff", "--cached", "--quiet", check=False).returncode == 0:
        return
    sh("git", "commit", "-q", "-m", f"transcribed {work}")
    for _ in range(5):
        if sh("git", "push", "-q", "origin", f"HEAD:{branch}", check=False).returncode == 0:
            return
        sh("git", "pull", "-q", "--no-rebase", "--no-edit", "origin", branch, check=False)
        time.sleep(10)
    print(f"push failed for {work}; it stays committed here", flush=True)


def fetch(url: str, to: Path) -> None:
    # Cloudflare refuses Python's own User-Agent (403), so name ourselves
    req = urllib.request.Request(url, headers={"User-Agent": "digitalrivet-transcriptie/1.0"})
    to.parent.mkdir(parents=True, exist_ok=True)
    part = to.with_name(to.name + ".part")
    with urllib.request.urlopen(req, timeout=300) as r, open(part, "wb") as fh:
        while chunk := r.read(1 << 20):
            fh.write(chunk)
    part.replace(to)


def listed(name: str) -> set[str]:
    """The works of a list beside works.tsv (their first column); none when the list is not there."""
    f = ROOT / name
    return {l.split("\t")[0] for l in f.read_text().splitlines() if l.strip()} if f.exists() else set()


def needs_layer(pdf: Path) -> bool:
    """A PDF whose text layer is missing on a third or more of ten pages spread through it."""
    import pymupdf
    with pymupdf.open(pdf) as d:
        n = d.page_count
        idx = sorted({min(n - 1, round(n * k / 11)) for k in range(1, 11)})
        return sum(len(d[i].get_text().strip()) < 20 for i in idx) >= len(idx) / 3


def make_layer(pdf: Path, dest: Path, pool) -> int:
    """The OCR layer of pdf (cloud/ocr.py: Tesseract, the server's settings) as dest; its words."""
    import shutil
    import pymupdf
    import ocr
    parts_dir = Path(os.environ.get("OCR_WORK", "/tmp/ocr_work")) / "parts" / pdf.stem
    parts_dir.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(pdf) as d:
        pages = d.page_count
    jobs = [(str(pdf), s, min(s + ocr.PART, pages), str(parts_dir / f"{s:05d}.pdf")) for s in range(0, pages, ocr.PART)]
    parts = list(pool.map(ocr.ocr_part, jobs))
    dest.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as out:
        for p in parts:
            with pymupdf.open(p) as src:
                out.insert_pdf(src)
        if out.page_count != pages:
            raise RuntimeError(f"layer has {out.page_count} pages, the PDF {pages}")
        words = sum(len(pg.get_text("words")) for pg in out)
        out.save(str(dest) + ".tmp", garbage=3, deflate=True)
    os.replace(str(dest) + ".tmp", dest)
    shutil.rmtree(parts_dir, ignore_errors=True)
    return words


def dense(work: str, pdf: Path) -> int | None:
    """The letters on a page of a work printed too densely for DeepSeek (transcription/density.py, its border), or None.
    Such a work waits for Haiku on the server: the reason is out/<work>/dicht.txt, its folder has no book.json, so
    ops/cloud/import_results.sh passes it by. A work whose text says too little is read (as before)."""
    code = ("import sys; from pathlib import Path; from transcription import density; "
            "v = density.route(Path(sys.argv[1])); print(v[1] if v[0] == 'api' else '')")
    env = {**os.environ, "PRDL_DATA": str(OUT)}
    r = subprocess.run([sys.executable, "-c", code, str(pdf)], cwd=ROOT / "backend", env=env, text=True,
                       capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f"density: {r.stderr.strip().splitlines()[-1:]}")
    v = r.stdout.strip()
    if not v:
        return None
    (OUT / work).mkdir(parents=True, exist_ok=True)
    (OUT / work / "dicht.txt").write_text(f"{v}\n")
    return int(v)


class Halt(Exception):
    """The file HALT is on main."""


def halted() -> bool:
    """HALT is on main now. When main cannot be fetched, the last look counts."""
    sh("git", "fetch", "-q", "origin", "main", check=False)
    return sh("git", "cat-file", "-e", f"origin/main:{HALT}", check=False).returncode == 0


def step(work: str, name: str, cmd: list[str], env: dict, watch: bool = False) -> int:
    """One step for one work, from backend/, its output in out/<work>/<name>.log. watch: look for HALT meanwhile; when
    it is there the step is stopped with all its children, and Halt goes up. The pages read are kept (raw/)."""
    log = OUT / work / f"{name}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a") as fh:
        p = subprocess.Popen([sys.executable, *cmd], cwd=ROOT / "backend", env=env, stdout=fh,
                             stderr=subprocess.STDOUT, start_new_session=watch)
        while True:
            try:
                return p.wait(HALT_EVERY if watch else None)
            except subprocess.TimeoutExpired:
                if halted():
                    os.killpg(p.pid, signal.SIGTERM)
                    try:
                        p.wait(30)
                    except subprocess.TimeoutExpired:
                        os.killpg(p.pid, signal.SIGKILL)
                        p.wait()
                    raise Halt(work)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--of", type=int, default=1)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--base", default=DEFAULT_BASE, help="URL of the folder with the PDFs")
    ap.add_argument("--limit", type=int, default=0, help="stop after this many works (0: all)")
    ap.add_argument("--no-translate", action="store_true", help="skip step 5 (the English translation)")
    ap.add_argument("--via", choices=["claude", "sail"], default="claude",
                    help="sail: DeepSeek at Sail Research (SAIL_API_KEY), the list sail_works.tsv, steps 1-3 only")
    ap.add_argument("--list", help="the list of works (default works.tsv; with --via sail sail_works.tsv)")
    ap.add_argument("--reverse", action="store_true",
                    help="the shard's works from the bottom up: a second session on the same shard, meeting the first")
    ap.add_argument("--budget", type=float, default=0,
                    help="dollars for this shard: no new work is begun once out/*/raw/*.json cost this much (0: none)")
    ap.add_argument("--follow", action="store_true",
                    help="when the list is done, take main again every 10 minutes for new works (the server adds "
                         "them as their scans come in); the works are shared out by name, not by place")
    ap.add_argument("--tag", default="",
                    help="the results go to the branch results-<tag>-<shard> (default: results-sail-<shard>)")
    a = ap.parse_args()
    sail = a.via == "sail"
    if sys.version_info < (3, 14):   # backend/ is the server's code, written for its Python (3.14); 3.13 fails on it
        sys.exit("Python 3.14 nodig (die van de server): uv venv -p 3.14 .venv && . .venv/bin/activate && "
                 "uv pip install -r requirements.txt, dan dit opnieuw met die python")
    if sail and not os.environ.get("SAIL_API_KEY"):
        sys.exit("--via sail: zet SAIL_API_KEY in de omgeving van de sessie (niet in git)")
    done_files = DONE[:-1] if a.no_translate else DONE
    if not a.base:
        sys.exit("give --base or PDF_BASE")
    # Sail's results on branches of their own (still results-*: ops/cloud/import_results.sh takes them in)
    branch = (f"results-{a.tag}-{a.shard}" if a.tag else
              f"results-sail-{a.shard}" if sail else f"results-{a.shard}")
    sh("git", "fetch", "-q", "origin", branch, check=False)
    if sh("git", "rev-parse", "--verify", "-q", f"origin/{branch}", check=False).returncode == 0:
        sh("git", "checkout", "-q", "-B", branch, f"origin/{branch}")
    else:
        sh("git", "checkout", "-q", "-B", branch)
    # the branch began from an older main: take main's backend/ and works.tsv in, so a restart runs the newest code
    sh("git", "fetch", "-q", "origin", "main", check=False)
    if sh("git", "merge", "-q", "--no-edit", "origin/main", check=False).returncode != 0:
        sh("git", "merge", "--abort", check=False)
        print("could not take origin/main into the branch; running the branch's own code", flush=True)
    PDFS.mkdir(parents=True, exist_ok=True)
    # layout_profile.py (--profile) looks for the PDF in frontend/pdfs (common/paths.PDF_DIR)
    link = ROOT / "frontend" / "pdfs"
    if not link.exists():
        link.parent.mkdir(exist_ok=True)
        link.unlink(missing_ok=True)
        link.symlink_to(PDFS.resolve())
    special, layered = set(), set()

    def read_mine() -> list[str]:
        """This shard's works of the list (read again with --follow, after main was taken in)."""
        nonlocal special, layered
        special, layered = listed("profile_works.tsv"), listed("layer_works.tsv")
        works = [l.split("\t")[0] for l in (ROOT / (a.list or ("sail_works.tsv" if sail else "works.tsv"))).read_text().splitlines()
                 if l.strip() and not l.startswith("#")]
        mine = [w for i, w in enumerate(works) if (shard_of(w, a.of) if a.follow else i % a.of) == a.shard]
        if a.reverse:
            mine.reverse()
        if sail:
            # --profile reads with Haiku only, and so does a densely printed work (dense())
            mine = [w for w in mine if w not in special and not (OUT / w / "dicht.txt").exists()]
        return mine

    env = {**os.environ, "PRDL_DATA": str(OUT), "PYTHONIOENCODING": "utf-8"}
    env.pop("ANTHROPIC_API_KEY", None)          # the subscription, never the API
    ocr_pool = ProcessPoolExecutor(os.cpu_count() or 2) if sail else None

    def prepare(w: str) -> str:
        """The work's PDF (and its OCR layer) on disk: "" when ready, else what went wrong."""
        pdf, layer = PDFS / f"{w}.pdf", OUT / w / "ocr_layer" / f"{w}.pdf"
        try:
            if w in layered and not layer.exists():
                fetch(f"{a.base.rstrip('/')}/ocr_layers/{w}.pdf", layer)
            if not pdf.exists():
                fetch(f"{a.base.rstrip('/')}/{w}.pdf", pdf)
            if sail and not layer.exists() and needs_layer(pdf):
                t = time.time()
                words = make_layer(pdf, layer, ocr_pool)
                print(f"{time.strftime('%H:%M:%S')} {w[:6]} OCR-laag: {words} woorden, {(time.time()-t)/60:.1f} min",
                      flush=True)
            return ""
        except Exception as e:
            return f"{type(e).__name__}: {e}"

    ahead = ThreadPoolExecutor(1)          # the next work is made ready while this one is read
    ready: dict[str, object] = {}
    claude_off = False                     # the subscription's usage limit was reached: Sail goes on without steps 4-5
    done = 0
    cost: dict = {}                        # --budget: the dollars per work in out/
    tried: set = set()                     # --follow: a work begun once is not begun again in a later round
    fails: dict = {}                       # its downloads that failed: a new scan may not be in R2 yet (hourly sync)
    idle_since, stop = time.time(), False
    while not stop:
      mine = [w for w in read_mine() if w not in tried]
      begun = False
      for i, w in enumerate(mine):
        # another session on this shard (--reverse) may have done it meanwhile: take its pushes first
        sh("git", "pull", "-q", "--no-rebase", "--no-edit", "origin", branch, check=False)
        if all((OUT / w / f).exists() for f in done_files):
            continue
        if a.budget and (s := spent(cost)) >= a.budget:
            print(f"budget reached: ${s:.2f} of ${a.budget:.2f}; stopping", flush=True)
            stop = True
            break
        if not sail and halted():
            print(f"{HALT} on main: stopping", flush=True)
            stop = True
            break
        tried.add(w)
        pdf = PDFS / f"{w}.pdf"
        t0 = time.time()
        fut = ready.pop(w, None) or ahead.submit(prepare, w)
        nxt = next((x for x in mine[i + 1:] if not all((OUT / x / f).exists() for f in done_files)), None)
        if sail and nxt and nxt not in ready:
            ready[nxt] = ahead.submit(prepare, nxt)
        if (err := fut.result()):
            print(f"download failed {w}: {err}", flush=True)
            fails[w] = fails.get(w, 0) + 1
            if fails[w] < 12:              # --follow: once more in a next round, ten minutes later
                tried.discard(w)
            continue
        begun = True
        if sail and not (OUT / w / "book.json").exists() and not (OUT / w / "raw").exists():
            try:
                v = dense(w, pdf)
            except Exception as e:
                print(f"{w}: {e}; not read", flush=True)
                pdf.unlink(missing_ok=True)
                continue
            if v:
                print(f"{time.strftime('%H:%M:%S')} {w} {v} letters a page: too dense for DeepSeek, waits for Haiku",
                      flush=True)
                pdf.unlink(missing_ok=True)
                push(w, branch, w not in layered)
                continue
        wid = w.split("_")[0]
        profile = ["--profile"] if w in special else []
        # --geen-proef: the check whether the library has the text already needs the server's index and books, not here
        via = ["--via", "sail", "--poll", "60"] if sail else ["--via", "claude", "--workers", str(a.workers)]
        rc = step(w, "transcribe", ["transcription/transcribe.py", str(pdf), *via, "--geen-proef", *profile], env, not sail)
        own_layer = sail and w not in layered
        push(w, branch, own_layer)
        failed = OUT / w / "failed.txt"
        # only the lines that begin with a page number: a refusal of the CLI can put a message of many lines in
        # failed.txt, whose lines made --pages too long for the command line (owner, 10-12: "Ja, fix run.py")
        pages = ",".join(dict.fromkeys(f for f in (l.split("\t")[0].strip() for l in failed.read_text().splitlines())
                                       if f.isdigit())) if failed.exists() else ""
        if pages:
            step(w, "repair", ["transcription/transcribe.py", str(pdf), *via, "--pages", pages, *profile], env, not sail)
        if (OUT / w / "book.json").exists():
            if not (OUT / w / "ocr_regels.json").exists():
                step(w, "ocr_regels", ["ocr_check/line_compare.py", str(OUT / w), "--pdf", str(pdf)], env, not sail)
            ask = ["--via", "sail"] if sail else ["--via", "claude"]   # owner, 18-12: "alles via Deepseek sail"
            if not claude_off and not (OUT / w / "toc_context.json").exists():
                step(w, "toc_context", ["contents/toc_context.py", wid, *ask], env, not sail)
            if not claude_off and not a.no_translate and not (OUT / w / "translation_en.json").exists():
                step(w, "translate", ["translation/translate.py", str(OUT / w), "--lang", "en", *ask,
                                      "--workers", str(a.workers)], env, not sail)
            if (OUT / w / "translation_en.json").exists() and not (OUT / w / "interlinear_en" / "links.json.gz").exists():
                step(w, "interlinear_links", ["sentences/interlinear.py", "--src", str(OUT / w / "translation_en.json"),
                                              "--out", str(OUT / w / "interlinear_en"), "--via", "none", "--pair",
                                              "lexical", "--links-only", "--priors",
                                              str(ROOT / "cloud" / "interlinear_priors.json")], env)
        pdf.unlink(missing_ok=True)
        text = "".join((OUT / w / f).read_text(errors="replace") for f in
                       ("transcribe.log", "repair.log", "toc_context.log", "translate.log") if (OUT / w / f).exists())
        ok = (OUT / w / "book.json").exists()
        print(f"{time.strftime('%H:%M:%S')} {w} rc={rc} book.json={ok} "
              f"en={(OUT / w / 'translation_en.json').exists()} {(time.time()-t0)/60:.1f} min", flush=True)
        push(w, branch, own_layer)
        cost.pop(w, None)                  # counted again, whole, before the next work
        done += 1
        if "UsageLimit" in text or "usage limit" in text.lower():
            if not sail:
                print("usage limit reached: stopping", flush=True)
                stop = True
                break
            if not claude_off:
                print("usage limit of the subscription reached: Sail goes on, without contents and translation", flush=True)
            claude_off = True
        if sail and any(x in text.lower() for x in ("sail refused the batch (402", "insufficient", "sail credit is spent")):
            print("Sail-tegoed op: stopping", flush=True)
            stop = True
            break
        if a.limit and done >= a.limit:
            stop = True
            break
      if stop or not a.follow:
          break
      if begun:
          idle_since = time.time()         # main may have more already: look at once
      elif time.time() - idle_since > WAIT_MAX:
          print(f"no new works for {WAIT_MAX // 3600} h: stopping", flush=True)
          break
      else:
          print(f"{time.strftime('%H:%M:%S')} waiting for new works on main ({len(tried)} begun, "
                f"${spent(cost):.2f} spent)", flush=True)
          time.sleep(WAIT)
      sh("git", "fetch", "-q", "origin", "main", check=False)
      if sh("git", "merge", "-q", "--no-edit", "origin/main", check=False).returncode != 0:
          sh("git", "merge", "--abort", check=False)
          print("could not take origin/main into the branch; the list stays as it was", flush=True)
    if a.budget:
        print(f"spent: ${spent(cost):.2f} of ${a.budget:.2f} ({done} works this run)", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Halt as e:                      # halfway a work: its pages so far go to the branch, a next run goes on
        push(str(e), sh("git", "rev-parse", "--abbrev-ref", "HEAD").stdout.strip())
        print(f"{HALT} on main: stopped halfway {e}", flush=True)
