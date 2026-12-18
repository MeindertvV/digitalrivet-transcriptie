"""Transcribe the works of works.tsv in a cloud session: Haiku only, through `claude -p` (--via claude).
Or the works of sail_works.tsv with DeepSeek in batch at Sail Research (--via sail; owner, 18-12: "Transcribeer zo snel
mogelijk", "Doe dit via een cloud sessie"): the key comes from SAIL_API_KEY in the environment, never from git. With
--via sail only steps 1-3 run (no model is asked on the subscription), and a work of profile_works.tsv is left out
(its layout standard reads with Haiku only).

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
import argparse, os, subprocess, sys, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out"
PDFS = Path(os.environ.get("PDF_CACHE", "/tmp/pdfs"))
DEFAULT_BASE = os.environ.get("PDF_BASE", "")
DONE = ("book.json", "ocr_regels.json", "toc_context.json", "translation_en.json")   # a work with all of these is skipped


def sh(*cmd, check=True):
    return subprocess.run(cmd, cwd=ROOT, check=check, text=True, capture_output=True)


def push(work: str, branch: str) -> None:
    sh("git", "add", "-f", "--", f"out/{work}", f":(exclude)out/{work}/ocr_layer")   # the layer is the server's own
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


def step(work: str, name: str, cmd: list[str], env: dict) -> int:
    """One step for one work, from backend/, its output in out/<work>/<name>.log."""
    log = OUT / work / f"{name}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a") as fh:
        return subprocess.run([sys.executable, *cmd], cwd=ROOT / "backend", env=env,
                              stdout=fh, stderr=subprocess.STDOUT).returncode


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
    a = ap.parse_args()
    sail = a.via == "sail"
    if sys.version_info < (3, 14):   # backend/ is the server's code, written for its Python (3.14); 3.13 fails on it
        sys.exit("Python 3.14 nodig (die van de server): uv venv -p 3.14 .venv && . .venv/bin/activate && "
                 "uv pip install -r requirements.txt, dan dit opnieuw met die python")
    if sail and not os.environ.get("SAIL_API_KEY"):
        sys.exit("--via sail: zet SAIL_API_KEY in de omgeving van de sessie (niet in git)")
    done_files = DONE[:2] if sail else DONE[:-1] if a.no_translate else DONE
    if not a.base:
        sys.exit("give --base or PDF_BASE")
    # Sail's results on branches of their own (still results-*: ops/cloud/import_results.sh takes them in)
    branch = f"results-sail-{a.shard}" if sail else f"results-{a.shard}"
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
    works = [l.split("\t")[0] for l in (ROOT / (a.list or ("sail_works.tsv" if sail else "works.tsv"))).read_text().splitlines()
             if l.strip() and not l.startswith("#")]
    mine = [w for i, w in enumerate(works) if i % a.of == a.shard]
    if a.reverse:
        mine.reverse()
    PDFS.mkdir(parents=True, exist_ok=True)
    # layout_profile.py (--profile) looks for the PDF in frontend/pdfs (common/paths.PDF_DIR)
    link = ROOT / "frontend" / "pdfs"
    if not link.exists():
        link.parent.mkdir(exist_ok=True)
        link.unlink(missing_ok=True)
        link.symlink_to(PDFS.resolve())
    special, layered = listed("profile_works.tsv"), listed("layer_works.tsv")
    env = {**os.environ, "PRDL_DATA": str(OUT), "PYTHONIOENCODING": "utf-8"}
    env.pop("ANTHROPIC_API_KEY", None)          # the subscription, never the API
    if sail:
        mine = [w for w in mine if w not in special]   # --profile reads with Haiku only
    done = 0
    for w in mine:
        # another session on this shard (--reverse) may have done it meanwhile: take its pushes first
        sh("git", "pull", "-q", "--no-rebase", "--no-edit", "origin", branch, check=False)
        if all((OUT / w / f).exists() for f in done_files):
            continue
        pdf = PDFS / f"{w}.pdf"
        t0 = time.time()
        try:
            layer = OUT / w / "ocr_layer" / f"{w}.pdf"
            if w in layered and not layer.exists():
                fetch(f"{a.base.rstrip('/')}/ocr_layers/{w}.pdf", layer)
            fetch(f"{a.base.rstrip('/')}/{w}.pdf", pdf)
        except Exception as e:
            print(f"download failed {w}: {e}", flush=True)
            continue
        wid = w.split("_")[0]
        profile = ["--profile"] if w in special else []
        # --geen-proef: the check whether the library has the text already needs the server's index and books, not here
        via = ["--via", "sail", "--poll", "60"] if sail else ["--via", "claude", "--workers", str(a.workers)]
        rc = step(w, "transcribe", ["transcription/transcribe.py", str(pdf), *via, "--geen-proef", *profile], env)
        push(w, branch)
        failed = OUT / w / "failed.txt"
        # only the lines that begin with a page number: a refusal of the CLI can put a message of many lines in
        # failed.txt, whose lines made --pages too long for the command line (owner, 10-12: "Ja, fix run.py")
        pages = ",".join(dict.fromkeys(f for f in (l.split("\t")[0].strip() for l in failed.read_text().splitlines())
                                       if f.isdigit())) if failed.exists() else ""
        if pages:
            step(w, "repair", ["transcription/transcribe.py", str(pdf), *via, "--pages", pages, *profile], env)
        if (OUT / w / "book.json").exists():
            if not (OUT / w / "ocr_regels.json").exists():
                step(w, "ocr_regels", ["ocr_check/line_compare.py", str(OUT / w), "--pdf", str(pdf)], env)
            if not sail and not (OUT / w / "toc_context.json").exists():
                step(w, "toc_context", ["contents/toc_context.py", wid], env)
            if not sail and not a.no_translate and not (OUT / w / "translation_en.json").exists():
                step(w, "translate", ["translation/translate.py", str(OUT / w), "--lang", "en", "--via", "claude",
                                      "--workers", str(a.workers)], env)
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
        push(w, branch)
        done += 1
        if "UsageLimit" in text or "usage limit" in text.lower():
            print("usage limit reached: stopping", flush=True)
            break
        if sail and ("sail refused the batch (402" in text.lower() or "insufficient" in text.lower()):
            print("Sail-tegoed op: stopping", flush=True)
            break
        if a.limit and done >= a.limit:
            break


if __name__ == "__main__":
    main()
