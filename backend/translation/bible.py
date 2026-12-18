"""The two Bibles of the study of the Statenvertaling and Tremellius-Junius, each in the other's language, with their notes
(owner, 15-12: "Maak hiertoe een nederlandse vertaling van de JT (Haiku) en een latijnse vertaling van de SV (haiku)";
"Ook het NT-syro, apart"). Reads what bible_text/sv_jt.py sources wrote in paths.SV_JT; only Haiku (common/llm.py).

    python translation/bible.py sv [--books Genesis,Mattheus] [--chapters 1-3] [--limit N] [--dry]   # SV_JT/sv_la.jsonl
    python translation/bible.py jt [--parts OT,Apo,Beza,Syr] [--books ...] [--limit N] [--dry]        # SV_JT/jt_nl.jsonl
    python translation/bible.py prefaces                                                              # SV_JT/prefaces_nl.json
    ... --via claude      through the subscription (common/via_claude.py), when the API's credit is gone

A chapter goes in pieces of about WORDS words, a verse never apart from its notes; each line has an id ([v5] the verse,
[v5.2] its second note) and the answer gives each id once (prompts/bible_translate_la.txt, _nl.txt, with the glossary
of the Synopsis, prompts/glossary_nl.txt). An answer is checked per id: what is missing, empty, much too short or long,
or in another script is asked again on its own, once. A piece answered is not asked again (SV_JT/<name>/done.jsonl, its
ids and their translation, the model, the tokens and the cost); the file of the translation is made from done.jsonl:
  sv_la.jsonl   per verse {"key", "text", "notes": [{"word", "text"}]}
  jt_nl.jsonl   per verse {"part", "key", "text", "notes": [{"mark", "word", "text"}]}
--batch sends the pieces as message batches (half the price), collected again by a later run while they are open
(<name>/batches.json). --dry counts the pieces and the words, and asks nothing. Effort medium: with low Haiku fell back on
the Bibles it knows (Gen. 1:2 of the Statenvertaling as the Vulgate's "inanis et vacua ... ferebatur", Junius's
"incubabat" as the Statenvertaling's "zweefde"; trial of 15-12 in testset/work/svjt/proef_low).
"""
import argparse
import json
import re
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # backend/: common/
from common import llm  # noqa: E402
from common.asking import Asker  # noqa: E402
from common.bible import BOOKS  # noqa: E402
from common.paths import PROMPTS, SV_JT  # noqa: E402
from translation.validate import foreign_script  # noqa: E402

WORDS = 700            # words of the source in one request (verses with their notes)
AT_ONCE = 8            # requests at a time
MAX_TOKENS = 16000
EFFORT = "medium"      # low kept only half of the italics in the pilot of translate.py
LINE = re.compile(r"^\s*\[(v\d+(?:\.\d+)?)\]\s?(.*)$")
TEXTS = {
    "sv": {"src": "sv.jsonl", "out": "sv_la.jsonl", "prompt": "bible_translate_la.txt", "to": "Latin",
           "about": "the Statenvertaling, the Dutch Bible of the Synod of Dort (1637), with the translators' kanttekeningen, "
                    "in the text of the edition of 1888"},
    "jt": {"src": "jt.jsonl", "out": "jt_nl.jsonl", "prompt": "bible_translate_nl.txt", "to": "Dutch",
           "about": {"OT": "the Old Testament of Immanuel Tremellius and Franciscus Junius, translated from the Hebrew "
                           "(Frankfurt 1575-1579; text of Hanau 1603), with their scholia",
                     "Apo": "the Apocrypha as Franciscus Junius translated them, partly from the Greek (Hanau 1603), with "
                            "his notes",
                     "Beza": "the New Testament of Theodorus Beza, translated from the Greek, as the Bible of Tremellius "
                             "and Junius prints it (Hanau 1603), with its notes",
                     "Syr": "the New Testament translated from the Syriac (the Peshitta) by Immanuel Tremellius, as the "
                            "Bible of Tremellius and Junius prints it (Hanau 1603), with his notes"}},
}


def glossary(target: str) -> str:
    """The glossary of the Synopsis (Latin: Dutch); for Latin without its two lines on how to write Dutch."""
    lines = (PROMPTS / "glossary_nl.txt").read_text(encoding="utf-8").strip().splitlines()
    if target == "sv":
        lines = [x for x in lines if not x.startswith(("Hoofdletters:", "Taal:"))]
    return "\n".join(lines)


def system_prompt(target: str, part: str = "") -> str:
    t = TEXTS[target]
    about = t["about"][part] if isinstance(t["about"], dict) else t["about"]
    return ((PROMPTS / t["prompt"]).read_text(encoding="utf-8").replace("{about}", about)
            .replace("{glossary}", glossary(target)))


def words(s: str) -> int:
    return len(re.sub(r"<[^>]+>", " ", s).split())


def lines_of(verse: dict, target: str) -> list[tuple[str, str]]:
    """(id, line) of a verse and its notes, as the request gives them."""
    v = verse["key"][2]
    out = [(f"v{v}", verse["text"])]
    for k, n in enumerate(verse["notes"], 1):
        head = f"({n['mark']}) " if target == "jt" and n.get("mark") else ""
        word = f"«{n['word']}» " if n.get("word") else ""
        out.append((f"v{v}.{k}", f"{head}{word}{n['text']}".strip()))
    return out


def pieces(verses: list[dict], target: str) -> list[dict]:
    """The requests: per part and chapter, verses with their notes up to about WORDS words."""
    out, cur, size = [], None, 0
    for v in verses:
        part = v.get("part", "SV")
        chap = (part, v["key"][0], v["key"][1])
        n = sum(words(t) for _, t in lines_of(v, target))
        if cur is None or cur["chap"] != chap or size + n > WORDS and cur["verses"]:
            cur = {"chap": chap, "verses": [], "id": f"{part}.{v['key'][0]}.{v['key'][1]}.{v['key'][2]}"}
            out.append(cur)
            size = 0
        cur["verses"].append(v)
        size += n
    return out


def message(piece: dict, target: str, only: set | None = None) -> tuple[str, list[str]]:
    part, b, c = piece["chap"]
    ids, rows = [], []
    for v in piece["verses"]:
        for i, line in lines_of(v, target):
            if only is None or i in only:
                ids.append(i)
                rows.append(f"[{i}] {line}")
    name = f"{BOOKS[b]} {c}" if target == "sv" or part != "Apo" else f"{piece['verses'][0]['ref'].rsplit(' ', 1)[0]}"
    text = (f"Chapter: {name}\n\n<passage>\n" + "\n".join(rows) + "\n</passage>\n\n"
            f"Translate every line into {TEXTS[target]['to']}, one line per id, from [{ids[0]}] to [{ids[-1]}].")
    return text, ids


def parse(answer: str) -> dict[str, str]:
    out = {}
    for line in answer.splitlines():
        m = LINE.match(line)
        if m and m.group(1) not in out:
            out[m.group(1)] = m.group(2).strip()
    return out


def bad(src: str, tr: str) -> str | None:
    """Why a translated line is not to be kept, or None."""
    if not tr:
        return "empty"
    why = foreign_script(tr)
    if why:
        return why
    a, b = words(src), words(tr)
    if a >= 8 and (b < a * 0.35 or b > a * 2.8):
        return f"length {b} for {a}"
    if src.count("<i>") != tr.count("<i>") and src.count("<i>") > 0 and tr.count("<i>") == 0:
        return "italics lost"
    return None


class Run:
    def __init__(self, target: str, folder: Path, via: str = "api", effort: str = EFFORT):
        self.target, self.folder = target, folder
        self.asker = Asker(via, effort, MAX_TOKENS)
        self.work = folder / target
        self.work.mkdir(parents=True, exist_ok=True)
        self.done_path = self.work / "done.jsonl"
        self.done = {}
        for line in self.done_path.open(encoding="utf-8") if self.done_path.exists() else []:
            d = json.loads(line)
            self.done[d["id"]] = d
        self.lock = threading.Lock()
        self.spent = sum(d.get("cost", 0) for d in self.done.values())

    def request(self, piece: dict, only: set | None = None) -> tuple[str, str]:
        part = piece["chap"][0]
        return system_prompt(self.target, part if self.target == "jt" else ""), message(piece, self.target, only)[0]

    def translate(self, piece: dict) -> tuple[int, float]:
        return self.finish(piece, *self.asker.ask(*self.request(piece)))

    def finish(self, piece: dict, answer: str, cost: float, usage) -> tuple[int, float]:
        """Keep the good lines of an answer, ask the others again on their own (once), and store the piece."""
        ids = message(piece, self.target)[1]
        src = {i: line for v in piece["verses"] for i, line in lines_of(v, self.target)}
        got = parse(answer)
        keep = {i: got[i] for i in ids if i in got and not bad(src[i], got[i])}
        missing = [i for i in ids if i not in keep]
        tries = {}
        if missing:
            answer2, cost2, _ = self.asker.ask(*self.request(piece, set(missing)))
            cost += cost2
            got2 = parse(answer2)
            for i in missing:
                if i in got2 and not bad(src[i], got2[i]):
                    keep[i] = got2[i]
                else:
                    tries[i] = bad(src[i], got2.get(i, "")) or "missing"
                    keep[i] = got2.get(i) or got.get(i) or ""
        row = {"id": piece["id"], "items": keep, "failed": tries, "model": self.asker.model, "via": self.asker.via,
               "effort": self.asker.effort, "cost": round(cost, 5), "in": getattr(usage, "input_tokens", 0),
               "out": getattr(usage, "output_tokens", 0), "at": time.strftime("%Y-%m-%d %H:%M")}
        with self.lock:
            with self.done_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            self.done[piece["id"]] = row
            self.spent += cost
        return len(tries), cost

    def run(self, todo: list[dict], at_once: int = AT_ONCE, batch: bool = False) -> None:
        todo = [p for p in todo if p["id"] not in self.done]
        print(f"{self.target}: {len(todo)} pieces to ask, spent so far ${self.spent:.2f}", flush=True)
        if batch and self.asker.via == "api":
            self.asker.batch(todo, self.request, self.finish, self.work / "batches.json", at_once, label=f"{self.target} ")
        else:
            self.asker.run(todo, self.translate, at_once, f"{self.target} ")

    def write(self, verses: list[dict]) -> dict:
        """The translation file from done.jsonl, the verses in the order of the source; figures."""
        items = {}
        for d in self.done.values():
            part, b, c, _ = d["id"].split(".")
            for i, tr in d["items"].items():
                items[(part, int(b), int(c), i)] = tr
        rows, have, lines = [], 0, 0
        for v in verses:
            part = v.get("part", "SV")
            b, c, n = v["key"]
            get = lambda i: items.get((part, b, c, i))
            text = get(f"v{n}")
            notes = []
            for k, note in enumerate(v["notes"], 1):
                tr = re.sub(r"^\([^()]{1,3}\)\s*", "", get(f"v{n}.{k}") or "")
                m = re.match(r"^«([^»]*)»\s*(.*)$", tr)
                row = {"word": m.group(1) if m else "", "text": m.group(2) if m else tr}
                if self.target == "jt":
                    row = {"mark": note.get("mark", ""), **row}
                notes.append(row)
            lines += 1 + len(v["notes"])
            have += (text is not None) + sum(1 for x in notes if x["text"])
            if text is None and not any(x["text"] for x in notes):
                continue
            row = {"key": v["key"], "text": text or "", "notes": notes}
            rows.append({"part": part, **row} if self.target == "jt" else row)
        out = self.folder / TEXTS[self.target]["out"]
        tmp = out.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        tmp.replace(out)
        return {"verses": len(rows), "lines": lines, "translated": have, "cost": round(self.spent, 2)}


# ---------------------------------------------------------------- the prefaces

PREFACE_WORDS = 900
PREFACE_ABOUT = {"W99009": "the Latin Bible of Immanuel Tremellius and Franciscus Junius (Hanau 1603), its prefaces",
                 "W07099": "the Acts of the National Synod of Dort (Leiden 1620), its sessions on the new Dutch translation "
                           "of the Bible"}


def translate_prefaces(folder: Path, via: str, effort: str, at_once: int) -> dict:
    """The prefaces of SV_JT/prefaces_src.json (bible_text/sv_jt.py prefaces) into Dutch, with the prompt and the
    glossary of the books (prompts/translate.txt): SV_JT/prefaces_nl.json {preface: {unit: Dutch}}."""
    from translation.prompt import filled
    from translation.validate import foreign_script
    src = json.loads((folder / "prefaces_src.json").read_text(encoding="utf-8"))
    out_path = folder / "prefaces_nl.json"
    done = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {}
    asker, lock = Asker(via, effort, MAX_TOKENS), threading.Lock()
    todo = []
    for pre in src:
        cur, size = [], 0
        for u in pre["units"]:
            if done.get(pre["id"], {}).get(u["id"]) or not u["la"].strip():
                continue
            n = words(u["la"])
            if cur and size + n > PREFACE_WORDS:
                todo.append({"id": f"{pre['id']}.{cur[0]['id']}", "pre": pre, "units": cur})
                cur, size = [], 0
            cur.append(u)
            size += n
        if cur:
            todo.append({"id": f"{pre['id']}.{cur[0]['id']}", "pre": pre, "units": cur})

    def step(piece):
        pre = piece["pre"]
        system = filled(PROMPTS / "translate.txt", "nl", f"{pre['title']}, in {PREFACE_ABOUT[pre['work']]}")
        text = (f"Chapter: {pre['title']}\n\n<passage>\n"
                + "\n".join(f"[{k}] {'## ' if u['heading'] else ''}{u['la']}" for k, u in enumerate(piece["units"], 1))
                + f"\n</passage>\n\nTranslate units [1] to [{len(piece['units'])}] into Dutch, one line per unit.")
        answer, cost, _ = asker.ask(system, text)
        got = {}
        for line in answer.splitlines():
            m = re.match(r"\s*\[(\d+)\]\s?(.*)", line)
            if m and 1 <= int(m.group(1)) <= len(piece["units"]) and not foreign_script(m.group(2)):
                got[piece["units"][int(m.group(1)) - 1]["id"]] = m.group(2).strip().removeprefix("## ")
        with lock:
            done.setdefault(pre["id"], {}).update(got)
            out_path.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
        return len(piece["units"]) - len(got), cost

    asker.run(todo, step, at_once, "prefaces ")
    return {p["id"]: [len(done.get(p["id"], {})), len(p["units"])] for p in src}


def select(verses: list[dict], args) -> list[dict]:
    if getattr(args, "parts", None):
        keep = set(args.parts.split(","))
        verses = [v for v in verses if v.get("part") in keep]
    if args.books:
        keep = {BOOKS.index(b.strip()) for b in args.books.split(",")}
        verses = [v for v in verses if v["key"][0] in keep]
    if args.chapters:
        a, _, b = args.chapters.partition("-")
        verses = [v for v in verses if int(a) <= v["key"][1] <= int(b or a)]
    return verses


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target", choices=sorted(TEXTS) + ["prefaces"])
    ap.add_argument("--parts", help="of jt: OT,Apo,Beza,Syr")
    ap.add_argument("--books", help="by the names of common/bible.BOOKS, by commas")
    ap.add_argument("--chapters", help="a chapter or a range, e.g. 1-3")
    ap.add_argument("--limit", type=int, help="this many requests at most")
    ap.add_argument("--at-once", type=int, default=AT_ONCE)
    ap.add_argument("--folder", type=Path, default=SV_JT)
    ap.add_argument("--via", choices=["api", "claude"], default="api",
                    help="claude: through the subscription (Claude Code CLI), when the API's credit is gone")
    ap.add_argument("--effort", choices=["low", "medium", "high"], default=EFFORT)
    ap.add_argument("--batch", action="store_true", help="as message batches, half the price (API only)")
    ap.add_argument("--dry", action="store_true", help="count, ask nothing")
    ap.add_argument("--write", action="store_true", help="only make the translation file from what was asked")
    args = ap.parse_args(argv)

    if args.target == "prefaces":
        print(json.dumps(translate_prefaces(args.folder, args.via, args.effort, args.at_once), indent=1))
        return
    t = TEXTS[args.target]
    every = [json.loads(line) for line in (args.folder / t["src"]).open(encoding="utf-8")]
    todo = pieces(select(every, args), args.target)
    run = Run(args.target, args.folder, args.via, args.effort)
    if args.limit:
        todo = [p for p in todo if p["id"] not in run.done][:args.limit]
    if args.dry:
        n = sum(sum(words(x) for v in p["verses"] for _, x in lines_of(v, args.target)) for p in todo)
        left = [p for p in todo if p["id"] not in run.done]
        print(json.dumps({"pieces": len(todo), "left": len(left), "words": n,
                          "system_words": words(system_prompt(args.target, "OT"))}, indent=1))
        return
    if not args.write:
        run.run(todo, args.at_once, args.batch)
    print(json.dumps(run.write(every), indent=1))


if __name__ == "__main__":
    main()
