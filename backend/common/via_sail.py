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
"""

import base64
import json
import threading
import time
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
           cache_key: str | None = None) -> dict:
    """One Responses API request: the prompt as instructions, the JPEG images and the request text as the user's turn.
    No reasoning: on the transcription test thinking made DeepSeek worse, slower and dearer. cache_key (the prompt's
    sha) asks Sail to keep the prompt in its cache, where reading it again costs nothing."""
    content = [{"type": "input_image", "image_url": "data:image/jpeg;base64," + base64.b64encode(img).decode()}
               for img in images]
    content.append({"type": "input_text", "text": text})
    return {"model": model, "service_tier": "flex", "instructions": system, "max_output_tokens": max_tokens,
            "temperature": 0, "reasoning": {"effort": "none"}, "input": [{"role": "user", "content": content}],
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
