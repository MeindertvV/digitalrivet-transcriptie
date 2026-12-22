"""Each candidate's kind by its typography: chapter, caps, right, center, side, runin, or none (- with why).
The measures are Kersten's, in points of its scan (body line 11.6, full line 617), times the book's K for heights and
KW for distances across the page (book.body)."""
import json, re, sys
c = json.load(open(sys.argv[1]))
ENUM = re.compile(r"^(§\s*\d+|[IVX]+|[A-Z]|[a-z]|\d+e?)\.\s")
def kind(x):
    if "lg" not in x or x["match"] < 0.85: return "-nomatch"
    t, it, K, KW = x["t"], x.get("ital") or 0, x["K"], x["KW"]
    lg, rg, ht = x["lg"] / KW, x["rg"] / KW, x["ht"] / K
    alone1 = x["vis"] == 1
    if x["caps"] > 0.7 and ht >= 16 and abs(lg - rg) < 40: return "chapter"
    if x["caps"] > 0.7 and abs(lg - rg) < 40 and lg > 30 and len(t) > 4: return "caps"
    if rg <= 15 and lg >= 60 and x["vis"] <= 2: return "right"
    if abs(lg - rg) < 40 and lg > 60: return "center"
    if x["vis"] == 2 and x.get("lgL", 0) / KW >= 60 and x.get("rgL", 99 * KW) / KW <= 15 and (x.get("italL") or 0) >= 0.7:
        return "runin"
    if not alone1: return "-wrapped"
    if ht < 10.5 and it < 0.5: return "-small"
    if t.rstrip()[-1:] in ":;,": return "-leadin"
    if it >= 0.7: return "side"
    if x["h"] and abs(lg - rg) < 10 and lg > 10: return "center"   # a long centred heading the text has as one
    return "-roman"
for x in c: x["kind"] = kind(x)
json.dump(c, open(sys.argv[2], "w"), ensure_ascii=False)
from collections import Counter
print(Counter(x["kind"] for x in c))
print("old headings by kind:", Counter(x["kind"] for x in c if x["h"]))
