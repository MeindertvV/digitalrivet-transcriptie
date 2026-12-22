"""The slant of a line of print on the scan: the shear at which its vertical strokes stand sharpest (italic ~0.2)."""
import numpy as np, pymupdf
SHEARS = np.round(np.arange(-0.10, 0.41, 0.025), 3)
def ink(doc, scan, bbox, zoom):
    x0, y0, x1, y1 = bbox
    pix = doc[scan].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=pymupdf.Rect(x0 - 2, y0 - 1, x1 + 2, y1 + 1), colorspace=pymupdf.csGRAY)
    a = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width).astype(float)
    return (a < 128).astype(float)
def word_slant(a):
    h, w = a.shape
    if h < 5 or a.sum() < 20: return None
    ys = np.arange(h) - h / 2
    best, bs = -1, 0
    for s in SHEARS:
        prof = np.zeros(w + 2 * h)
        for y in range(h):
            off = int(round(h + s * ys[y]))      # shift the row right by s*(y-mid): undoes a slant of s
            prof[off:off + w] += a[y]
        score = (np.diff(prof) ** 2).sum()
        if score > best: best, bs = score, s
    return float(bs)
def slant(doc, scan, words, KW=1.0):
    """words: [(x0,y0,x1,y1)] of one line; the share of the ink in italic words and the median slant.
    KW: the book's line width over Kersten's, so that a letter has as many pixels as there."""
    res = []
    for b in words:
        a = ink(doc, scan, b, 2.5 / KW)
        s = word_slant(a)
        if s is not None: res.append((s, a.sum()))
    if not res: return None, None
    tot = sum(w for _, w in res)
    return round(sum(w for s, w in res if s >= 0.1) / tot, 2), float(np.median([s for s, _ in res]))
