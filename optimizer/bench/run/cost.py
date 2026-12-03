"""Cost calculation for benchmark rows."""
import hashlib
import json
import os
from typing import Any, Iterable

PRICES_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "config", "prices.json")


def load_prices(path: str = PRICES_PATH) -> dict:
    """Load the price file, returning an empty model map when absent."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {"models": {}}
    if not isinstance(data.get("models"), dict):
        data["models"] = {}
    return data


def sha256_file(path: str) -> str | None:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def usage_as_dicts(usage: Iterable[Any]) -> list[dict]:
    """Convert Usage dataclasses or dictionaries to plain dictionaries."""
    out = []
    for item in usage or []:
        if isinstance(item, dict):
            out.append(dict(item))
        else:
            out.append({
                "provider": getattr(item, "provider", ""),
                "model": getattr(item, "model", ""),
                "calls": getattr(item, "calls", 0),
                "input_tokens": getattr(item, "input_tokens", 0),
                "output_tokens": getattr(item, "output_tokens", 0),
            })
    return out


def cost_for_usage(usage: Iterable[Any], prices: dict | None = None) -> float | None:
    """Return the priced token cost in USD, or None when a needed price is missing.

    Keenable usage is counted in rows and summaries. Fetch and search requests are
    priced when an official request price is configured; monitors remain unpriced.
    Any other provider with a call or token use and no configured price makes the
    cost unknown.
    """
    if prices is None:
        prices = load_prices()
    models = prices.get("models") or {}
    total = 0.0
    for u in usage_as_dicts(usage):
        provider = str(u.get("provider") or "")
        model = str(u.get("model") or "")
        try:
            input_tokens = int(u.get("input_tokens") or 0)
            output_tokens = int(u.get("output_tokens") or 0)
        except (TypeError, ValueError):
            return None
        try:
            calls = int(u.get("calls") or 0)
        except (TypeError, ValueError):
            return None
        if provider == "keenable":
            service = (prices.get("services") or {}).get("keenable") or {}
            request_price = service.get("request_price_usd")
            priced_operations = set(service.get("priced_operations") or [])
            if request_price is not None and model in priced_operations:
                total += calls * float(request_price)
            continue
        if calls == 0 and input_tokens == 0 and output_tokens == 0:
            continue
        price = models.get(model) or {}
        input_price = price.get("input_per_mtok_usd")
        output_price = price.get("output_per_mtok_usd")
        if input_price is None or output_price is None:
            return None
        total += input_tokens * float(input_price) / 1_000_000.0
        total += output_tokens * float(output_price) / 1_000_000.0
    return total


def sum_usage(rows: Iterable[dict], provider: str | None = None) -> dict:
    """Aggregate calls and tokens across row usage lists."""
    total = {"calls": 0, "input_tokens": 0, "output_tokens": 0}
    for row in rows:
        for u in usage_as_dicts(row.get("usage")):
            if provider is not None and u.get("provider") != provider:
                continue
            total["calls"] += int(u.get("calls") or 0)
            total["input_tokens"] += int(u.get("input_tokens") or 0)
            total["output_tokens"] += int(u.get("output_tokens") or 0)
    return total
