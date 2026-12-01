"""What a request to a model costs, and the client that sends it.

One place for everything about asking a model (REFACTOR_PLAN.md steps 58-61). The prices stood in
transcription/transcribe.py, from which the translation took cost_of too; client() is what transcribe.py,
translate.py, translate_toc.py, profile.py and genre_haiku.py each built themselves; is_haiku() is the rule of
translate.py. MODEL_HAIKU is the one name of the model that translates and transcribes (CLAUDE.md).
"""

MODEL_HAIKU = "claude-haiku-5-5"
# Only for the second reading of the Opera's scan check, of what Haiku left undecided (owner, 25-11:
# opera_calvini/check_haiku.py second), and for correcting the works of CORRECT_SONNET (below). Nothing translates or
# transcribes with it.
MODEL_SONNET = "claude-sonnet-5-5"

# The route of transcription/correct.py: a transcription corrected page by page beside its scan, the model giving only
# the corrections. Sonnet only for a work named here, each on the owner's word for that run; any other work has no
# model for this step until the owner names it. The rule "only Haiku" of translate.py and transcribe.py stays as it is.
CORRECT_SONNET = {
    "W05886": "owner, 1-12: Piscator, Volumen thesium, page by page with Sonnet, all pages",
}

# $ per million tokens (input, output). Cache writes cost 1.25x input, cache reads 0.1x (CACHE_READ: other shares).
PRICES = {
    MODEL_HAIKU: (0.10, 0.50),
    MODEL_SONNET: (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-fable-5-1": (10.00, 50.00),
}
CACHE_READ = {MODEL_SONNET: 0.05}   # $0.10 a million on Sonnet 5.5


def cost_of(model: str, usage, batch: bool) -> float:
    p_in, p_out = PRICES.get(model, PRICES.get(model.rsplit("-", 1)[0], (0, 0)))
    get = lambda k: getattr(usage, k, None) or 0
    dollars = (get("input_tokens") * p_in
               + get("cache_creation_input_tokens") * p_in * 1.25
               + get("cache_read_input_tokens") * p_in * CACHE_READ.get(model, 0.1)
               + get("output_tokens") * p_out) / 1e6
    return dollars / 2 if batch else dollars


def is_haiku(model: str) -> bool:
    """Whether a model name is Haiku, as `claude --model` or the API names it. Only Haiku translates (CLAUDE.md)."""
    return model.startswith("claude-haiku-") or model == "haiku"


def correct_model(work: str) -> str:
    """The model that corrects a work beside its scans (transcription/correct.py): Sonnet for a work of CORRECT_SONNET,
    for any other none (PermissionError)."""
    if work[:6] in CORRECT_SONNET:
        return MODEL_SONNET
    raise PermissionError(f"{work}: no model corrects this work; Sonnet only on the owner's word (common/llm.CORRECT_SONNET)")


def client(workspace: str | None = None, **options):
    """An Anthropic client. A key not scoped to a workspace must name one on every request: give it as workspace.
    The rest (max_retries, api_key) goes to the client as it is. anthropic is only loaded here, so a script that
    only counts costs does not load it."""
    import anthropic
    if workspace:
        options["default_headers"] = {"anthropic-workspace-id": workspace}
    return anthropic.Anthropic(**options)
