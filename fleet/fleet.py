"""Run a range of cloud/run.py shards in one container, until the weekly usage reaches a target.

  python3 fleet/fleet.py setup --of 50 --shards 10-19   # Python 3.14 venv, a worktree per shard, finished works marked
  python3 fleet/fleet.py start --of 50 --shards 10-19   # start the shards that are not running
  python3 fleet/fleet.py watch --of 50 --shards 10-19   # every 5 min: weekly usage; at TARGET each shard finishes its work, then stops
  python3 fleet/fleet.py stop  --of 50 --shards 10-19
  python3 fleet/fleet.py todo                           # the works not yet complete on any results-* branch: todo.tsv

Why: run.py checks out its own branch results-<shard>, so each shard gets its own git worktree (~/shards/s<i>).
The new backend/ (DigitalRivet dev 913b287) does not import under Python 3.13 (pdf_source.py: the method Book.parts
hides the module parts in an annotation); Python 3.14 evaluates annotations lazily, so the shards run on 3.14.
Works already complete on any results-* branch (book.json, ocr_regels.json, toc_context.json) get empty
placeholder files in each worktree, so run.py skips them instead of doing them again; they are never committed.
Nothing in backend/ or cloud/ is changed. Translation is off (--no-translate), as the owner asked on 1-12.
"""
import argparse, json, os, signal, subprocess, sys, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SHARDS = REPO.parent / "shards"
LOGS = SHARDS / "logs"
VENV = REPO.parent / "venv314"
PY = VENV / "bin" / "python"
NEED = ("book.json", "ocr_regels.json", "toc_context.json")
WORKERS, TARGET = 3, 0.60
BASE = os.environ.get("PDF_BASE", "https://calvintomoor.com/pdfs")


def log(msg):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    LOGS.mkdir(parents=True, exist_ok=True)
    with open(LOGS / "fleet.log", "a") as fh:
        fh.write(line + "\n")


def git(*a, cwd=REPO, check=False):
    return subprocess.run(["git", *a], cwd=cwd, text=True, capture_output=True, check=check)


def seeded():
    f = SHARDS / "complete.txt"
    return set(f.read_text().split()) if f.exists() else set()


def setup(shards, of):
    SHARDS.mkdir(exist_ok=True); LOGS.mkdir(exist_ok=True)
    if not PY.exists():
        subprocess.run(["uv", "venv", "-q", "-p", "3.14", str(VENV)], check=True)
    subprocess.run(["uv", "pip", "install", "-q", "--python", str(PY), "-r", str(REPO / "requirements.txt")], check=True)
    git("fetch", "-q", "origin", "main")
    heads = [l.split("refs/heads/")[1] for l in git("ls-remote", "--heads", "origin").stdout.splitlines()]
    results = [h for h in heads if h.startswith("results-")]
    for h in results:
        git("fetch", "-q", "origin", h)
    files = {}
    for h in results:
        for p in git("ls-tree", "-r", "--name-only", f"origin/{h}", "out/").stdout.splitlines():
            parts = p.split("/")
            if len(parts) == 3:
                files.setdefault(parts[1], set()).add(parts[2])
    complete = sorted(w for w, fs in files.items() if all(n in fs for n in NEED))
    (SHARDS / "complete.txt").write_text("\n".join(complete) + "\n")
    works = [l.split("\t")[0] for l in (REPO / "works.tsv").read_text().splitlines() if l.strip()]
    log(f"setup: {len(complete)} works complete on {len(results)} results branches")
    for i in shards:
        D, b = SHARDS / f"s{i}", f"results-{i}"
        if not D.exists():
            start_at = f"origin/{b}" if b in results else "origin/main"
            git("worktree", "add", "-q", "-B", b, str(D), start_at, check=True)
        tracked = set(p.split("/")[1] for p in git("ls-tree", "-r", "--name-only", f"origin/{b}", "out/").stdout.splitlines()
                      if p.count("/") == 2) if b in results else set()
        n = 0
        for w in complete:
            if w in tracked:
                continue
            d = D / "out" / w
            d.mkdir(parents=True, exist_ok=True)
            for f in NEED:
                if not (d / f).exists():
                    (d / f).touch(); n += 1
        mine = [w for k, w in enumerate(works) if k % of == i]
        todo = [w for w in mine if not all((D / "out" / w / f).exists() for f in NEED)]
        log(f"shard {i}/{of}: {len(mine)} works, {len(todo)} to do ({n} placeholder files added)")


def pidfile(i): return LOGS / f"shard{i}.pid"


def running(i):
    try:
        pid = int(pidfile(i).read_text()); os.kill(pid, 0); return pid
    except Exception:
        return None


def start(i, of):
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
    with open(LOGS / f"shard{i}.log", "a") as fh:
        p = subprocess.Popen([str(PY), "cloud/run.py", "--shard", str(i), "--of", str(of), "--workers", str(WORKERS),
                              "--no-translate", "--base", BASE], cwd=SHARDS / f"s{i}", env=env,
                             stdout=fh, stderr=subprocess.STDOUT, start_new_session=True)
    pidfile(i).write_text(str(p.pid))
    log(f"started shard {i} pid {p.pid}")


def probe():
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
    try:
        out = subprocess.run(["claude", "-p", "--model", "haiku", "--output-format", "stream-json", "--verbose", "Say ok"],
                             cwd="/tmp", env=env, capture_output=True, text=True, timeout=180).stdout
    except Exception:
        return None
    for l in out.splitlines():
        try:
            d = json.loads(l)
        except Exception:
            continue
        if d.get("type") == "rate_limit_event":
            return d["rate_limit_info"]
    return None


def last_line(i):
    try:
        lines = [l for l in (LOGS / f"shard{i}.log").read_text().splitlines() if l.strip()]
        return lines[-1] if lines else ""
    except Exception:
        return ""


def push_partials(shards):
    skip = seeded() | drained()
    for i in shards:
        D = SHARDS / f"s{i}"
        for d in (D / "out").iterdir() if (D / "out").exists() else []:
            if d.is_dir() and d.name not in skip:
                git("add", "-f", f"out/{d.name}", cwd=D)
                git("reset", "-q", "--", f"out/{d.name}/pdf_render", cwd=D)
        if git("diff", "--cached", "--quiet", cwd=D).returncode == 0:
            continue
        git("commit", "-q", "-m", "partial: stopped at the weekly usage target", cwd=D)
        for _ in range(4):
            if git("push", "-q", "origin", f"HEAD:results-{i}", cwd=D).returncode == 0:
                log(f"shard {i}: pushed partials"); break
            git("pull", "-q", "--rebase", "origin", f"results-{i}", cwd=D); time.sleep(5)


def stop_all(shards):
    for sig in (signal.SIGTERM, signal.SIGKILL):
        for i in shards:
            pid = running(i)
            if pid:
                try:
                    os.killpg(pid, sig)
                except Exception:
                    pass
        time.sleep(20)


PDFS = Path(os.environ.get("PDF_CACHE", "/tmp/pdfs"))      # run.py keeps a work's PDF here while it works on it
DRAIN = SHARDS / "drain.txt"                               # placeholder files made to let the shards finish


def busy_works(shards, of):
    """The work each running shard is on: the newest PDF among its works (run.py downloads a work's PDF first and
    deletes it last; older PDFs in the cache are leftovers of stopped runs)."""
    works = [l.split("\t")[0] for l in (REPO / "works.tsv").read_text().splitlines() if l.strip()]
    shard_of = {w: k % of for k, w in enumerate(works)}
    newest = {}
    for p in PDFS.glob("*.pdf"):
        i = shard_of.get(p.stem)
        if i in shards and running(i) and (i not in newest or p.stat().st_mtime > newest[i].stat().st_mtime):
            newest[i] = p
    return {p.stem for p in newest.values()}


def drain(shards, of):
    """At the target: let every shard finish the work it is on (all its steps), and start no new one. run.py skips a
    work whose book.json, ocr_regels.json and toc_context.json exist, so the works not yet begun get empty placeholders
    (listed in drain.txt, never committed, removed by undrain). A work is in progress while its PDF is in PDFS."""
    busy = busy_works(shards, of)
    works = [l.split("\t")[0] for l in (REPO / "works.tsv").read_text().splitlines() if l.strip()]
    made = []
    for i in shards:
        out = SHARDS / f"s{i}" / "out"
        for k, w in enumerate(works):
            if k % of != i or w in busy:
                continue
            for f in NEED:
                p = out / w / f
                if not p.exists():
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.touch(); made.append(str(p))
    with open(DRAIN, "a") as fh:
        fh.write("".join(m + "\n" for m in made))
    log(f"drain: {len(made)} placeholder files; works in progress: {sorted(busy)}")


def drained():
    return set(Path(l).parent.name for l in DRAIN.read_text().split()) if DRAIN.exists() else set()


def unblock_busy(shards, of):
    """A work that began just as the placeholders were made (its PDF appeared) must not keep them: run.py would skip
    its OCR check and contents and commit the empty files. Transcription takes minutes, so a check each minute is in time."""
    if not DRAIN.exists():
        return
    busy = busy_works(shards, of)
    keep = []
    for l in DRAIN.read_text().split():
        p = Path(l)
        if p.parent.name in busy:
            if p.exists() and p.stat().st_size == 0:
                p.unlink()
            log(f"drain: {p.parent.name} began meanwhile; its placeholder {p.name} removed")
        else:
            keep.append(l)
    DRAIN.write_text("".join(k + "\n" for k in keep))


def undrain():
    if DRAIN.exists():
        for l in DRAIN.read_text().split():
            p = Path(l)
            if p.exists() and p.stat().st_size == 0:
                p.unlink()
                try:
                    p.parent.rmdir()
                except OSError:
                    pass
        DRAIN.unlink()
        log("undrain: placeholders removed")


def watch(shards, of, minutes):
    t_end = time.time() + minutes * 60
    restarts = {}
    while True:
        info = probe() or {}
        u = info.get("unifiedWindows", {}).get("seven_day", {}).get("utilization")
        alive = [i for i in shards if running(i)]
        log(f"weekly={u} status={info.get('status')} type={info.get('rateLimitType')} resets={info.get('resetsAt')} "
            f"alive={alive}")
        if (u is not None and u >= TARGET) or DRAIN.exists():
            log("TARGET reached: each shard finishes the work it is on, then stops")
            drain(shards, of)
            unblock_busy(shards, of)
            while any(running(i) for i in shards):
                time.sleep(60)
                unblock_busy(shards, of)
            log(f"all shards stopped: {[last_line(i)[:100] for i in shards]}")
            push_partials(shards)
            undrain()
            print("EXIT target", flush=True); return
        for i in shards:
            if i in alive:
                continue
            ll = last_line(i)
            if "usage limit reached" in ll:
                if info.get("status") == "allowed":
                    log(f"shard {i} had stopped on the usage limit; restarting"); start(i, of)
            elif restarts.get(i, 0) < 3 and ("Traceback" in (LOGS / f"shard{i}.log").read_text()[-3000:] or "Error" in ll):
                restarts[i] = restarts.get(i, 0) + 1
                log(f"shard {i} died ({ll[:120]}); restarting once")
                git("worktree", "prune")
                for lock in (REPO / ".git" / "worktrees" / f"s{i}").glob("*.lock"):
                    lock.unlink()
                start(i, of)
        if not any(running(i) for i in shards) and not any("usage limit reached" in last_line(i) for i in shards):
            print("EXIT all shards finished", flush=True); return
        if time.time() > t_end:
            print("EXIT check-in", flush=True); return
        time.sleep(300)


def todo(of):
    """The works of works.tsv not yet complete on any results-* branch: shard (of `of`), pages, state."""
    heads = [l.split("refs/heads/")[1] for l in git("ls-remote", "--heads", "origin").stdout.splitlines()]
    results = [h for h in heads if h.startswith("results-")]
    git("fetch", "-q", "origin", *results)
    files, failed = {}, {}
    for h in results:
        for p in git("ls-tree", "-r", "-l", f"origin/{h}", "out/").stdout.splitlines():
            meta, path = p.split("\t", 1)
            parts = path.split("/")
            if len(parts) == 3:
                files.setdefault(parts[1], set()).add(parts[2])
                if parts[2] == "failed.txt" and int(meta.split()[3]) > 0:
                    failed[parts[1]] = h
    rows = [l.split("\t") for l in (REPO / "works.tsv").read_text().splitlines() if l.strip()]
    out = ["work\tshard\tpages\tstate"]
    counts = {}
    for k, (w, pages, *_) in enumerate(rows):
        fs = files.get(w, set())
        if all(n in fs for n in NEED):
            state = "done, with failed pages" if w in failed else "done"
        elif "book.json" in fs:
            state = "transcribed, later steps missing"
        elif fs:
            state = "started (no book.json)"
        else:
            state = "not started"
        counts[state] = counts.get(state, 0) + 1
        if state != "done":
            out.append(f"{w}\t{k % of}\t{pages}\t{state}")
    f = REPO / "todo.tsv"
    f.write_text("\n".join(out) + "\n")
    for state, n in sorted(counts.items()):
        print(f"{n:5d}  {state}")
    print(f"list: {f}")


def parse_range(s):
    a, _, b = s.partition("-")
    return list(range(int(a), int(b or a) + 1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["setup", "start", "watch", "stop", "todo"])
    ap.add_argument("--of", type=int, default=50)
    ap.add_argument("--shards", default="0-49", help="e.g. 10-19")
    ap.add_argument("--minutes", type=float, default=110)
    a = ap.parse_args()
    sh = parse_range(a.shards)
    if a.cmd == "todo":
        todo(a.of)
    elif a.cmd == "setup":
        setup(sh, a.of)
    elif a.cmd == "start":
        for i in sh:
            if not running(i):
                start(i, a.of)
    elif a.cmd == "watch":
        watch(sh, a.of, a.minutes)
    else:
        stop_all(sh); push_partials(sh)
