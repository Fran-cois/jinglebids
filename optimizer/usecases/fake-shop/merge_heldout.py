"""Merge held-out rows of the fake shop runs into one run folder, then summarize and gate.

Usage: python3 usecases/fake-shop/merge_heldout.py OUT_RUN_ID SOURCE_RUN_ID [SOURCE_RUN_ID ...]
No model calls: it only copies measured rows and computes metrics from them.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
os.chdir(REPO)

from bench.run.metrics import write_gate, write_summary  # noqa: E402

CRITICAL = "not_listed_fake"


def main(out_id, sources):
    out = os.path.join("bench", "results", out_id)
    os.makedirs(out, exist_ok=True)
    rows, manifests = [], {}
    for src in sources:
        d = os.path.join("bench", "results", src)
        with open(os.path.join(d, "manifest.json"), encoding="utf-8") as f:
            manifests[src] = json.load(f)
        with open(os.path.join(d, "rows.jsonl"), encoding="utf-8") as f:
            rows += [json.loads(line) for line in f if line.strip()]
    rows = [r for r in rows if r.get("split") == "heldout"]
    with open(os.path.join(out, "rows.jsonl"), "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, sort_keys=True) + "\n")
    manifest = {"run_id": out_id, "problem": "forge/problems/fake-shop/problem.json", "split": "heldout",
                "row_count": len(rows), "source_runs": manifests,
                "note": "Held-out rows copied from the source runs; sites never shown to Forge."}
    with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, sort_keys=True)
        f.write("\n")
    summaries = write_summary(out)
    variants = [s["variant"] for s in summaries]
    gates = {}
    for cand in variants:
        if cand != "A" and "A" in variants:
            gates[cand] = write_gate(out, "A", cand, CRITICAL)
    for s in summaries:
        n = s["rows"]
        correct = round((s["item_accuracy"] or 0) * n)
        tokens = (s["input_tokens_per_site"] or 0) + (s["output_tokens_per_site"] or 0)
        print(f"{s['variant']}: accuracy {correct}/{n}, unsure rate {s['unsure_rate']:.3f}, "
              f"cost/site {s['cost_per_site_usd']} USD, median latency {s['latency_p50_s']} s, "
              f"tokens/site {tokens:.0f}, model calls/site {s['model_calls_per_site']}, errors {s['errors']}")
    for cand, g in gates.items():
        print(f"gate {cand} vs A: eligible {g['eligible']}")
        for c in g["conditions"]:
            print(f"  {c['id']}: {c['passed']} ({c['explanation']})")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
