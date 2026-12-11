"""Step 3 of the interlinear text without a model: the Latin words of a sentence pair linked to its English.

Owner, 2-12: "de zekere woorden per zin gekoppeld zonder tussenkomst van haiku ... vervolgens ook de rest ingevuld".
For one bead (Latin sentence(s), English sentence(s), the Latin words with their candidates from Whitaker's Words):

1. Sure links. A candidate whose dictionary senses name a word of the English sentence (both cut to a stem: "had"
   is have, "Lastly" last) is linked to that word, a content word only, each English word once, the best match first
   (an earlier sense, a nearer place). That chooses the lemma too: est is sum when the English has "is", not edo.
2. The rest filled. A function word (et, in, non, quod) gets the English function word its senses name nearest to
   where it should stand; a lone Latin word between two links gets the lone English word between them. These are
   not sure. A word nothing links keeps en "".
3. For every word an analysis: the lemma of its link, else the one an earlier interlinear gave this form (Priors),
   else the one with most forms; of that lemma's codes the one the grammar points to: a Latin preposition before it
   (in animo: ablative), the English before its word (of whom: genitive; to, for: dative; by, with, from: ablative),
   an English plural, the person of an English pronoun, shall/will (future), has/had (perfect, pluperfect); else
   what an earlier interlinear chose among the same codes, else a fixed order (nominative first).
4. A root (the sense the English used, else the first; a verb with "to") and a gloss of the form: the linked
   English words with the person of a verb and the preposition of a case ("I-shall-cite", "of-the-will").

link_bead() fills the tokens as interlinear.apply_answers() does from a model's answer, with "sure" added.
"""
import json
import re
from collections import Counter
from pathlib import Path

# ---------------------------------------------------------------- English

FUNCTION = set("""a an the and or nor but if then than as so that this these those there here who whom whose which what
when where while whether why how not no yet also even too both either neither of to for by with from in into on onto
at upon about through against among between under over before after since until unto within without be am is are was
were been being have has had having do does did shall will would should can could may might must let i me my mine we
us our you your he him his she her it its they them their one ones itself himself themselves very such same own all
any some each every other more most only""".split())
LIGHT = {"be", "have", "do"}   # stems of function words that are also a verb's sense: est is, habui had
IRREGULAR = {"is": "be", "am": "be", "are": "be", "was": "be", "were": "be", "been": "be", "being": "be",
             "has": "have", "had": "have", "having": "have", "does": "do", "did": "do", "done": "do",
             "saw": "see", "seen": "see", "gave": "give", "given": "give", "said": "say", "made": "make",
             "taught": "teach", "thought": "think", "brought": "bring", "sought": "seek", "bought": "buy",
             "knew": "know", "known": "know", "took": "take", "taken": "take", "came": "come", "went": "go",
             "gone": "go", "wrote": "write", "written": "write", "spoke": "speak", "spoken": "speak",
             "chose": "choose", "chosen": "choose", "held": "hold", "led": "lead", "left": "leave", "lost": "lose",
             "found": "find", "fell": "fall", "fallen": "fall", "began": "begin", "begun": "begin", "rose": "rise",
             "risen": "rise", "sent": "send", "set": "set", "put": "put", "kept": "keep", "meant": "mean",
             "stood": "stand", "understood": "understand", "became": "become", "bore": "bear", "born": "bear",
             "borne": "bear", "died": "die", "dead": "die", "death": "die", "men": "man", "women": "woman",
             "children": "child", "whom": "who", "whose": "who", "us": "we", "our": "we", "me": "i", "my": "i",
             "him": "he", "his": "he", "them": "they", "their": "they", "lastly": "last", "firstly": "first",
             "better": "good", "best": "good", "worse": "bad", "worst": "bad", "greater": "great",
             "greatest": "great", "less": "little", "least": "little", "more": "much", "most": "much"}
WORD_RE = re.compile(r"[A-Za-z]+(?:'[a-z]+)?")


def stem(word: str) -> str:
    """A crude stem, the same on both sides: had, has: have; teaches, teaching, taught: teach; justified: justify."""
    w = word.lower().removesuffix("'s")
    if w in IRREGULAR:
        return IRREGULAR[w]
    for suf, rep in (("ies", "y"), ("ied", "y"), ("ily", "y"), ("ing", ""), ("edly", ""), ("ly", ""), ("ed", ""),
                     ("es", ""), ("s", "")):
        if w.endswith(suf) and len(w) - len(suf) >= 3 and not (suf == "s" and w.endswith(("ss", "us", "is"))):
            w = w[:-len(suf)] + rep
            break
    return w.rstrip("e") if len(w) > 4 else w


def same(a: str, b: str) -> bool:
    """Two stems for one word: equal, or one the other with at most two letters more (elect: election)."""
    if a == b:
        return True
    short, long_ = sorted((a, b), key=len)
    return len(short) >= 4 and long_.startswith(short) and len(long_) - len(short) <= (4 if len(short) >= 5 else 3)


def english_words(en: str) -> list[dict]:
    out = []
    for m in WORD_RE.finditer(en):
        s = stem(m.group(0))
        out.append({"text": m.group(0), "stem": s, "function": m.group(0).lower() in FUNCTION and s not in LIGHT})
    return out


# ---------------------------------------------------------------- the dictionary senses

def phrases(senses: str) -> list[str]:
    """The senses one by one, as a gloss could take them: "have", "hold", "consider" of "have, hold, consider; ..."."""
    s = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", senses or "")
    s = re.sub(r"\b(?:COMP|SUPER|esp|usu|pl|abb|w/\S+|ONLY|etc)\b\.?", " ", s)
    out = []
    for p in re.split(r"[;,]", s):
        p = re.sub(r"\s+", " ", p).strip(" .:/~-")
        for q in p.split("/") if "/" in p and len(p.split()) <= 2 else [p]:
            q = q.strip(" .")
            if q and q not in out and not q.isupper():
                out.append(q)
    return out


def sense_stems(phrase: str) -> tuple[list[str], list[str]]:
    """(content stems, function words) of one sense phrase."""
    words = [w.lower() for w in WORD_RE.findall(phrase)]
    if words and words[0] == "to" and len(words) > 1:
        words = words[1:]
    # be, have, do only as the sense itself (sum: "to be"), not inside one (enim: "that is to say")
    return ([stem(w) for n, w in enumerate(words) if w not in FUNCTION or (n == 0 and stem(w) in LIGHT)],
            [stem(w) for w in words if w in FUNCTION])


# ---------------------------------------------------------------- Latin grammar

ABLATIVE = {"a", "ab", "abs", "cum", "de", "e", "ex", "prae", "pro", "sine", "coram", "absque", "tenus", "palam"}
ACCUSATIVE = {"ad", "adversus", "ante", "apud", "circa", "circum", "contra", "erga", "extra", "inter", "intra",
              "iuxta", "juxta", "ob", "penes", "per", "post", "praeter", "prope", "propter", "secundum", "supra",
              "trans", "ultra", "versus", "usque"}
EITHER = {"in", "sub", "super"}
CASE_ORDER = "NABGDVL"
EN_CASE = {"of": "G", "to": "D", "for": "D", "by": "B", "with": "B", "from": "B", "through": "B", "than": "B"}
PRONOUN = {"1S": "I", "2S": "you", "3S": "he", "1P": "we", "2P": "you", "3P": "they"}
EN_PERSON = {"i": "1S", "we": "1P", "you": "2", "thou": "2S", "he": "3S", "she": "3S", "it": "3S", "they": "3P"}
AUX = {"shall", "will", "would", "should", "have", "has", "had", "was", "were", "is", "are", "be", "been", "being",
       "may", "might", "can", "could", "must", "let", "do", "does", "did", "not"}


def case_of(code: str) -> str:
    """The case letter of a code: NCBSM: B, RR-GPM: G, VPAP-NSM: N, JAPM: A; "" for none."""
    if code[:1] == "N":
        return code[2:3]
    if code[:1] in "JM":
        return code[1:2]
    if "-" in code[1:] and code[:1] in "RV":
        return code.split("-")[-1][:1]
    return ""


def number_of(code: str) -> str:
    if code[:1] == "V" and "-" not in code:
        return code[-1:] if code[-1:] in "SP" else ""
    if code[:1] == "N":
        return code[3:4]
    if code[:1] in "JM":
        return code[2:3]
    if "-" in code[1:]:
        return code.split("-")[-1][1:2]
    return ""


def gender_of(code: str) -> str:
    if code[:1] == "N":
        return code[4:5]
    if code[:1] in "JM":
        return code[3:4]
    if "-" in code[1:]:
        return code.split("-")[-1][2:3]
    return ""


def is_finite(code: str) -> bool:
    return code[:1] == "V" and code[3:4] in "ISM" and "-" not in code


# ---------------------------------------------------------------- an earlier interlinear as memory

class Priors:
    """Which analysis a form had in earlier interlinears (the reader's files, frontend/data/interlinear/<work>/<lang>),
    and which code was chosen among the same set of codes. Only where nothing in the sentence decides."""

    def __init__(self):
        self.forms: dict[str, Counter] = {}
        self.choices: dict[tuple, Counter] = {}

    @classmethod
    def from_site(cls, roots: list[Path], analyzer=None, skip: set[str] = frozenset()) -> "Priors":
        """From every <work>/<lang>/<n>.json under the roots, but the works of skip. With an analyzer also which
        code was chosen among the codes a form can have (else only the forms)."""
        from sentences.interlinear import normalize
        p = cls()
        for root in roots:
            for f in sorted(Path(root).glob("*/*/*.json")):
                if f.name == "index.json" or f.parts[-3] in skip:
                    continue
                for u in json.loads(f.read_text(encoding="utf-8")).get("units", []):
                    for b in u["beads"]:
                        for w in b["w"]:
                            if len(w) < 7 or not w[1] or w[6]:
                                continue
                            norm = normalize(w[0])
                            p.forms.setdefault(norm, Counter())[(w[1], w[2])] += 1
                            if analyzer:
                                codes = tuple(sorted({c["code"] for c in analyzer.analyse(norm)}))
                                if w[2] in codes and len(codes) > 1:
                                    p.choices.setdefault(codes, Counter())[w[2]] += 1
        return p

    @classmethod
    def load(cls, paths: list[Path], analyzer=None, skip: set[str] = frozenset()) -> "Priors":
        """From reader's folders (from_site) and files of save(), together."""
        p = cls.from_site([x for x in paths if Path(x).is_dir()], analyzer, skip)
        for f in (x for x in paths if not Path(x).is_dir()):
            d = json.loads(Path(f).read_text(encoding="utf-8"))
            for norm, rows in d["forms"].items():
                for lemma, code, n in rows:
                    p.forms.setdefault(norm, Counter())[(lemma, code)] += n
            for codes, rows in d["choices"]:
                for code, n in rows:
                    p.choices.setdefault(tuple(codes), Counter())[code] += n
        return p

    def save(self, path: Path) -> None:
        """One file to take along (the cloud has no reader's folder)."""
        d = {"forms": {k: [[l, c, n] for (l, c), n in v.most_common()] for k, v in sorted(self.forms.items())},
             "choices": [[list(k), v.most_common()] for k, v in sorted(self.choices.items())]}
        Path(path).write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    def form(self, norm: str) -> Counter:
        return self.forms.get(norm, Counter())

    def among(self, codes) -> Counter:
        return self.choices.get(tuple(sorted(set(codes))), Counter())


# ---------------------------------------------------------------- linking

def link_bead(tokens: list[dict], en: str, priors: Priors | None = None) -> None:
    """Fill each word token of a bead (with its "cands") with lemma, code, senses, source, n_cands, root, gloss, en
    and sure, as apply_answers() does from a model's answer; "cands" and "i" are taken off."""
    ew = english_words(en)
    words = [t for t in tokens if t["kind"] in ("word", "greek")]
    nl, ne = max(len(words), 1), max(len(ew), 1)
    lemmas = []                                   # per word: {(lemma, senses): [candidates]}: one word of the dictionary
    for t in words:
        by = {}
        for c in t.get("cands", []):
            by.setdefault((c["lemma"], c["senses"]), []).append(c)
        lemmas.append(by)

    # 1. sure links: (score, word, English word, lemma, phrase)
    pairs = []
    for i, by in enumerate(lemmas):
        for lemma, cands in by.items():
            # a participle only (peccati: pecco, sinned) after the noun of the same sense (peccatum, sin)
            kind = -0.1 * all(participle(c["code"]) for c in cands)
            for k, ph in enumerate(phrases(lemma[1])):
                content, _ = sense_stems(ph)
                for j, e in enumerate(ew):
                    if e["function"] or not any(same(s, e["stem"]) for s in content):
                        continue
                    score = 1 / (1 + 0.15 * k) - 0.5 * abs(i / nl - j / ne) + 0.02 * len(cands) + kind
                    pairs.append((score, i, j, lemma, ph))
    pairs.sort(key=lambda p: (-p[0], p[1], p[2]))
    link = {}                                     # word -> (English word, lemma, phrase, sure)
    taken = set()
    for score, i, j, lemma, ph in pairs:
        if i in link or j in taken:
            continue
        link[i] = (j, lemma, ph, True)
        taken.add(j)

    # 2a. function words: the English function word its senses name, nearest to where it should stand
    for i, by in enumerate(lemmas):
        if i in link:
            continue
        best = None
        for lemma, cands in by.items():
            for k, ph in enumerate(phrases(lemma[1])):
                content, func = sense_stems(ph)
                if content or not func or k > 6:
                    continue
                for j, e in enumerate(ew):
                    if j in taken or e["stem"] not in func:
                        continue
                    d = abs(expected(i, link, nl, ne) - j)
                    if best is None or (d, k) < best[0]:
                        best = ((d, k), j, lemma, ph)
        if best and best[0][0] <= max(4, ne // 3):
            link[i] = (best[1], best[2], best[3], False)
            taken.add(best[1])

    # 2b. a lone Latin word between two links: the lone English content word between them
    anchors = sorted((i, j) for i, (j, _, _, sure) in link.items() if sure)
    for (i0, j0), (i1, j1) in zip([(-1, -1)] + anchors, anchors + [(len(words), len(ew))]):
        gap_l = [i for i in range(i0 + 1, i1) if i not in link and lemmas[i]]
        lo, hi = sorted((j0, j1))
        gap_e = [j for j in range(lo + 1, hi) if j not in taken and not ew[j]["function"]]
        if len(gap_l) == 1 and len(gap_e) == 1:
            link[gap_l[0]] = (gap_e[0], None, None, False)
            taken.add(gap_e[0])

    # 3. the analysis of every word: twice, the second time agreeing with the words on both sides
    chosen = [None] * len(words)
    at = {id(x): n for n, x in enumerate(tokens)}             # a token's place, and a word's choice, without a search
    word_no = {id(x): n for n, x in enumerate(words)}
    chosen_of = lambda x: chosen[word_no[id(x)]] if id(x) in word_no else None
    for rounds in (0, 1):
        for i, t in enumerate(words):
            j, lemma, ph, sure = link.get(i, (None, None, None, False))
            if not t.get("cands"):
                continue
            form_prior = priors.form(t.get("norm", "")) if priors else Counter()
            if lemma is None:
                lemma = choose_lemma(lemmas[i], form_prior)
            around = [chosen[k] for k in (range(max(0, i - 2), i) if not rounds else
                                          [*range(max(0, i - 2), i), *range(i + 1, min(len(words), i + 3))])
                      if chosen[k]]
            chosen[i] = choose_code(lemmas[i][lemma], tokens, t, ew, j, form_prior, priors, around, chosen_of, at)

    # 4. root and gloss
    for i, t in enumerate(words):
        j, lemma, ph, sure = link.get(i, (None, None, None, False))
        fill(t, chosen[i], j, ph, sure, ew)


def fill(t, c, j, ph, sure, ew) -> None:
    """One word filled from its choice: c the candidate (None without), j the English word (None), ph the sense the
    link was made on (None). Also what the cloud sends for it (t["link"]: candidate, English word, sense, sure: the
    numbers of apply_links)."""
    cands = t.pop("cands", [])
    t.pop("i", None)
    t["n_cands"] = len(cands)
    if c is None:
        t.update(lemma="", code="X", senses="", source="none", root="", gloss=t["form"],
                 en=ew[j]["text"] if j is not None else "", sure=False, link=[-1, -1 if j is None else j, -1, 0])
        return
    span = en_span(ew, j, c["code"]) if j is not None else ""
    root = root_of(c, ph)
    pick = next(n for n, x in enumerate(cands) if x is c)
    k = phrases(c["senses"]).index(ph) if ph else -1
    t.update(lemma=c["lemma"], code=c["code"], senses=c["senses"], source="whitaker", root=root,
             gloss=gloss_of(c["code"], root, span, ew, j), en=span, sure=sure,
             link=[pick, -1 if j is None else j, k, int(bool(sure))])


def apply_links(tokens: list[dict], en: str, links: list[list[int]]) -> None:
    """A bead filled from what the cloud linked (link_bead's t["link"] of each word, in order), as link_bead would."""
    ew = english_words(en)
    words = [t for t in tokens if t["kind"] in ("word", "greek")]
    for t, (pick, j, k, sure) in zip(words, links):
        cands = t.get("cands", [])
        c = cands[pick] if 0 <= pick < len(cands) else None
        ph = phrases(c["senses"])[k] if c is not None and k >= 0 else None
        fill(t, c, j if j >= 0 else None, ph, bool(sure), ew)


def expected(i, link, nl, ne) -> float:
    """Where in the English word i of the Latin should stand: between the sure links around it, else by proportion."""
    sure = sorted((a, j) for a, (j, _, _, s) in link.items() if s)
    before = [(a, j) for a, j in sure if a < i]
    after = [(a, j) for a, j in sure if a > i]
    if before and after:
        (a0, j0), (a1, j1) = before[-1], after[0]
        return j0 + (j1 - j0) * (i - a0) / (a1 - a0)
    if before:
        return before[-1][1] + (i - before[-1][0])
    if after:
        return after[0][1] - (after[0][0] - i)
    return i * ne / nl


def participle(code: str) -> bool:
    return code[:1] == "V" and "P-" in code


def choose_lemma(by: dict, form_prior: Counter) -> tuple:
    """The dictionary word (lemma, senses) of a word nothing linked: the one an earlier interlinear gave this form, else
    the one with most forms here, not a participle only, a common noun before a proper one."""
    if form_prior:
        known = Counter()
        for (lemma, code), n in form_prior.items():
            for key, cands in by.items():
                if key[0] == lemma and any(c["code"] == code for c in cands):
                    known[key] += n
        if known:
            return known.most_common(1)[0][0]
    return min(by, key=lambda k: (all(participle(c["code"]) for c in by[k]), -len(by[k]),
                                  by[k][0]["code"][:2] == "NP", k))


def latin_preposition(tokens, t, chosen_of, at) -> str:
    """The Latin preposition this word stands after (up to three words back, not past a sign or a verb)."""
    k = at[id(t)]
    for back in tokens[max(0, k - 3):k][::-1]:
        if back["kind"] != "word":
            return ""
        n = back.get("norm", "")
        if n in ABLATIVE or n in ACCUSATIVE or n in EITHER:
            return n
        if (chosen_of(back) or {}).get("code", "")[:1] == "V":
            return ""
    return ""


def choose_code(choice, tokens, t, ew, j, form_prior, priors, neighbours, chosen_of, at):
    """Of one dictionary word's candidates the one the grammar of the two sentences points to."""
    if len(choice) == 1:
        return choice[0]
    prev = ew[j - 1]["text"].lower() if j is not None and j > 0 else ""
    prev2 = ew[j - 2]["text"].lower() if j is not None and j > 1 else ""
    word = ew[j]["text"] if j is not None else ""
    prep = latin_preposition(tokens, t, chosen_of, at)
    among = priors.among([c["code"] for c in choice]) if priors else Counter()

    def score(c):
        code, s = c["code"], 0.0
        case, number = case_of(code), number_of(code)
        if case:
            if prep in ABLATIVE:
                s += 3 * (case == "B")
            elif prep in ACCUSATIVE:
                s += 3 * (case == "A")
            elif prep in EITHER:
                s += 3 * (case == ("A" if prev in ("into", "unto", "onto", "against") else "B"))
            elif prev in EN_CASE or (prev in ("the", "a", "an", "his", "their", "its", "our") and prev2 in EN_CASE):
                s += 2 * (case == EN_CASE.get(prev, EN_CASE.get(prev2)))
            for w in neighbours:      # agreeing with the word before it
                if case_of(w["code"]) == case and number_of(w["code"]) == number and \
                        gender_of(w["code"]) in (gender_of(code), "C", "-"):
                    s += 0.5
        if word and number:
            plural = stem(word) != word.lower() and word.lower().endswith("s") and word.lower() not in FUNCTION
            s += 0.7 * (number == ("P" if plural or word.lower() in ("we", "they", "us", "them") else "S"))
        if is_finite(code) and j is not None:
            person = next((EN_PERSON[e["text"].lower()] for e in ew[max(0, j - 3):j][::-1]
                           if e["text"].lower() in EN_PERSON), "")
            if person:
                s += 1 * code[4:].startswith(person)
            before = {e["text"].lower() for e in ew[max(0, j - 3):j]}
            if before & {"shall", "will"}:
                s += 1 * (code[1] == "F")
            elif "had" in before:
                s += 1 * (code[1] == "L")
            elif before & {"has", "have"}:
                s += 1 * (code[1] == "R")
            s += 0.3 * (code[3] == "I")
        if code[:4] == "V-AG" and word.lower().endswith("ing"):
            s += 1                    # by preserving: the gerund
        if code[:1] == "R" and word.lower() in ("who", "whom", "whose", "which", "that"):
            s += 1 * (code[1] == "R")
            s += 0.3 * (gender_of(code) == ("N" if word.lower() in ("which", "that") else "M"))
        s += 1.0 * form_prior.get((c["lemma"], code), 0) / (sum(form_prior.values()) or 1)
        s += 0.8 * among.get(code, 0) / (sum(among.values()) or 1)
        return s

    def key(c):
        # on a tie: the earlier case (nominative first), a noun before an adjective, a relative pronoun
        code, case = c["code"], case_of(c["code"])
        return (round(score(c), 6), -(CASE_ORDER.index(case) if case in CASE_ORDER else 9), code[:1] == "N",
                code[:2] == "RR")

    return max(choice, key=key)      # the first of equals: the candidates are in a fixed order


def en_span(ew, j, code) -> str:
    """The English word with what belongs to it: a verb's auxiliaries and pronoun (I shall cite), a noun's article."""
    lo = j
    if code[:1] == "V":
        while lo > 0 and ew[lo - 1]["text"].lower() in AUX and j - lo < 3:
            lo -= 1
        if lo < j and lo > 0 and ew[lo - 1]["text"].lower() in EN_PERSON:
            lo -= 1
    elif code[:1] in "NJ" and lo > 0 and ew[lo - 1]["text"].lower() in ("the", "a", "an"):
        lo -= 1
    return " ".join(e["text"] for e in ew[lo:j + 1])


def root_of(c, phrase) -> str:
    ph = phrase or (phrases(c["senses"]) or [c["lemma"]])[0]
    words = ph.split()
    if words and words[0].lower() == "to":
        words = words[1:]
    root = " ".join(words[:3])
    return ("to " + root) if c["code"][:1] == "V" and root else root


def gloss_of(code, root, span, ew, j) -> str:
    """A literal rendering of the form: the person of a verb, the preposition of a case, hyphens between words."""
    words = span.split() if span else []
    keep_case = code[:2] == "NP"
    if words:
        words = [w if keep_case or w == "I" else w.lower() for w in words]
    head = code[:1]
    if head == "V" and is_finite(code):
        person = code[4:6]
        if not words:
            base = root.removeprefix("to ")
            words = (["shall"] if code[1] == "F" else []) + base.split()
        if words[0].lower() not in EN_PERSON and person in PRONOUN:
            if code[1] == "F" and words[0] not in ("shall", "will"):
                words = ["shall"] + words
            words = [PRONOUN[person]] + words
        return "-".join(words)
    if not words:
        words = root.removeprefix("to ").split()
        if head == "V":
            words = ["to"] + words if code[3:4] == "N" else words
    words = [w for w in words if w not in ("the", "a", "an")] or words
    case = case_of(code)
    prep = {"G": "of", "D": "to", "B": "by"}.get(case) if head in "NJR" else None
    if head == "N" and number_of(code) == "P" and words and not words[-1].endswith("s") and span == "":
        words[-1] += "s"
    if prep and words[0] not in (prep, "of", "to", "for", "by", "with", "from", "in", "through"):
        if j is not None and j > 0 and ew[j - 1]["text"].lower() in EN_CASE:
            words = [ew[j - 1]["text"].lower()] + words
        elif j is None:
            words = [prep] + words
    return "-".join(words)


# ---------------------------------------------------------------- sentences paired without LaBSE

# (Latin sentences, English sentences, penalty) of a bead. Set on W05886 beside Bertalign/LaBSE (2-12): 94% of its beads
# the same (with these penalties a quarter as high: 89%)
BEADS = [(1, 1, 0.0), (1, 2, 0.2), (2, 1, 0.2), (2, 2, 0.6), (1, 3, 0.6), (3, 1, 0.6), (1, 0, 1.6), (0, 1, 1.6)]


def key(stem_: str) -> str:
    """A coarse key of a stem, for pairing sentences: its first five letters (elect, election)."""
    return stem_[:5]


class Pairer:
    """The sentences of a unit paired without LaBSE: by their lengths (as Gale and Church) and by the words whose
    dictionary senses are in the other side, as sentences/link.py links words. A dynamic programme over beads of
    1-1, 1-2, 2-1, 2-2, 1-3, 3-1 sentences (a sentence without partner joins the bead before it, as merge_empty)."""

    def __init__(self, analyzer):
        self.analyzer, self.memo = analyzer, {}
        self.cache, self.new, self.cached_only, self.missed = {}, 0, False, 0

    def senses(self, norm: str) -> frozenset:
        if norm not in self.memo:
            keys = set()
            for c in self.analyzer.analyse(norm):
                for ph in phrases(c["senses"])[:8]:
                    keys.update(key(x) for x in sense_stems(ph)[0] if x not in LIGHT)
            self.memo[norm] = frozenset(keys)
        return self.memo[norm]

    def latin(self, sentence: str) -> list[frozenset]:
        from sentences.interlinear import tokens
        return [self.senses(t["norm"]) for t in tokens(sentence) if t["kind"] == "word"]

    @staticmethod
    def english(sentence: str) -> set:
        return {key(e["stem"]) for e in english_words(sentence) if not e["function"] and e["stem"] not in LIGHT}

    def align(self, la: list[str], en: list[str]) -> list[tuple[list[int], list[int]]]:
        import math
        if len(la) <= 1 or len(en) <= 1:
            return [(list(range(len(la))), list(range(len(en))))]
        lw, ew = [self.latin(x) for x in la], [self.english(x) for x in en]
        ratio = (sum(map(len, la)) or 1) / (sum(map(len, en)) or 1)
        n, m = len(la), len(en)
        best = {(0, 0): (0.0, None)}
        band = max(6, (max(n, m) + 4) // 5)          # a pair lies near the diagonal: not every sentence with every one
        band = max(band, -(-m // n) + 2, -(-n // m) + 2)   # but wide enough for one row to reach the next (2 to 96)
        for i in range(n + 1):
            mid = i * m / n
            for j in range(max(0, int(mid) - band), min(m, int(mid) + band) + 1):
                if (i, j) not in best:
                    continue
                score = best[(i, j)][0]
                for a, b, penalty in BEADS:
                    i2, j2 = i + a, j + b
                    if i2 > n or j2 > m or abs(j2 - i2 * m / n) > band + 1:
                        continue
                    lwords = [w for x in lw[i:i2] for w in x]
                    ekeys = set().union(*ew[j:j2]) if b else set()
                    lkeys = set().union(*lwords) if lwords else set()
                    hit_l = sum(1 for w in lwords if w & ekeys) / (len(lwords) or 1)
                    hit_e = len(ekeys & lkeys) / (len(ekeys) or 1)
                    ll, el = sum(len(x) for x in la[i:i2]) / ratio, sum(len(x) for x in en[j:j2])
                    length = abs(math.log((ll + 20) / (el + 20)))
                    size = len(lwords) + sum(len(x.split()) for x in en[j:j2])
                    value = score + ((hit_l + hit_e) / 2 - 0.6 * length - penalty) * size
                    if (i2, j2) not in best or value > best[(i2, j2)][0]:
                        best[(i2, j2)] = (value, (i, j))
        if (n, m) not in best:                       # the end not reached: all sentences as one pair, not a KeyError
            return [(list(range(n)), list(range(m)))]
        beads, at = [], (n, m)
        while at != (0, 0):
            prev = best[at][1]
            beads.append((list(range(prev[0], at[0])), list(range(prev[1], at[1]))))
            at = prev
        from sentences.interlinear import merge_empty
        return [tuple(b) for b in merge_empty(beads[::-1])]

    def save(self):
        pass


def link_units(units, priors: Priors | None = None) -> None:
    """All beads of the prepared units (prepare_unit) linked without a model; their "ask" taken off."""
    for u in units:
        for b in u["beads"]:
            link_bead(b["tokens"], b["en"], priors)
            b.pop("ask", None)


def main():
    import argparse
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    ap = argparse.ArgumentParser(description="the memory of earlier interlinears in one file, for interlinear.py --priors")
    ap.add_argument("--save-priors", type=Path, required=True, help="the file to write")
    ap.add_argument("site", type=Path, nargs="+", help="reader's folders, such as frontend/data/interlinear")
    a = ap.parse_args()
    from sentences.morph import Analyzer
    p = Priors.from_site(a.site, Analyzer())
    p.save(a.save_priors)
    print(f"{len(p.forms)} forms, {len(p.choices)} sets of codes: {a.save_priors}")


if __name__ == "__main__":
    main()
