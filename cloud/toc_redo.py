"""The contents once more for the works of the results-* branches that have no good one (owner, 10-12: "Alle werken
die nog geen goede inhoudsopgave hebben").

  python cloud/toc_redo.py [--workers 3] [--tries 2] [--limit 1] [--base https://.../pdfs] [--dry] [W01702 ...]

A work on a results-<shard> branch (out/<work>/book.xml) whose out/<work>/toc_context.json is missing or holds a doubt
(contents/toc_context.py: the outline falls short of its own promise, or leaves a great part of the book without an
entry, and the reader does not use it) is asked again: its folder is taken from the branch and its PDF from <base>,
and backend/contents/toc_context.py --redo runs as cloud/run.py runs it (Haiku through `claude -p`, the subscription;
no API key). Up to --tries times, each with its answers kept apart, so a try is a new question. An outline without a
doubt (or any, where there was none) is committed on top of each branch that holds the work with a bad one, without a
checkout (the transcription runs keep pushing to these branches), and pushed; a branch moved meanwhile is fetched and
the commit made again. Never a force-push. Stops at the subscription's usage limit; a run started again skips what is
good by then. The code of backend/ and its prompt are not changed.
"""
import argparse, json, os, shutil, subprocess, sys, tempfile, threading, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = Path(os.environ.get("TOC_WORK", "/tmp/toc_redo"))
PDFS = Path(os.environ.get("PDF_CACHE", "/tmp/pdfs"))
GIT = threading.Lock()
STOP = threading.Event()


def git(*cmd, check=True, env=None, input=None):
    return subprocess.run(["git", *cmd], cwd=ROOT, check=check, text=True, capture_output=True, env=env, input=input)


def branches() -> list[str]:
    out = git("ls-remote", "origin", "refs/heads/results-*").stdout.split()
    names = sorted(r.removeprefix("refs/heads/") for r in out[1::2])
    git("fetch", "-q", "origin", *[f"+refs/heads/{b}:refs/remotes/origin/{b}" for b in names])
    return names


def bad_works(names: list[str]) -> dict[str, list[str]]:
    """{work: [branches that hold it with no good outline]}, a work with a good one on any branch left out."""
    bad, good = {}, set()
    for b in names:
        files = set(git("ls-tree", "-r", "--name-only", f"origin/{b}", "out").stdout.split("\n"))
        for f in files:
            p = f.split("/")
            if len(p) != 3 or p[2] != "book.xml":
                continue
            w = p[1]
            toc = f"out/{w}/toc_context.json"
            doubt = "none"
            if toc in files:
                doubt = json.loads(git("show", f"origin/{b}:{toc}").stdout).get("doubt") or ""
            if doubt:
                bad.setdefault(w, []).append(b)
            else:
                good.add(w)
    return {w: bs for w, bs in sorted(bad.items()) if w not in good}


def fetch_pdf(w: str, base: str) -> Path:
    pdf = PDFS / f"{w}.pdf"
    if not pdf.exists():
        req = urllib.request.Request(f"{base.rstrip('/')}/{w}.pdf", headers={"User-Agent": "digitalrivet-transcriptie/1.0"})
        part = pdf.with_name(pdf.name + ".part")
        with urllib.request.urlopen(req, timeout=300) as r, open(part, "wb") as fh:
            while chunk := r.read(1 << 20):
                fh.write(chunk)
        part.replace(pdf)
    return pdf


def ask(w: str, branch: str, tries: int, env: dict) -> tuple[dict | None, str]:
    """The outline of a try without a doubt, else that of the last try; and the log."""
    data = WORK / w / "data"
    shutil.rmtree(WORK / w, ignore_errors=True)
    data.mkdir(parents=True)
    with GIT:
        tar = subprocess.run(["git", "archive", f"origin/{branch}", f"out/{w}"], cwd=ROOT, check=True, capture_output=True).stdout
    subprocess.run(["tar", "-x", "-C", str(data), "--strip-components=1", "--exclude", f"{w}/raw/*"], input=tar, check=True)
    (data / w / "toc_context.json").unlink(missing_ok=True)
    wid, made, log = w.split("_")[0], None, ""
    for n in range(1, tries + 1):
        out = WORK / w / f"try{n}"                     # its own raw/: a new question, not the kept answer
        done = subprocess.run([sys.executable, "contents/toc_context.py", wid, "--out", str(out), "--redo"],
                              cwd=ROOT / "backend", env={**env, "PRDL_DATA": str(data)}, text=True, capture_output=True)
        log += done.stdout + done.stderr
        if "usage limit" in log.lower() or "UsageLimit" in log:
            STOP.set()
            return None, log
        if (out / f"{wid}.json").exists():
            made = json.loads((out / f"{wid}.json").read_text(encoding="utf-8"))
            if not made.get("doubt"):
                break
    return made, log


def commit(w: str, branch: str, text: str, msg: str) -> bool:
    """out/<w>/toc_context.json as text, committed on top of origin/<branch> without a checkout, and pushed."""
    with GIT:
        for _ in range(5):
            git("fetch", "-q", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
            index = Path(tempfile.mkstemp(prefix="toc_index_")[1])
            env = {**os.environ, "GIT_INDEX_FILE": str(index)}
            try:
                git("read-tree", f"origin/{branch}", env=env)
                blob = git("hash-object", "-w", "--stdin", input=text).stdout.strip()
                git("update-index", "--add", "--cacheinfo", f"100644,{blob},out/{w}/toc_context.json", env=env)
                tree = git("write-tree", env=env).stdout.strip()
            finally:
                index.unlink(missing_ok=True)
            sha = git("commit-tree", tree, "-p", f"origin/{branch}", "-m", msg).stdout.strip()
            if git("push", "-q", "origin", f"{sha}:refs/heads/{branch}", check=False).returncode == 0:
                return True
            time.sleep(10)
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=3, help="works at a time")
    ap.add_argument("--tries", type=int, default=2, help="questions at most per work")
    ap.add_argument("--limit", type=int, default=0, help="stop after this many works (0: all)")
    ap.add_argument("--base", default=os.environ.get("PDF_BASE", ""), help="URL of the folder with the PDFs")
    ap.add_argument("--dry", action="store_true", help="only list the works with no good outline")
    ap.add_argument("works", nargs="*", help="only these works (W01702 ...)")
    a = ap.parse_args()
    names = branches()
    todo = bad_works(names)
    if a.works:
        todo = {w: bs for w, bs in todo.items() if w.split("_")[0] in a.works}
    print(f"{len(todo)} works with no good outline on {len(names)} branches", flush=True)
    if a.dry:
        for w, bs in todo.items():
            print(w, " ".join(bs))
        return 0
    if not a.base:
        sys.exit("give --base or PDF_BASE")
    items = list(todo.items())[:a.limit or None]
    PDFS.mkdir(parents=True, exist_ok=True)
    link = ROOT / "frontend" / "pdfs"                 # toc_context.py looks for the PDF in frontend/pdfs (common/paths)
    if not link.exists():
        link.parent.mkdir(exist_ok=True)
        link.symlink_to(PDFS.resolve())
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    env.pop("ANTHROPIC_API_KEY", None)                # Haiku on the subscription, as cloud/run.py
    count = {"good": 0, "doubt": 0, "failed": 0}

    def one(item):
        w, bs = item
        if STOP.is_set():
            return
        t0 = time.time()
        try:
            pdf = fetch_pdf(w, a.base)
            made, log = ask(w, bs[0], a.tries, env)
        except Exception as e:
            count["failed"] += 1
            print(f"{w[:6]}: failed: {e}", flush=True)
            return
        finally:
            (PDFS / f"{w}.pdf").unlink(missing_ok=True)
        if STOP.is_set():
            print(f"{w[:6]}: usage limit reached", flush=True)
            return
        if made is None:
            count["failed"] += 1
            print(f"{w[:6]}: no outline: {log.strip()[-300:]}", flush=True)
            return
        doubt = made.get("doubt") or ""
        count["doubt" if doubt else "good"] += 1
        pushed = []
        if not doubt:
            text = json.dumps(made, ensure_ascii=False, indent=1)
            for b in bs:
                if commit(w, b, text, f"contents once more {w} (cloud/toc_redo.py)"):
                    pushed.append(b)
                else:
                    print(f"{w[:6]}: push to {b} failed", flush=True)
        print(f"{time.strftime('%H:%M:%S')} {w[:6]}: {len(made.get('toc', []))} entries, "
              f"{'DOUBT ' + doubt if doubt else 'good'}, ${made.get('cost_usd', 0):.3f}, "
              f"{(time.time() - t0) / 60:.1f} min{', pushed to ' + ' '.join(pushed) if pushed else ''}", flush=True)
        shutil.rmtree(WORK / w, ignore_errors=True)

    with ThreadPoolExecutor(a.workers) as pool:
        list(pool.map(one, items))
    print(f"done: {count['good']} good, {count['doubt']} still with a doubt, {count['failed']} failed"
          f"{', stopped at the usage limit' if STOP.is_set() else ''}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
