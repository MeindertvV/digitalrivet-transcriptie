"""Every text line of the naslag pages, with its classes and italic share: lines.json."""
import json, re, sys, html
from pathlib import Path
src = Path(sys.argv[1]); out = []
LINE = re.compile(r'(?:<a class="anchor" id="(h\d+)"></a>)?<div class="(l[^"]*)"[^>]*><span class="n">(\d+)</span><span class="t">(.*?)</span></div>(?=<div|<a class="anchor"|</div>)', re.S)
for c in sorted(src.glob("*.json"), key=lambda p: int(p.stem)):
    for sec in json.loads(c.read_text())["pages"]:
        pg = int(re.search(r'id="p(\d+)"', sec).group(1))
        for m in LINE.finditer(sec):
            raw = m.group(4)
            plain = html.unescape(re.sub(r"<[^>]+>", "", raw)).strip()
            ital = "".join(html.unescape(re.sub(r"<[^>]+>", "", x)) for x in re.findall(r"<i>(.*?)</i>", raw))
            cls = m.group(2).split()
            h = next((int(x[1]) for x in cls if re.fullmatch(r"h\d", x)), 0)
            out.append({"p": pg, "n": int(m.group(3)), "a": m.group(1), "h": h, "p0": "p0" in cls, "nt": "nt" in cls,
                        "t": plain, "it": round(len(re.sub(r"\W", "", ital)) / max(1, len(re.sub(r"\W", "", plain))), 2)})
Path(sys.argv[2]).write_text(json.dumps(out, ensure_ascii=False))
print(len(out), sum(1 for x in out if x["h"]))
