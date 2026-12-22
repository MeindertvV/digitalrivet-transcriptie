"""The visual lines of each scan of the PDF's OCR layer: vlines.json {scan: [[x0,y0,x1,y1,height,text,words]]}.

Sizes are those of the PDF; a word's height is its OCR box. K is the book's typical word height over Kersten's 11.6:
the measures below are Kersten's, times K."""
import json, sys, statistics
import pymupdf
doc = pymupdf.open(sys.argv[1]); res = {}
K = statistics.median(round(w[3] - w[1], 1) for i in range(0, len(doc), 5) for w in doc[i].get_text("words")) / 11.6
for i, page in enumerate(doc):
    words = page.get_text("words")      # x0,y0,x1,y1,word,block,line,wno
    words.sort(key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    lines = []
    for w in words:
        cy = (w[1] + w[3]) / 2
        for L in lines:
            ov = min(L["y1"], w[3]) - max(L["y0"], w[1])
            if ov >= 0.5 * min(w[3] - w[1], L["y1"] - L["y0"]) and abs(L["cy"] - cy) < 7 * K:
                L["w"].append(w); L["x0"] = min(L["x0"], w[0]); L["x1"] = max(L["x1"], w[2])
                L["y0"] = min(L["y0"], w[1]); L["y1"] = max(L["y1"], w[3])
                L["cy"] = statistics.median((x[1] + x[3]) / 2 for x in L["w"]); break
        else:
            lines.append({"cy": cy, "x0": w[0], "x1": w[2], "y0": w[1], "y1": w[3], "w": [w]})
    out = []
    for L in sorted(lines, key=lambda L: L["cy"]):
        ws = sorted(L["w"], key=lambda w: w[0])
        out.append([round(min(w[0] for w in ws)), round(min(w[1] for w in ws)), round(max(w[2] for w in ws)),
                    round(max(w[3] for w in ws)), round(statistics.median(w[3] - w[1] for w in ws), 1),
                    " ".join(w[4] for w in ws), [[round(c, 1) for c in w[:4]] for w in ws]])
    res[i] = out
json.dump(res, open(sys.argv[2], "w"), ensure_ascii=False)
print(len(res))
