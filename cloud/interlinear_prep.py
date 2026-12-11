"""The interlinear links of the works already translated, without a model (no model, no credit).

  python cloud/interlinear_prep.py --shard 0 --of 4 --workers 4 [--base https://.../pdfs] [--limit 1]

Owner, 2-12: "wel in de cloud! ... zinnen en zekere woorden aan elkaar te koppelen". For each work of
interlinear_works.tsv (the server's list of translated works) its units (id, start, heading, Latin, English: the
server's translation_en.json, nothing else) are fetched from <base>/interlinear_input/<work>.json.gz, and
backend/sentences/interlinear.py --via none --pair lexical --links-only pairs the sentences (by length and the
dictionary senses of Whitaker's Words, no LaBSE) and links each Latin word to the English (sentences/link.py: the sure
words, whose senses are in the English, and then the rest), with the analyses of the interlinears made before as
memory (cloud/interlinear_priors.json). Out: interlinear_out/<work>/links.json.gz (a few hundred kB: the sentence pairs
and per word its analysis, English word and whether it is sure), prep.json and prep.log, committed and pushed to the
branch interlinear-<shard> after each work. The server makes the reader's files from them.

--workers works at a time in this one process (one branch, one checkout: never two of these scripts in one clone);
about 250 MB and one core each. A work with links.json.gz already is skipped, so a stopped run just starts again.
Needs only requirements.txt (Whitaker's Words); no torch, no LaBSE.
"""
import argparse, gzip, os, subprocess, sys, threading, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "interlinear_out"
PRIORS = ROOT / "cloud" / "interlinear_priors.json"
WORK = Path(os.environ.get("INTERLINEAR_WORK", "/tmp/interlinear_work"))
DEFAULT_BASE = os.environ.get("PDF_BASE", "")
GIT = threading.Lock()                       # one git command at a time: the workers share the checkout


def sh(*cmd, check=True):
    return subprocess.run(cmd, cwd=ROOT, check=check, text=True, capture_output=True)


def push(work: str, branch: str) -> None:
    if not (OUT / work).exists():               # a failed download leaves no folder: nothing to push
        return
    with GIT:
        sh("git", "add", "-f", f"interlinear_out/{work}")
        if sh("git", "diff", "--cached", "--quiet", check=False).returncode == 0:
            return
        sh("git", "commit", "-q", "-m", f"interlinear links {work}")
        for _ in range(5):
            if sh("git", "push", "-q", "origin", f"HEAD:{branch}", check=False).returncode == 0:
                return
            sh("git", "pull", "-q", "--rebase", "origin", branch, check=False)
            time.sleep(10)
    print(f"push failed for {work}; it stays committed here", flush=True)


def one(w: str, n: int, base: str, env: dict) -> bool:
    t0 = time.time()
    src = WORK / f"{w}.json"
    try:
        req = urllib.request.Request(f"{base.rstrip('/')}/interlinear_input/{w}.json.gz",
                                     headers={"User-Agent": "digitalrivet-transcriptie/1.0"})
        with urllib.request.urlopen(req, timeout=300) as r:
            src.write_bytes(gzip.decompress(r.read()))
    except Exception as e:
        print(f"{w[:6]}: download failed: {e}", flush=True)
        return False
    out = OUT / w
    out.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "sentences/interlinear.py", "--src", str(src), "--out", str(out),
           "--via", "none", "--pair", "lexical", "--links-only", "--priors", str(PRIORS)]
    with open(out / "prep.log", "w") as fh:
        rc = subprocess.run(cmd, cwd=ROOT / "backend", env=env, stdout=fh, stderr=subprocess.STDOUT).returncode
    src.unlink(missing_ok=True)
    ok = (out / "links.json.gz").exists()
    print(f"{time.strftime('%H:%M:%S')} {w[:6]}: rc={rc} links={ok} {n} words, "
          f"{(time.time() - t0) / 60:.1f} min", flush=True)
    return ok


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--of", type=int, default=1)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1),
                    help="works at a time (default: the cores but one)")
    ap.add_argument("--base", default=DEFAULT_BASE, help="URL of the folder with the PDFs (and interlinear_input/)")
    ap.add_argument("--limit", type=int, default=0, help="stop after this many works (0: all)")
    ap.add_argument("--no-push", action="store_true", help="a trial: commit nothing")
    a = ap.parse_args()
    if not a.base:
        sys.exit("give --base or PDF_BASE")
    branch = f"interlinear-{a.shard}"
    if not a.no_push:
        sh("git", "fetch", "-q", "origin", branch, check=False)
        if sh("git", "rev-parse", "--verify", "-q", f"origin/{branch}", check=False).returncode == 0:
            sh("git", "checkout", "-q", "-B", branch, f"origin/{branch}")
        else:
            sh("git", "checkout", "-q", "-B", branch)
        # the branch may have begun from an older main: take main's backend/ and lists in, as cloud/run.py does
        sh("git", "fetch", "-q", "origin", "main", check=False)
        if sh("git", "merge", "-q", "--no-edit", "origin/main", check=False).returncode != 0:
            sh("git", "merge", "--abort", check=False)
            print("could not take origin/main into the branch; running the branch's own code", flush=True)
    rows = [l.split("\t") for l in (ROOT / "interlinear_works.tsv").read_text().splitlines() if "\t" in l]
    mine = [(w, int(n)) for i, (w, n) in enumerate(rows) if i % a.of == a.shard]
    todo = [(w, n) for w, n in mine if not (OUT / w / "links.json.gz").exists()]
    if a.limit:
        todo = todo[:a.limit]
    print(f"shard {a.shard}/{a.of}: {len(todo)} of {len(mine)} works to do, {sum(n for _, n in todo):,} Latin words, "
          f"{a.workers} at a time", flush=True)
    WORK.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    env.pop("ANTHROPIC_API_KEY", None)          # nothing here asks a model
    done, failed = [0], [0]

    def run(item):
        w, n = item
        if not one(w, n, a.base, env):
            failed[0] += 1
        if not a.no_push:
            try:
                push(w, branch)
            except subprocess.CalledProcessError as e:     # one work's git trouble does not end the whole run
                print(f"{w[:6]}: push failed: {(e.stderr or '').strip()[:200]}", flush=True)
        done[0] += 1

    with ThreadPoolExecutor(a.workers) as pool:
        list(pool.map(run, todo))
    print(f"done: {done[0]} works, {failed[0]} failed", flush=True)
    return 1 if failed[0] else 0


if __name__ == "__main__":
    sys.exit(main())
