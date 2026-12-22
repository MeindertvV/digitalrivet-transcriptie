"""Which works of the site lack printed pages: from their meta.json only, without the scans.

    python survey.py <dir of <work>.json, the works' meta.json> > survey.json

For every work with a scan (naslag.scan.at), from its first to its last printed page in arabic numbers (the site
numbers roman pages from 10001: they are left out):
- "bad_at": pages whose scan in `at` does not lie between the scans of the pages around it, a slip in `at` (the
  reader shows another scan beside the page's text). They are left out of what follows.
- "runs": runs of printed pages that `at` does not have, [first, last, scans between]. With as many scans between
  as pages, the scan has them and the site lacks them: their text is on the site's page before (pages.py says where
  it begins), or the site has no text for them. With no scan between, the scan has no such pages either (a leaf
  lacking in the scan, or the print skips the numbers); with some, but fewer, it cannot be told from here.
- "contents": the entries of the site's contents on a page before a run with its scans: some may be on a lacking page.
"""
import json, sys
from pathlib import Path
sys.path.insert(0, __import__("os").path.dirname(__file__)); import book



out = {}
for f in sorted(Path(sys.argv[1]).glob("*.json")):
    m = json.loads(f.read_text())
    ok, bad = book.at_pages(m)
    if len(ok) < 2: continue
    runs = [[a + 1, b - 1, sb - sa - 1] for (a, sa), (b, sb) in zip(ok, ok[1:]) if b - a > 1]
    if not (bad or runs): continue
    full = {r[0] - 1 for r in runs if r[2] >= r[1] - r[0] + 1}
    out[f.stem] = {"pages": len(ok) + len(bad), "printed": [ok[0][0], ok[-1][0]], "bad_at": bad, "runs": runs,
                   "contents": [x for x in m.get("toc") or [] if x[2] in {"bl. %d" % p for p in full}]}
print("{\n" + ",\n".join("%s: %s" % (json.dumps(k), json.dumps(v, ensure_ascii=False)) for k, v in out.items()) + "\n}")
