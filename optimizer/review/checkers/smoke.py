"""Live smoke run on fixture snapshots: prints verdicts, tokens and cost.

python -m review.checkers.smoke --fixture tests/fixtures/t2_sites --variants B,C [--source keenable]
Cost uses bench/config/prices.json when present, else tests/fixtures/t2_prices.json. A model
with no known price makes the cost null, never zero.
"""
import argparse
import json
import os

from review.checkers.run import review
from review.checkers.snapshot_io import list_sites, read_snapshot
from review.types import ITEMS, SOURCE_FOR

PRICE_FILES = ("bench/config/prices.json", "tests/fixtures/t2_prices.json")


def load_prices(path=None):
    """Merge price files in order; the first file that prices a model wins."""
    out, used = {}, []
    for p in ([path] if path else PRICE_FILES):
        if p and os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
            models = data.get("models", data)
            for m, v in models.items():
                if isinstance(v, dict) and m not in out:
                    i = v.get("input_per_mtok", v.get("input"))
                    o = v.get("output_per_mtok", v.get("output"))
                    if i is not None and o is not None:
                        out[m] = (float(i), float(o))
            used.append(p)
    return out, (", ".join(used) or None)


def cost_usd(usage, prices):
    total = 0.0
    for u in usage:
        if u.calls == 0 or u.provider == "keenable":
            continue
        if u.model not in prices:
            return None
        i, o = prices[u.model]
        total += u.input_tokens / 1e6 * i + u.output_tokens / 1e6 * o
    return round(total, 6)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", required=True)
    ap.add_argument("--variants", default="B,C")
    ap.add_argument("--prices")
    a = ap.parse_args(argv)
    prices, price_file = load_prices(a.prices)
    grand = 0.0
    for v in a.variants.split(","):
        for site_id in list_sites(a.fixture):
            site = read_snapshot(a.fixture, site_id, SOURCE_FOR.get(v, "keenable"))
            r = review(site, v)
            c = cost_usd(r.usage, prices)
            grand = None if (grand is None or c is None) else grand + c
            print(f"\n[{v}] {site_id} {site.url} latency {r.latency_s}s cost_usd {c}"
                  + (f" ERROR {r.error}" if r.error else ""))
            for i in ITEMS:
                it = r.items[i]
                print(f"  {i:20s} {it.verdict:7s} by {it.decided_by or '-':18s} {it.evidence[:90]!r}")
            for u in r.usage:
                print(f"  usage {u.provider}/{u.model}: calls {u.calls}, in {u.input_tokens}, out {u.output_tokens}")
    print(f"\nTotal model cost_usd: {None if grand is None else round(grand, 6)} (prices from {price_file})")


if __name__ == "__main__":
    main()
