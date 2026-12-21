"""Batches of requests to DeepSeek V4.1 Flash at Sail Research (owner, 18-12: "Ja, inbouwen", after the transcription
test of /data/prdl/testset/work/vision_bench: DeepSeek 1214 scored 98,1 on a whole book against 96,3 for Haiku, at
Sail in batch for about a third of Haiku's price).

Sail's Batch API takes Responses API requests (`/v1/responses`) with the images inline as base64, on the Flex tier:
$0.05 a million input tokens, nothing for input read again from its cache (the prompt), $0.15 output. A batch starts
within the hour and is collected by polling. With only the promotional sign-up credit Sail accepts few requests a
minute: submit() then sends the batch in smaller portions, a minute apart. The key comes from SAIL_API_KEY, else
keys/SailKey.txt (never in a script).

message() gives each answer the shape of an API Message (model, usage, stop_reason, content), so
transcription/page_store.py stores it like Haiku's.

ask() is one question for the scripts that ask one at a time from many threads (owner, 18-12: "alles via Deepseek
sail": translation/translate.py, contents/toc_context.py, titlepages/make.py with --via sail). The questions asked
within a few seconds of each other go to Sail as one batch; each thread waits for its own answer. Its content is
text, or a list of blocks as the Messages API has them (text and base64 images).
"""

import base64
import itertools
import json
import threading
import time
from concurrent.futures import Future
import urllib.error
import urllib.request
from types import SimpleNamespace

BASE_URL = "https://api.sailresearch.com/v1"
MODEL = "deepseek-ai/DeepSeek-V4.1-Flash-1214"
MAX_BODY = 200 * 1024 * 1024        # Sail takes 256 MiB a request body
RATE_WAIT = 65                       # seconds after a "too many requests a minute"
RETRY = {500, 502, 503, 504}

_key = None
_key_lock = threading.Lock()


def key() -> str:
    global _key
    with _key_lock:
        if _key is None:
            from common.env import read_key
            _key = read_key("SAIL_API_KEY", "SailKey.txt")
            if not _key:
                raise RuntimeError("Sail key not found: set SAIL_API_KEY or put it in keys/SailKey.txt")
    return _key


class NoCredit(RuntimeError):
    """Sail refused for lack of credit (402): every later request fails the same way, so the run stops."""


class Usage(SimpleNamespace):
    def model_dump(self):
        return dict(vars(self))


def _call(method: str, path: str, body=None, timeout: int = 600):
    """(status, answer): the answer as JSON, or the error text."""
    req = urllib.request.Request(BASE_URL + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {key()}", "Content-Type": "application/json"})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            text = e.read().decode(errors="replace")[:2000]
            if e.code in RETRY and attempt < 4:
                time.sleep(10 * (attempt + 1))
                continue
            return e.code, text
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < 4:
                time.sleep(10 * (attempt + 1))
                continue
            return 0, str(e)
    return 0, "no answer"


def params(system: str, images: list[bytes], text: str, model: str = MODEL, max_tokens: int = 4000,
           cache_key: str | None = None, temperature: float = 0) -> dict:
    """One Responses API request: the prompt as instructions, the JPEG images and the request text as the user's turn.
    No reasoning: on the transcription test thinking made DeepSeek worse, slower and dearer. cache_key (the prompt's
    sha) asks Sail to keep the prompt in its cache, where reading it again costs nothing. Temperature 0, unless a
    question is asked again after an answer that went round in a loop (looping())."""
    content = [{"type": "input_image", "image_url": "data:image/jpeg;base64," + base64.b64encode(img).decode()}
               for img in images]
    content.append({"type": "input_text", "text": text})
    return {"model": model, "service_tier": "flex", "instructions": system, "max_output_tokens": max_tokens,
            "temperature": temperature, "reasoning": {"effort": "none"}, "input": [{"role": "user", "content": content}],
            **({"prompt_cache_key": cache_key} if cache_key else {})}


def submit(groups: list[list[dict]], label: str, log=print) -> list[tuple[str, list[dict]]]:
    """Send groups of requests ({"custom_id", "params"}) as one or more batches: (batch id, its requests). A group
    (the parts of one page) stays in one batch. A batch that is too big for one body, or refused as too many a minute,
    is split between groups and sent in parts, a minute apart."""
    sent, todo = [], [groups]
    while todo:
        part = todo.pop(0)
        requests = [r for g in part for r in g]
        if len(json.dumps(requests)) > MAX_BODY and len(part) > 1:
            todo[:0] = [part[:len(part) // 2], part[len(part) // 2:]]
            continue
        st, r = _call("POST", "/batches", {"endpoint": "/v1/responses", "label": label, "requests": requests})
        if st == 429:
            if len(part) > 1 and "per minute" in str(r):
                todo[:0] = [part[:len(part) // 2], part[len(part) // 2:]]
            log(f"Sail: te veel verzoeken per minuut, {RATE_WAIT} s wachten")
            time.sleep(RATE_WAIT)
            continue
        if st == 402:
            raise NoCredit(f"Sail refused the batch (402): {str(r)[:300]}")
        if st not in (200, 201, 202) or not isinstance(r, dict):
            raise RuntimeError(f"Sail refused the batch ({st}): {str(r)[:500]}")
        sent.append((r["id"], requests))
        log(f"Sail: batch {r['id']} met {len(requests)} verzoek(en)")
    return sent


def status(batch_id: str) -> dict:
    st, r = _call("GET", f"/batches/{batch_id}")
    if st != 200 or not isinstance(r, dict):
        raise RuntimeError(f"Sail: batch {batch_id} ({st}): {str(r)[:300]}")
    return r


def message(resp: dict, model: str = MODEL):
    """A Responses API answer shaped like an API Message. Input read from Sail's cache counts as cache_read."""
    u = resp.get("usage") or {}
    cached = (u.get("input_tokens_details") or {}).get("cached_tokens") or 0
    usage = Usage(input_tokens=(u.get("input_tokens") or 0) - cached, output_tokens=u.get("output_tokens") or 0,
                  cache_creation_input_tokens=0, cache_read_input_tokens=cached)
    text = resp.get("output_text") or "".join(
        part.get("text") or "" for item in resp.get("output") or [] for part in item.get("content") or []
        if part.get("type") in ("output_text", "text"))
    why = (resp.get("incomplete_details") or {}).get("reason")
    stop = ("max_tokens" if why in ("max_output_tokens", "max_tokens") else "refusal" if why == "content_filter"
            else "end_turn")
    # the name asked for, not Sail's spelling of it: common/llm.PRICES knows that one
    return SimpleNamespace(model=model, usage=usage, stop_reason=stop,
                           content=[SimpleNamespace(type="text", text=text)])


def results(batch: dict) -> list[tuple[str, object, str | None]]:
    """(custom_id, message or None, error or None) for each request of a finished batch."""
    out = []
    for x in batch.get("results") or []:
        resp = x.get("response") or {}
        resp = resp.get("body", resp)
        err = x.get("error") or (resp.get("error") if isinstance(resp, dict) else None)
        if err or not resp:
            out.append((x.get("custom_id"), None, json.dumps(err)[:300] if err else "no answer"))
        else:
            out.append((x.get("custom_id"), message(resp), None))
    return out


def params_content(system: str, content, model: str = MODEL, max_tokens: int = 8000, cache_key: str | None = None,
                   temperature: float = 0) -> dict:
    """params() for content as the Messages API has it: a text, or blocks of text and base64 images."""
    if isinstance(content, str):
        content = [{"type": "text", "text": content}]
    parts = []
    for b in content:
        if b.get("type") == "image":
            src = b["source"]
            parts.append({"type": "input_image", "image_url": f"data:{src.get('media_type', 'image/jpeg')};base64,{src['data']}"})
        elif b.get("type") == "text":
            parts.append({"type": "input_text", "text": b["text"]})
    p = params(system, [], "", model, max_tokens, cache_key, temperature)
    p["input"] = [{"role": "user", "content": parts}]
    return p


def looping(text: str, times: int = 8, longest: int = 400, least: int = 200) -> bool:
    """Whether text ends in one piece said over and over, at least times in a row (and over at least least
    characters): at temperature 0 DeepSeek sometimes goes round like that until it is cut off, and gives the same loop
    when asked the same again (contents/toc_context.py, Raey and Capito, 21-12: one series until 64,000 tokens)."""
    for p in range(1, longest + 1):
        span = max(p * times, least)
        s = text[-span:]
        if len(s) == span and s[p:] == s[:-p]:
            return True
    return False


class _Batcher:
    """Gathers the questions of many threads into batches: every WAIT seconds what came in goes as one batch, and the
    batches sent are looked at every POLL seconds."""
    WAIT, POLL = 5.0, 15.0

    def __init__(self):
        self.lock = threading.Lock()
        self.queue: list[tuple[str, dict, Future]] = []
        self.sent: dict[str, dict[str, Future]] = {}
        self.ids = itertools.count(1)
        self.thread = None

    def ask(self, p: dict) -> Future:
        f = Future()
        with self.lock:
            self.queue.append((f"q{next(self.ids):07d}", p, f))
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self.loop, daemon=True, name="sail-batcher")
                self.thread.start()
        return f

    def loop(self):
        looked = 0.0
        while True:
            time.sleep(self.WAIT)
            with self.lock:
                todo, self.queue = self.queue, []
            if todo:
                try:
                    for bid, reqs in submit([[{"custom_id": c, "params": p}] for c, p, _ in todo], "vragen", log=lambda *a: None):
                        futs = {c: f for c, _, f in todo}
                        self.sent[bid] = {r["custom_id"]: futs[r["custom_id"]] for r in reqs}
                except Exception as e:   # NoCredit too: every thread that asked gets it
                    for _, _, f in todo:
                        f.set_exception(e)
            if self.sent and time.time() - looked >= self.POLL:
                looked = time.time()
                for bid in list(self.sent):
                    try:
                        info = status(bid)
                    except Exception:
                        continue
                    if info.get("status") not in ("completed", "failed", "expired", "cancelled"):
                        continue
                    futs = self.sent.pop(bid)
                    for c, msg, err in results(info):
                        f = futs.pop(c, None)
                        if f is not None:
                            f.set_result(msg) if msg is not None else f.set_exception(RuntimeError(f"Sail: {err}"))
                    for f in futs.values():
                        f.set_exception(RuntimeError(f"Sail: no answer in batch {bid} ({info.get('status')})"))
            with self.lock:
                if not self.queue and not self.sent:
                    self.thread = None
                    return


_batcher = _Batcher()


def ask(system: str, content, model: str = MODEL, max_tokens: int = 8000, timeout: int = 4 * 3600, tries: int = 3,
        temperature: float = 0):
    """One question, answered through a batch (see _Batcher): an object shaped like an API Message. A request Sail
    failed on ("task failed during processing") is asked again, up to tries in all; NoCredit at once."""
    import hashlib
    p = params_content(system, content, model, max_tokens, hashlib.sha256(system.encode()).hexdigest()[:16], temperature)
    for k in range(tries):
        try:
            return _batcher.ask(p).result(timeout=timeout)
        except NoCredit:
            raise
        except RuntimeError:
            if k == tries - 1:
                raise
