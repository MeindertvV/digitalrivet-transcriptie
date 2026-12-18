"""What a request to a model costs, and the client that sends it.

One place for everything about asking a model (REFACTOR_PLAN.md steps 58-61). The prices stood in
transcription/transcribe.py, from which the translation took cost_of too; client() is what transcribe.py,
translate.py, translate_toc.py, profile.py and genre_haiku.py each built themselves; is_haiku() is the rule of
translate.py. MODEL_HAIKU is the one name of the model that translates and transcribes (CLAUDE.md).
"""

from common.paths import AGY  # noqa: F401  (the agy command, for agy_command)

MODEL_HAIKU = "claude-haiku-5-5"
MODEL_GLM = "zai-org/GLM-5.3-Flash"   # on Gonka (common/via_gonka.py): translate.py's default, and OCR+ (ocr/ocr_plus.py)
# Only for the second reading of the Opera's scan check, of what Haiku left undecided (owner, 25-11:
# opera_calvini/check_haiku.py second), for the places of the Bible of Tremellius and Junius that Haiku's two looks left
# open (owner, 10-12: "dan met Sonnet"; bible_text/junius_prints.py second), and for correcting the works of CORRECT_SONNET
# (below). Nothing translates or transcribes with it.
MODEL_SONNET = "claude-sonnet-5-5"

# The route of transcription/correct.py: a transcription corrected page by page beside its scan, the model giving only
# the corrections. Sonnet only for a work named here, each on the owner's word for that run; any other work has no
# model for this step until the owner names it. The rule "only Haiku" of translate.py and transcribe.py stays as it is.
CORRECT_SONNET = {
    "W05886": "owner, 1-12: Piscator, Volumen thesium, page by page with Sonnet, all pages",
}

# The second model that transcribes (owner, 18-12: "Ja, inbouwen"): DeepSeek V4.1 Flash 1214 at Sail Research, in batch
# on the Flex tier (common/via_sail.py, transcribe.py --via sail). On the test of /data/prdl/testset/work/vision_bench
# it read a whole book better than Haiku (98,1 against 96,3); in the pipeline, with its long prompt, 10 pages of Ames
# scored 96,4 against Haiku's 95,8 at $0.048 a book of 300 pages against $0.10. Its batch price is the price: no batch
# half on top (NO_BATCH_HALF); input read again from Sail's cache costs nothing.
MODEL_DEEPSEEK = "deepseek-ai/DeepSeek-V4.1-Flash-1214"

# $ per million tokens (input, output). Cache writes cost 1.25x input, cache reads 0.1x (CACHE_READ: other shares).
PRICES = {
    MODEL_DEEPSEEK: (0.05, 0.15),
    MODEL_HAIKU: (0.10, 0.50),
    MODEL_SONNET: (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-fable-5-1": (10.00, 50.00),
}
CACHE_READ = {MODEL_SONNET: 0.05, MODEL_DEEPSEEK: 0.0}   # $0.10 a million on Sonnet 5.5; free at Sail
NO_BATCH_HALF = {MODEL_DEEPSEEK}


def cost_of(model: str, usage, batch: bool) -> float:
    p_in, p_out = PRICES.get(model, PRICES.get(model.rsplit("-", 1)[0], (0, 0)))
    get = lambda k: getattr(usage, k, None) or 0
    dollars = (get("input_tokens") * p_in
               + get("cache_creation_input_tokens") * p_in * 1.25
               + get("cache_read_input_tokens") * p_in * CACHE_READ.get(model, 0.1)
               + get("output_tokens") * p_out) / 1e6
    return dollars / 2 if batch and model not in NO_BATCH_HALF else dollars


def is_haiku(model: str) -> bool:
    """Whether a model name is Haiku, as `claude --model` or the API names it. Only Haiku translates (CLAUDE.md)."""
    return model.startswith("claude-haiku-") or model == "haiku"


def correct_model(work: str) -> str:
    """The model that corrects a work beside its scans (transcription/correct.py): Sonnet for a work of CORRECT_SONNET,
    for any other none (PermissionError)."""
    if work[:6] in CORRECT_SONNET:
        return MODEL_SONNET
    raise PermissionError(f"{work}: no model corrects this work; Sonnet only on the owner's word (common/llm.CORRECT_SONNET)")


# The route of transcription/correct.py through the Antigravity CLI (owner, 2-12: "Doe een controlerun door Google's
# verschillende llm's", on the Google AI Pro subscription, agy): Gemini 4 Neon, Carbon and Hydrogen at an effort.
# The subscription pays: no price per token (cost_of gives 0), but a weekly and a five-hour quota (agy_quota). A trial
# may ask about any work; a run that writes a work's corrections only for a work named here, on the owner's yes.
AGY_MODELS = {f"gemini-4-{m}-{e}" for m in ("neon", "carbon", "hydrogen") for e in ("low", "medium", "high", "xhigh")}
CORRECT_AGY: dict[str, str] = {
    "W05886": "owner, 2-12: \"Ja, W05886 (445 pag.)\": Piscator, Volumen thesium, all pages with Gemini 4 Hydrogen-high",
}


def correct_agy(work: str, model: str, trial: bool) -> str:
    """The Google model that corrects a work beside its scans through agy; PermissionError where it may not."""
    if model not in AGY_MODELS:
        raise PermissionError(f"{model}: not one of Google's models for agy (common/llm.AGY_MODELS)")
    if not trial and work[:6] not in CORRECT_AGY and "*" not in CORRECT_AGY:
        raise PermissionError(f"{work}: no run through agy without the owner's yes (common/llm.CORRECT_AGY); a trial with --out may")
    return model


def agy_command(prompt: str, model: str, add_dirs=(), schema: dict | None = None, timeout_s: int = 0) -> list[str]:
    """The agy command that asks one question and prints the answer as JSON: in its sandbox (no shell outside it), the
    folders it may read added, the answer held to schema."""
    import json
    if model not in AGY_MODELS:
        raise PermissionError(f"{model}: not one of Google's models for agy (common/llm.AGY_MODELS)")
    cmd = [str(AGY), "-p", prompt, "--model", model, "--output-format", "json", "--sandbox",
           "--disable-slash-commands"]
    for d in add_dirs:
        cmd += ["--add-dir", str(d)]
    if schema:
        cmd += ["--json-schema", json.dumps(schema)]
    if timeout_s:
        cmd += ["--print-timeout", f"{timeout_s}s"]
    return cmd


def agy_usage(result: dict):
    """agy's usage as the API counts it: input_tokens without the cached part, which is cache_read_input_tokens;
    output_tokens with the thinking (thinking_tokens apart as well)."""
    from types import SimpleNamespace
    u = result.get("usage") or {}
    cached = u.get("cache_read_tokens") or 0
    return SimpleNamespace(input_tokens=max(0, (u.get("input_tokens") or 0) - cached), cache_read_input_tokens=cached,
                           cache_creation_input_tokens=0, output_tokens=u.get("output_tokens") or 0,
                           thinking_tokens=u.get("thinking_tokens") or 0)


def agy_quota(text: str) -> dict:
    """What is left of the Gemini quota, in percent, from `agy usage`: {"weekly": 99, "five_hour": 42}."""
    import re
    out = {}
    for line in text.splitlines():
        m = re.match(r"Gemini Models\t(Weekly|Five Hour) Limit Remaining\t(\d+)%", line)
        if m:
            out["weekly" if m[1] == "Weekly" else "five_hour"] = int(m[2])
    return out


def client(workspace: str | None = None, **options):
    """An Anthropic client. A key not scoped to a workspace must name one on every request: give it as workspace.
    The rest (max_retries, api_key) goes to the client as it is. anthropic is only loaded here, so a script that
    only counts costs does not load it."""
    import anthropic
    if workspace:
        options["default_headers"] = {"anthropic-workspace-id": workspace}
    return anthropic.Anthropic(**options)
