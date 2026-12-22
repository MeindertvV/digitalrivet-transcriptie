"""What the tools share: the book's body size, the scan of a printed page, the margins of a scan."""
import json, re, statistics


def body(vl):
    """H, the height of a line of body text, and W, the width of a full line, measured on the whole scan; K = H / 11.6
    and KW = W / 617 scale the measures, which are Kersten's (H 11.6, W 617), to this book: K the heights and the space
    between lines, KW the distances across the page and the size of the letters (an OCR's word boxes can be much
    taller than its letters: Bavinck's are 14 for a full line of 295)."""
    widths = sorted(v[2] - v[0] for vs in vl.values() for v in vs)
    W = widths[int(len(widths) * 0.9)]
    H = statistics.median(v[4] for vs in vl.values() for v in vs if v[2] - v[0] > 0.85 * W)
    return H, W, H / 11.6, W / 617


def scans(arg):
    """The scan (0-based) of a printed page: scans.json {page: scan} from meta.json's naslag.scan.at, or one offset."""
    if arg.lstrip("-").isdigit(): return lambda p, o=int(arg): p + o
    m = json.load(open(arg)); return lambda p: m.get(str(p))


def margins(vs, K, KW):
    """The left and right edge of the text block of a scan: the median ends of its full lines."""
    full = [v for v in vs if v[2] - v[0] > 450 * KW and v[4] > 10.5 * K]
    if len(full) < 3: full = [v for v in vs if v[2] - v[0] > 300 * KW] or vs
    return statistics.median(v[0] for v in full), statistics.median(v[2] for v in full)


norm = lambda s: re.sub(r"[^a-zà-ÿ]", "", s.lower())


def at_pages(meta):
    """meta.json's naslag.scan.at as (printed page, scan 1-based), the arabic pages only (the site numbers roman pages
    from 10001), and of those the most whose scans go up with them: a page whose scan is out of that order is a slip
    in `at` (the second list)."""
    import bisect
    at = sorted((p, s) for p, s in ((meta.get("naslag") or {}).get("scan") or {}).get("at") or []
                if isinstance(p, int) and p < 10000)
    tails, idx, prev = [], [], [None] * len(at)
    for i, (_, s) in enumerate(at):
        k = bisect.bisect_right(tails, s)
        if k == len(tails): tails.append(s); idx.append(i)
        else: tails[k] = s; idx[k] = i
        prev[i] = idx[k - 1] if k else None
    ok, i = [], idx[-1] if idx else None
    while i is not None: ok.append(at[i]); i = prev[i]
    ok = ok[::-1]; keep = set(ok)
    return ok, [p for p, s in at if (p, s) not in keep]
