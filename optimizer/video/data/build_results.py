"""Build video/data/results.json from one benchmark run directory.

Usage: python3 video/data/build_results.py bench/results/final-heldout [CANDIDATE] [REJECTED]

Every number is read from the run files. Missing values stay null (shown as "n/a").
Amounts stay in USD because the benchmark does not invent an exchange rate.
"""
import csv
import json
import sys
from pathlib import Path

LABELS = {
    "A": "A: big model, site read with Keenable",
    "A_raw": "A_raw: big model, raw HTML",
    "B": "B: rules only",
    "C": "C: hand-written cascade",
    "F": "F: Forge with Keenable",
    "F_nok": "F_nok: Forge without Keenable",
}


def num(row, key):
    try:
        return float(row[key])
    except (KeyError, TypeError, ValueError):
        return None


def main():
    run = Path(sys.argv[1])
    candidate = sys.argv[2] if len(sys.argv) > 2 else "F"
    rejected_name = sys.argv[3] if len(sys.argv) > 3 else "F_nok"
    rows = {r["variant"]: r for r in csv.DictReader(open(run / "summary.csv", encoding="utf-8"))}
    manifest = json.loads((run / "manifest.json").read_text())
    variants = [{
        "variant": v, "label": LABELS.get(v, v),
        "item_accuracy": num(rows[v], "item_accuracy"),
        "cost_per_site_usd": num(rows[v], "cost_per_site_usd"),
        "p95_latency_s": num(rows[v], "latency_p95_s"),
        "model_calls_per_site": num(rows[v], "model_calls_per_site"),
    } for v in LABELS if v in rows]

    gate = json.loads((run / f"gate_{candidate}.json").read_text())
    plain = {"item_accuracy": "Same accuracy as the big model",
             "acceptable_product_recall": "Every prohibited store caught",
             "cost_per_site": "Cheaper per store"}
    reasons = [plain.get(c["id"], c["id"]) for c in gate["conditions"] if c["passed"]]

    rejected = None
    rej_path = run / f"gate_{rejected_name}.json"
    if rej_path.exists():
        rg = json.loads(rej_path.read_text())
        if not rg["eligible"]:
            floor = (num(rows["A"], "item_accuracy") or 0) - 0.02
            rejected = {"variant": rejected_name,
                        "reason": "Without Keenable research: {:.1%} accuracy, below the {:.1%} gate".format(
                            num(rows[rejected_name], "item_accuracy") or 0, floor)}

    def side(v, label):
        r = rows.get(v)
        if r is None:
            return None
        return {"variant": v, "label": label, "item_accuracy": num(r, "item_accuracy"),
                "cost_per_site_usd": num(r, "cost_per_site_usd"),
                "input_tokens_per_site": num(r, "input_tokens_per_site"),
                "fetch_failures": num(r, "failed_pages_per_site")}

    roi = json.loads((run / "roi.json").read_text()) if (run / "roi.json").exists() else {}
    m = roi.get("measured", {})
    per_1000 = 1000
    base = m.get("baseline_cost_per_site_usd")
    cand = m.get("candidate_cost_per_site_usd")
    savings = {"period": "per 1,000 stores reviewed (scenario volume, measured unit costs)", "currency": "USD",
               "baseline_eur": base * per_1000 if base is not None else None,
               "actual_eur": cand * per_1000 if cand is not None else None}
    if base is not None and cand is not None:
        savings["requester_share_eur"] = savings["supplier_share_eur"] = (base - cand) * per_1000 / 2
    else:
        savings["requester_share_eur"] = savings["supplier_share_eur"] = None

    spec_path = None
    for e in manifest.get("variants", []):
        if e.get("name") == candidate:
            spec_path = e.get("spec_path")
    ladder = []
    if spec_path and Path(spec_path).exists():
        spec = json.loads(Path(spec_path).read_text())
        for item, steps in spec["items"].items():
            uses_model = any(s.get("type") == "model" for s in steps)
            ladder.append({"item": item, "stops_at": "light" if uses_model else "rules", "cost_usd": None})

    out = {
        "fixture": False,
        "run_id": manifest.get("run_id", run.name),
        "note": f"Built from {run} by video/data/build_results.py. Held-out sites only. Amounts in USD.",
        "variants": variants,
        "gate": {"baseline": gate["baseline"], "candidate": candidate, "eligible": gate["eligible"], "reasons": reasons},
        "rejected": rejected,
        "keenable": {"with": side("A", "With Keenable (clean text)"), "without": side("A_raw", "Without Keenable (raw HTML)")},
        "savings": savings,
        "forge": {"with_keenable": side("F", "Forge with Keenable"), "without_keenable": side("F_nok", "Forge without Keenable")},
        "ladder": ladder,
    }
    dest = Path(__file__).resolve().parent / "results.json"
    dest.write_text(json.dumps(out, indent=2))
    print("wrote", dest)


if __name__ == "__main__":
    main()
