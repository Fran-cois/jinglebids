"""Run a RuleSpec on one site: review(site, spec_path, variant) -> ReviewResult."""
import inspect
import json
import re
import time

from review.types import ITEMS, ItemResult, ReviewResult, Usage

from . import bare_model, tier_model
from .dsl import interpret, validate_spec

MODEL_SYSTEM = (
    "You check one item of a checklist for one case. Use only the excerpt given. "
    'Reply with JSON only: {"verdict": "pass" | "fail" | "unsure", "evidence": "<short quote, at most 200 characters>"}. '
    "Answer unsure when the excerpt does not show the answer."
)

_client = None


def _anthropic():
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic()
    return _client


def create_message(client, **kw):
    """messages.create at temperature 0. SDK 2.16 has no temperature argument, so it goes in extra_body;
    if the API rejects the field, retry once without it."""
    if "temperature" in inspect.signature(client.messages.create).parameters:
        return client.messages.create(temperature=0, **kw)
    try:
        return client.messages.create(extra_body={"temperature": 0}, **kw)
    except Exception as e:  # noqa: BLE001 - only a rejected temperature field is retried
        if "temperature" not in str(e).lower():
            raise
        return client.messages.create(**kw)


def parse_verdict(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    if m:
        try:
            d = json.loads(m.group(0))
            return str(d.get("verdict", "unsure")).lower(), str(d.get("evidence", ""))
        except (ValueError, AttributeError):
            pass
    low = (text or "").lower()
    for v in ("pass", "fail"):
        if re.search(rf"\b{v}\b", low):
            return v, ""
    return "unsure", ""


def anthropic_call(model, prompt, excerpt):
    """One model call at temperature 0. Returns (text, input_tokens, output_tokens)."""
    r = create_message(
        _anthropic(), model=model, max_tokens=200, system=MODEL_SYSTEM,
        messages=[{"role": "user", "content": f"{prompt}\n\n<excerpt>\n{excerpt}\n</excerpt>"}])
    text = "".join(getattr(b, "text", "") for b in r.content)
    return text, r.usage.input_tokens, r.usage.output_tokens


def verda_call(model, prompt, excerpt):
    """One Verda call at temperature 0 (bare model ID). Returns (text, input_tokens, output_tokens)."""
    from review.checkers import llm
    return llm.verda_call(model, MODEL_SYSTEM, f"{prompt}\n\n<excerpt>\n{excerpt}\n</excerpt>", 2000)


def default_call(model_ref, prompt, excerpt):
    """Dispatch on the provider of a `provider:model` reference."""
    provider, model = model_ref.split(":", 1) if ":" in model_ref else ("anthropic", model_ref)
    return (verda_call if provider == "verda" else anthropic_call)(model, prompt, excerpt)


def load_spec(spec_path, item_ids=ITEMS):
    with open(spec_path) as f:
        return validate_spec(json.load(f), set(item_ids))


def review(site, spec_path, variant="F", call=None, spec=None, item_ids=ITEMS):
    """Review one SiteSnapshot with a RuleSpec. Never raises: errors go into ReviewResult.error.

    call(model_ref, prompt, excerpt) -> (text, input_tokens, output_tokens), where model_ref is
    `provider:model` from tier_model(); defaults to default_call (Verda unless overridden).
    """
    call = call or default_call
    usage = {}
    t0 = time.monotonic()
    models_for = {"light": tier_model("light"), "big": tier_model("big")}

    def model_fn(tier, prompt, excerpt):
        ref = models_for[tier]
        model = bare_model(ref)
        u = usage.setdefault(ref, Usage(provider=ref.split(":", 1)[0] if ":" in ref else "anthropic", model=model))
        u.calls += 1
        text, tin, tout = call(ref, prompt, excerpt)
        u.input_tokens += tin
        u.output_tokens += tout
        v, ev = parse_verdict(text)
        return v, ev, model

    try:
        spec = spec if spec is not None else load_spec(spec_path, item_ids)
        out = interpret(spec, site, item_ids, model_fn)
        items = {i: ItemResult(item=i, verdict=v, evidence=ev[:300], decided_by=by) for i, (v, ev, by) in out.items()}
        err = ""
    except Exception as e:  # noqa: BLE001 - review never raises, the error is recorded
        items = {i: ItemResult(item=i, verdict="unsure") for i in item_ids}
        err = f"{type(e).__name__}: {e}"[:500]
    return ReviewResult(site_id=site.site_id, variant=variant, items=items, usage=list(usage.values()),
                        latency_s=round(time.monotonic() - t0, 4), error=err)
