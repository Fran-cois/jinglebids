"""Forge: a generic solver agent that writes rule-first RuleSpecs for checklist problems."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent


def tier_model(tier):
    """`provider:model` for a RuleSpec tier, from REVIEW_LIGHT_MODEL or REVIEW_BIG_MODEL (default Verda)."""
    from review.checkers import models
    return models.ref(models.light() if tier == "light" else models.big())


def agent_model():
    """`provider:model` of the Forge agent, from FORGE_AGENT_MODEL (default Verda)."""
    from review.checkers import models
    return models.ref(models.agent())


def bare_model(model):
    return model.split(":", 1)[1] if ":" in model else model


def _model_prices(entry):
    """Read input and output prices per million tokens from one price entry of unknown shape."""
    if not isinstance(entry, dict):
        return None
    pin = pout = None
    for k, v in entry.items():
        if not isinstance(v, (int, float)) or "over" in k or "cache" in k or "batch" in k:
            continue
        if k.startswith("input") and pin is None:
            pin = v
        elif k.startswith("output") and pout is None:
            pout = v
    if pin is None or pout is None:
        return None
    out = {"input": float(pin), "output": float(pout)}
    for k in ("input_over_100k", "output_over_100k"):
        if isinstance(entry.get(k), (int, float)):
            out[k] = float(entry[k])
    return out


def load_prices():
    """Prefer the bench price file (task 3) when it exists, else the verified forge copy."""
    for path in (REPO / "bench" / "config" / "prices.json", ROOT / "prices.json"):
        if not path.exists():
            continue
        data = json.loads(path.read_text())
        table = data.get("models", data)
        prices = {m: p for m, e in table.items() if (p := _model_prices(e))}
        if prices:
            if path.parent != ROOT:
                for m, e in json.loads((ROOT / "prices.json").read_text())["models"].items():
                    parsed = _model_prices(e)
                    if parsed:
                        prices.setdefault(m, parsed)
            return prices
    return {}


def cost_usd(model, input_tokens, output_tokens, prices=None):
    """Cost from official per-million prices; None when the model has no known price."""
    p = (prices if prices is not None else load_prices()).get(bare_model(model))
    if p is None:
        return None
    over = input_tokens > 100_000 and "input_over_100k" in p
    pin = p["input_over_100k"] if over else p["input"]
    pout = p.get("output_over_100k", p["output"]) if over else p["output"]
    if pin is None or pout is None:
        return None
    return (input_tokens * pin + output_tokens * pout) / 1_000_000
