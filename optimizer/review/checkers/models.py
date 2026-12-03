"""Model choice as a setting. A model reference is written `provider:model`.

Defaults run on Verda because the Anthropic account has no credit (3 Dec 2026).
Overrides, read at call time: REVIEW_BIG_MODEL, REVIEW_LIGHT_MODEL, FORGE_AGENT_MODEL.
Example: REVIEW_BIG_MODEL=anthropic:claude-sonnet-5-5
"""
import os

PROVIDERS = ("anthropic", "verda")
DEFAULTS = {
    "REVIEW_BIG_MODEL": "verda:kimi-k3-1-pro",
    "REVIEW_LIGHT_MODEL": "verda:deepseek-4-1-flash-1017",
    "FORGE_AGENT_MODEL": "verda:kimi-k3-1-pro",
}


def parse(ref):
    """Return (provider, bare model ID). A bare `claude-*` ID means anthropic, any other bare ID verda."""
    ref = (ref or "").strip()
    if ":" in ref:
        provider, model = ref.split(":", 1)
    else:
        provider, model = ("anthropic" if ref.startswith("claude-") else "verda"), ref
    provider = provider.strip().lower()
    if provider not in PROVIDERS or not model.strip():
        raise ValueError(f"bad model reference {ref!r}: use provider:model with provider in {PROVIDERS}")
    return provider, model.strip()


def setting(name):
    return parse(os.environ.get(name) or DEFAULTS[name])


def big():
    return setting("REVIEW_BIG_MODEL")


def light():
    return setting("REVIEW_LIGHT_MODEL")


def agent():
    return setting("FORGE_AGENT_MODEL")


def ref(pm):
    return f"{pm[0]}:{pm[1]}"


def bare(model_ref):
    """Bare model ID of a reference (used as the price key)."""
    return model_ref.split(":", 1)[1] if ":" in model_ref else model_ref
