"""Each candidate's kind by its typography: chapter, caps, right, center, side, or none (- with why)."""
import json, re, sys
c = json.load(open(sys.argv[1]))
ENUM = re.compile(r"^(§\s*\d+|[IVX]+|[A-Z]|[a-z]|\d+e?)\.\s")
def kind(x):
    if "lg" not in x or x["match"] < 0.85: return "-nomatch"
    t, lg, rg, ht, it = x["t"], x["lg"], x["rg"], x["ht"], x.get("ital") or 0
    alone1 = x["vis"] == 1
    if x["caps"] > 0.7 and ht >= 16 and abs(lg - rg) < 40: return "chapter"
    if x["caps"] > 0.7 and abs(lg - rg) < 40 and lg > 30 and len(t) > 4: return "caps"
    if rg <= 15 and lg >= 60 and x["vis"] <= 2: return "right"
    if abs(lg - rg) < 40 and lg > 60: return "center"
    if x["vis"] == 2 and x.get("lgL", 0) >= 60 and x.get("rgL", 99) <= 15 and (x.get("italL") or 0) >= 0.7:
        return "runin"
    if not alone1: return "-wrapped"
    if ht < 10.5 and it < 0.5: return "-small"
    if t.rstrip()[-1:] in ":;,": return "-leadin"
    if it >= 0.7: return "side"
    return "-roman"
for x in c: x["kind"] = kind(x)
json.dump(c, open(sys.argv[2], "w"), ensure_ascii=False)
from collections import Counter
print(Counter(x["kind"] for x in c))
print("old headings by kind:", Counter(x["kind"] for x in c if x["h"]))
