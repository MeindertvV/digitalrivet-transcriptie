"""Every translated work as an interlinear text without a model: sentences/interlinear.py --via none --pair lexical
--site-only for each work with a translation_en.json, into data/<work>/interlinear_en/site/<work>/en/ (the reader's
files; not yet on the site: that is a step of its own, on the owner's word). The pairing and linking are done in the
cloud (owner, 2-12: "wel in de cloud!"; links.json.gz, ops/cloud/import_interlinear.sh): with --from-cloud only the
works whose links came, each in seconds; without, a work without links is linked here (minutes a work).

  python sentences/interlinear_all.py [--until EPOCH] [--only FILE] [--jobs 2] [--dry]

Owner, 2-12: "Bereid voor en geef instructies hoe ik ze allemaal kan koppelen". The smallest work first; a work is
done when its site/.../index.json is newer than its translation, so a run that stopped goes on where it was, and a
work translated again is done again. A work whose interlinear is on the site by a model (frontend/data/interlinear,
W05886 by Haiku) is left alone; the ones made here are put there by sitebuild/build_interlinear.py. The memory of the
interlinears by a model (link.Priors) is made once per run, in backend/logs/interlinear_priors.json. No model, no credit: some 14 hours of one processor for all works (W05886:
113,000 words in 42 s, 550 MB), so a night job (ops/night/jobs/interlineair.sh) over two nights with two jobs.
Ends 0 when every work is done, 75 when the end time came first.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from common import paths  # noqa: E402
from common.works import id_of  # noqa: E402

SITE = paths.INTERLINEAR_SITE


def by_model(site: Path) -> set[str]:
    """The works on the site whose interlinear a model made (W05886 by Haiku), not this script."""
    out = set()
    for f in site.glob("*/*/index.json"):
        try:
            model = json.loads(f.read_text(encoding="utf-8")).get("model")
        except (OSError, ValueError):
            continue
        if model and model != "none":
            out.add(f.parent.parent.name)
    return out


def todo(only: set[str] | None, site: Path = SITE, cloud: bool = False) -> list[tuple[int, Path]]:
    """(size, translation) of the works still to do, the smallest first; with cloud only those whose links came from
    the cloud (interlinear_en/links.json.gz), done when the reader's files are newer than them too."""
    on_site = by_model(site)
    out = []
    for src in sorted(paths.DATA.glob("*/translation_en.json")):
        wid = id_of(src.parent.name)
        if wid in on_site or (only is not None and wid not in only):
            continue
        if cloud and not (src.parent / "interlinear_en" / "links.json.gz").exists():
            continue
        if made(src):
            continue
        out.append((src.stat().st_size, src))
    return sorted(out)


def made(src: Path) -> bool:
    """The reader's files of this translation are there and newer than it and the cloud's links (if any)."""
    done = src.parent / "interlinear_en" / "site" / id_of(src.parent.name) / "en" / "index.json"
    links = src.parent / "interlinear_en" / "links.json.gz"
    newest = max(src.stat().st_mtime, links.stat().st_mtime if links.exists() else 0)
    return done.exists() and done.stat().st_mtime >= newest


def one(src: Path, priors: Path) -> tuple[Path, int, str]:
    out = src.parent / "interlinear_en"
    out.mkdir(exist_ok=True)
    cmd = [sys.executable, str(BACKEND / "sentences" / "interlinear.py"), "--src", str(src), "--out", str(out),
           "--via", "none", "--pair", "lexical", "--site-only"] + (["--priors", str(priors)] if priors.exists() else [])
    if (out / "links.json.gz").exists():
        cmd += ["--from-links", str(out / "links.json.gz")]      # the cloud's pairs and links: only the files made here
    with open(out / "interlinear.log", "w") as log:
        rc = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, env={**os.environ, "PYTHONIOENCODING": "utf-8"}).returncode
    lines = (out / "interlinear.log").read_text(errors="replace").strip().splitlines()
    return src, rc, (lines[-1] if lines and rc else "")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--until", type=float, help="stop starting works after this time (epoch seconds)")
    ap.add_argument("--only", type=Path,
                    help="only the works in this file (one number or folder name a line)")
    ap.add_argument("--jobs", type=int, default=2, help="works at a time (default 2; about 550 MB each)")
    ap.add_argument("--dry", action="store_true", help="only count what is still to do")
    ap.add_argument("--site", type=Path, default=SITE, help="the reader's interlinears (default: the site's)")
    ap.add_argument("--from-cloud", action="store_true",
                    help="only the works whose links came from the cloud (links.json.gz): seconds a work, not minutes")
    a = ap.parse_args()
    only = {id_of(x.split()[0]) for x in a.only.read_text().splitlines() if x.strip()} if a.only else None
    works = todo(only, a.site, a.from_cloud)
    print(f"{len(works)} works to do", flush=True)
    if a.dry or not works:
        return 0
    paths.refuse_foreign(paths.DATA)          # from the dev copy only with PRDL_WRITE_LIVE=1 (the night job sets it)
    priors = paths.LOGS / "interlinear_priors.json"
    if models := by_model(a.site):
        from sentences.link import Priors
        from sentences.morph import Analyzer
        paths.LOGS.mkdir(parents=True, exist_ok=True)
        ours = {f.parent.parent.name for f in a.site.glob("*/*/index.json")} - models
        Priors.from_site([a.site], Analyzer(), skip=ours).save(priors)
    else:
        priors.unlink(missing_ok=True)
    left, failed, done = list(works), 0, 0

    def next_work():
        while left:
            if a.until and time.time() >= a.until:
                return None
            return left.pop(0)[1]
        return None

    def worker():
        nonlocal failed, done
        while (src := next_work()) is not None:
            src, rc, why = one(src, priors)
            done += 1
            if rc:
                failed += 1
                print(f"   {src.parent.name}: failed ({rc}) {why}", flush=True)
            if done % 50 == 0:
                print(f"   {done} done, {len(left)} left", flush=True)

    with ThreadPoolExecutor(a.jobs) as pool:
        for f in [pool.submit(worker) for _ in range(a.jobs)]:
            f.result()
    print(f"{done} works done ({failed} failed), {len(left)} left", flush=True)
    return 75 if left else (1 if failed else 0)


if __name__ == "__main__":
    sys.exit(main())
