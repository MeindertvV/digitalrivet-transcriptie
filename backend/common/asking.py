"""Asking Haiku about many pieces of text (the model and its prices are common/llm.py's): a few requests at a time, as
message batches at half the price (collected again by a later run while they are open), or through the subscription
(common/via_claude.py) when the API's credit is gone. translation/bible.py and bible_text/sv_jt.py ask through it.

A piece is a dict with an "id"; the caller gives request(piece) -> (system, text) and finish(piece, answer, cost, usage)
-> (lines failed, cost), which checks and stores the answer (and may ask again through ask()).
"""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from common import llm, via_claude
from common.env import saved_env

BATCH = 2000           # requests in one message batch


def custom_id(piece_id: str) -> str:
    """A batch's request id may hold letters, digits, - and _ only."""
    return piece_id.replace(".", "_").replace(":", "-")


def answer_of(msg) -> str:
    return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")


class Asker:
    def __init__(self, via: str = "api", effort: str = "medium", max_tokens: int = 16000, model: str = llm.MODEL_HAIKU):
        if not llm.is_haiku(model):
            raise PermissionError(f"{model}: only Haiku is asked here (CLAUDE.md)")
        self.via, self.effort, self.max_tokens, self.model = via, effort, max_tokens, model
        self.client = None

    def api(self):
        if self.client is None:
            if not saved_env("ANTHROPIC_API_KEY"):
                sys.exit("ANTHROPIC_API_KEY is not set (source ~/.anthropic_env).")
            self.client = llm.client(saved_env("ANTHROPIC_WORKSPACE_ID") or None, max_retries=5)
        return self.client

    def params(self, system: str, text: str) -> dict:
        return dict(model=self.model, max_tokens=self.max_tokens, output_config={"effort": self.effort},
                    system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                    messages=[{"role": "user", "content": text}])

    def ask(self, system: str, text: str):
        """(answer, cost, usage) of one request, through the API or the subscription."""
        if self.via == "claude":
            msg = via_claude.ask(system, text, self.model, self.effort)
            return msg.content[0].text, 0.0, msg.usage
        with self.api().messages.stream(**self.params(system, text)) as s:
            msg = s.get_final_message()
        return answer_of(msg), llm.cost_of(self.model, msg.usage, False), msg.usage

    def run(self, todo: list[dict], step, at_once: int, label: str = "") -> float:
        """step(piece) -> (lines failed, cost) for each piece, at_once at a time; the cost of them all. The API's credit
        gone or the subscription's limit reached ends the run (exit)."""
        failed, spent, k, t0 = 0, 0.0, 0, time.time()
        with ThreadPoolExecutor(at_once) as pool:
            futs = {pool.submit(step, p): p for p in todo}
            for f in as_completed(futs):
                k += 1
                try:
                    n, cost = f.result()
                    failed += n
                    spent += cost
                except Exception as e:  # noqa: BLE001 — one piece failing does not stop the run; it is asked next time
                    print(f"  {futs[f]['id']}: {type(e).__name__}: {e}", flush=True)
                    if "credit balance" in str(e).lower() or isinstance(e, via_claude.UsageLimit):
                        pool.shutdown(cancel_futures=True)
                        sys.exit(f"Stopped: {e}")
                if k % 25 == 0 or k == len(todo):
                    print(f"  {label}{k}/{len(todo)}  ${spent:.2f}  lines failed {failed}  {time.time() - t0:.0f}s", flush=True)
        return spent

    def batch(self, todo: list[dict], request, finish, state_file: Path, at_once: int, poll: int = 60, label: str = "") -> None:
        """The pieces as message batches; each answer through finish(), at_once at a time (what it asks again goes outside
        the batch); a request the batch did not answer is asked again outside it."""
        from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
        from anthropic.types.messages.batch_create_params import Request
        state = json.loads(state_file.read_text()) if state_file.exists() else []
        by = {custom_id(p["id"]): p for p in todo}
        sent = {c for b in state for c in b["ids"]}
        new = [p for p in todo if custom_id(p["id"]) not in sent]
        client = self.api()
        for k in range(0, len(new), BATCH):
            chunk = new[k:k + BATCH]
            reqs = [Request(custom_id=custom_id(p["id"]), params=MessageCreateParamsNonStreaming(**self.params(*request(p))))
                    for p in chunk]
            b = client.messages.batches.create(requests=reqs)
            state.append({"id": b.id, "ids": [custom_id(p["id"]) for p in chunk], "at": time.strftime("%Y-%m-%d %H:%M")})
            state_file.write_text(json.dumps(state, indent=1))
            print(f"{label}batch {b.id} with {len(chunk)} requests", flush=True)
        while state:
            for b in list(state):
                info = client.messages.batches.retrieve(b["id"])
                if info.processing_status != "ended":
                    c = info.request_counts
                    print(f"  {label}{b['id']}: {c.processing} processing, {c.succeeded} done, {c.errored} errored", flush=True)
                    continue
                answers, again = {}, []
                for res in client.messages.batches.results(b["id"]):
                    p = by.get(res.custom_id)
                    if p is None:
                        continue
                    if res.result.type == "succeeded":
                        msg = res.result.message
                        answers[res.custom_id] = (answer_of(msg), llm.cost_of(self.model, msg.usage, True), msg.usage)
                    else:
                        again.append(p)
                self.run([by[c] for c in answers], lambda p: finish(p, *answers[custom_id(p["id"])]), at_once, label)
                if again:
                    print(f"  {label}{len(again)} requests of {b['id']} unanswered: asked outside the batch", flush=True)
                    self.run(again, lambda p: finish(p, *self.ask(*request(p))), at_once, label)
                state.remove(b)
                state_file.write_text(json.dumps(state, indent=1))
            if state:
                time.sleep(poll)
        state_file.unlink(missing_ok=True)
