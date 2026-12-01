"""The interlinear as one HTML page: per bead the Latin sentence, the word columns (form, root, code,
gloss of the root, gloss of the form, English word) and the English sentence. Every row can be
switched off, as in the reading options of Logos."""

import html
import json

from sentences.morph import describe

ROWS = [("la", "Latin sentence"), ("form", "Latin word"), ("lemma", "Root (lemma)"),
        ("code", "Determination"), ("root", "Root meaning"), ("gloss", "Word meaning"),
        ("en", "English word"), ("ensent", "English sentence"), ("notes", "References")]

CSS = """
:root{--bg:#fbfaf7;--fg:#1d1c1a;--muted:#6b675f;--line:#e4e0d6;--accent:#7a3b1d;--code:#2f5d8a;
--haiku:#a0521b;--chip:#f1ede4;--en:#3f6b3a}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#17181a;--fg:#e8e6e1;
--muted:#9b978e;--line:#2c2e31;--accent:#e2a07a;--code:#8fb8e3;--haiku:#e9a86b;--chip:#24262a;--en:#9ccc94}}
:root[data-theme=dark]{--bg:#17181a;--fg:#e8e6e1;--muted:#9b978e;--line:#2c2e31;--accent:#e2a07a;
--code:#8fb8e3;--haiku:#e9a86b;--chip:#24262a;--en:#9ccc94}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.45 "Segoe UI",system-ui,sans-serif}
header{position:sticky;top:0;z-index:2;background:var(--bg);border-bottom:1px solid var(--line);
padding:10px 16px;display:flex;flex-wrap:wrap;gap:6px 14px;align-items:center}
header h1{font:600 16px Georgia,serif;margin:0 12px 0 0}
header label{font-size:13px;color:var(--muted);white-space:nowrap;cursor:pointer}
main{max-width:1200px;margin:0 auto;padding:8px 16px 60px}
.unit{border-bottom:1px solid var(--line);padding:18px 0}
.unit h2{font:600 15px Georgia,serif;color:var(--accent);margin:0 0 8px}
.bead{margin:0 0 18px}
.la{font:italic 17px/1.5 Georgia,"Times New Roman",serif;margin:0 0 6px}
.ensent{color:var(--en);margin:6px 0 0;font-size:15px}
.words{display:flex;flex-wrap:wrap;gap:10px 4px;align-items:flex-start}
.w{display:flex;flex-direction:column;align-items:center;text-align:center;padding:2px 5px;
border-radius:4px;min-width:2.2em}
.w:hover{background:var(--chip)}
.w>span{display:block;white-space:nowrap;line-height:1.35}
.form{font:17px Georgia,serif}
.lemma{font:italic 14px Georgia,serif;color:var(--muted)}
.code{font:12px Consolas,monospace;color:var(--code);letter-spacing:.02em}
.root{font-size:13px;color:var(--muted)}
.gloss{font-size:13.5px;font-weight:600}
.en{font-size:13px;color:var(--en)}
.w.haiku .lemma,.w.haiku .code{color:var(--haiku)}
.w.haiku .code::after{content:"*"}
.p{font:17px Georgia,serif;align-self:flex-start;margin-left:-4px;padding-top:2px}
.notes{font-size:13px;color:var(--muted);margin-top:4px}
.legend{font-size:12.5px;color:var(--muted);margin:14px 0 0;line-height:1.6}
.empty{opacity:.35}
#tip{position:fixed;z-index:5;max-width:340px;background:var(--fg);color:var(--bg);font-size:12.5px;
padding:7px 9px;border-radius:5px;pointer-events:none;display:none;line-height:1.4}
"""

JS = """
const KEY='interlinear-rows';
let off={};try{off=JSON.parse(localStorage.getItem(KEY)||'{}')}catch(e){}
document.querySelectorAll('header input').forEach(cb=>{
  const r=cb.dataset.row;cb.checked=!off[r];apply(r,cb.checked);
  cb.addEventListener('change',()=>{off[r]=!cb.checked;apply(r,cb.checked);
    try{localStorage.setItem(KEY,JSON.stringify(off))}catch(e){}});
});
function apply(r,on){document.querySelectorAll('.'+r).forEach(e=>e.style.display=on?'':'none')}
const tip=document.getElementById('tip');
document.addEventListener('mouseover',e=>{const w=e.target.closest('.w');
  if(!w||!w.dataset.tip){tip.style.display='none';return}
  tip.textContent=w.dataset.tip;tip.style.display='block'});
document.addEventListener('mousemove',e=>{tip.style.left=Math.min(e.clientX+14,innerWidth-350)+'px';
  tip.style.top=(e.clientY+16)+'px'});
"""


def esc(s):
    return html.escape(s or "")


def columns(tokens):
    """The word columns of a bead; a sign of punctuation goes behind the word before it."""
    out, trail = [], ""
    for t in reversed(tokens):
        if t["kind"] == "punct":
            trail = t["form"] + trail
            continue
        out.append(word(t, trail))
        trail = ""
    if trail:
        out.append(f'<span class="p form">{esc(trail)}</span>')
    return "".join(reversed(out))


def word(t, trail=""):
    if t["kind"] in ("punct", "number"):
        return f'<span class="p form">{esc(t["form"] + trail)}</span>'
    tip = [describe(t.get("code", "")) or "", t.get("senses", "")]
    if t.get("source") == "haiku":
        tip.append("Not in Whitaker's Words: analysis by Haiku.")
    elif t.get("n_cands", 0) > 1:
        tip.append(f"Haiku chose 1 of {t['n_cands']} analyses.")
    cls = "w haiku" if t.get("source") == "haiku" else "w"
    cells = f'<span class="form">{esc(t["form"] + trail)}</span>' + "".join(
        f'<span class="{r}{"" if t.get(r) else " empty"}">{esc(t.get(r)) or "–"}</span>'
        for r in ("lemma", "code", "root", "gloss", "en"))
    return f'<span class="{cls}" data-tip="{esc(chr(10).join(x for x in tip if x))}">{cells}</span>'


def render(doc) -> str:
    title = doc.get("title") or f"{doc['work']} {doc['from']}–{doc['to']}"
    head = "".join(f'<label><input type="checkbox" data-row="{r}" checked> {esc(n)}</label>' for r, n in ROWS)
    body = []
    for u in doc["units"]:
        body.append(f'<section class="unit"><h2>Thesis {esc(u["num"]) or esc(u["id"])}</h2>')
        for b in u["beads"]:
            body.append(f'<div class="bead"><p class="la">{esc(b["la"])}</p><div class="words">')
            body.append(columns(b["tokens"]))
            body.append(f'</div><p class="ensent">{esc(b["en"])}</p></div>')
        if u["notes_la"]:
            body.append(f'<p class="notes">{" · ".join(esc(n) for n in u["notes_la"])}</p>')
        body.append("</section>")
    legend = ('<p class="legend">Codes: V verb (tense P present, I imperfect, F future, R perfect, L pluperfect, '
              'T future perfect; voice A active, P passive, D deponent; mood I indicative, S subjunctive, '
              'M imperative, N infinitive, P participle, G gerund, D gerundive, U supine; person; number S/P). '
              'N noun (C common, P proper; case N G D A B=ablative V L; number; gender M F N C). J adjective '
              '(case number gender; C comparative, S superlative). R pronoun (P personal, D demonstrative, '
              'R relative, I interrogative/indefinite, X reflexive, A pronominal adjective). B adverb, '
              'C conjunction, P preposition, I interjection, M numeral, X other. '
              '<span style="color:var(--haiku)">Orange*</span>: not in Whitaker\'s Words, analysis by Haiku. '
              f'Sentences paired by Bertalign (LaBSE); analyses chosen in context by {esc(doc["model"])}.</p>')
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>Interlinear {esc(doc["work"])}</title>'
            f'<style>{CSS}</style></head><body><header><h1>{esc(title)}</h1>{head}</header>'
            f'<main>{"".join(body)}{legend}</main><div id="tip"></div><script>{JS}</script></body></html>')


if __name__ == "__main__":
    import sys
    from pathlib import Path
    src = Path(sys.argv[1])
    doc = json.loads(src.read_text(encoding="utf-8"))
    src.with_suffix(".html").write_text(render(doc), encoding="utf-8")
