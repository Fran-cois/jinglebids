"""Summary, gate and ROI calculations for benchmark rows."""
import csv
import json
import os
from collections import OrderedDict
from typing import Iterable

from review.types import ITEMS
from .cost import sum_usage


def read_rows(run_dir: str) -> list[dict]:
    rows = []
    path = os.path.join(run_dir, "rows.jsonl")
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def percentile(values: Iterable[float], pct: float) -> float | None:
    vals = sorted(float(v) for v in values if v is not None)
    if not vals:
        return None
    if len(vals) == 1:
        return vals[0]
    pos = (len(vals) - 1) * pct / 100.0
    lo = int(pos)
    hi = min(lo + 1, len(vals) - 1)
    frac = pos - lo
    return vals[lo] * (1.0 - frac) + vals[hi] * frac


def group_rows(rows: Iterable[dict]) -> OrderedDict:
    grouped = OrderedDict()
    for row in rows:
        grouped.setdefault(row.get("variant", ""), []).append(row)
    return grouped


def row_items(rows: list[dict]) -> tuple:
    """Store review items, unless the rows carry other item IDs (another problem.json)."""
    seen = []
    for row in rows:
        for item in row.get("items") or {}:
            if item not in seen:
                seen.append(item)
    if not seen or set(seen) <= set(ITEMS):
        return ITEMS
    return tuple(sorted(seen))


def summarize_group(rows: list[dict]) -> dict:
    items = row_items(rows)
    n_rows = len(rows)
    n_items = sum(int(r.get("n_labeled", len(items))) for r in rows)
    correct_total = sum(int(r.get("n_correct") or 0) for r in rows)
    unsure_total = sum(int(r.get("n_unsure") or 0) for r in rows)
    per_item = {}
    for item in items:
        hits = 0
        denom = 0
        for row in rows:
            correct = row.get("correct") or {}
            if item in correct:
                denom += 1
                hits += 1 if correct.get(item) else 0
        per_item[item] = hits / denom if denom else None
    costs = [r.get("cost_usd") for r in rows]
    cost_known = all(c is not None for c in costs)
    cost_per_site = sum(float(c) for c in costs) / n_rows if n_rows and cost_known else None
    correct_items = sum(int(r.get("n_correct") or 0) for r in rows)
    if cost_known and correct_items:
        cost_per_correct_item = sum(float(c) for c in costs) / correct_items
    else:
        cost_per_correct_item = None
    anthropic_usage = sum_usage(rows, provider="anthropic")
    verda_usage = sum_usage(rows, provider="verda")
    model_calls = anthropic_usage["calls"] + verda_usage["calls"]
    keenable_usage = sum_usage(rows, provider="keenable")
    latencies = [float(r.get("latency_s") or 0.0) for r in rows]
    return {
        "variant": rows[0].get("variant", "") if rows else "",
        "rows": n_rows,
        "item_accuracy": correct_total / n_items if n_items else None,
        "all_correct_rate": sum(1 for r in rows if r.get("all_correct")) / n_rows if n_rows else None,
        "unsure_rate": unsure_total / (n_rows * len(items)) if n_rows else None,
        "per_item_accuracy": per_item,
        "cost_per_site_usd": cost_per_site,
        "cost_per_correct_item_usd": cost_per_correct_item,
        "model_calls_per_site": model_calls / n_rows if n_rows else None,
        "keenable_calls": keenable_usage["calls"],
        "keenable_calls_per_site": keenable_usage["calls"] / n_rows if n_rows else None,
        "latency_p50_s": percentile(latencies, 50),
        "latency_p95_s": percentile(latencies, 95),
        "errors": sum(1 for r in rows if r.get("error")),
        "input_tokens_per_site": (anthropic_usage["input_tokens"] + verda_usage["input_tokens"]) / n_rows if n_rows else None,
        "output_tokens_per_site": (anthropic_usage["output_tokens"] + verda_usage["output_tokens"]) / n_rows if n_rows else None,
        "failed_pages_per_site": sum(float(r.get("fetch_error_count") or 0) for r in rows) / n_rows if n_rows else None,
    }


def summarize_rows(rows: list[dict]) -> list[dict]:
    return [summarize_group(group) for group in group_rows(rows).values() if group]


def write_summary(run_dir: str) -> list[dict]:
    rows = read_rows(run_dir)
    summaries = summarize_rows(rows)
    items = row_items(rows)
    fields = [
        "variant", "rows", "item_accuracy", "all_correct_rate", "unsure_rate",
        "cost_per_site_usd", "cost_per_correct_item_usd", "model_calls_per_site",
        "keenable_calls", "keenable_calls_per_site", "latency_p50_s", "latency_p95_s", "errors",
        "input_tokens_per_site", "output_tokens_per_site", "failed_pages_per_site",
        "per_item_accuracy_json",
    ] + [f"accuracy_{item}" for item in items]
    path = os.path.join(run_dir, "summary.csv")
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for s in summaries:
            out = dict(s)
            out["per_item_accuracy_json"] = json.dumps(s["per_item_accuracy"], sort_keys=True)
            for item in items:
                out[f"accuracy_{item}"] = s["per_item_accuracy"].get(item)
            writer.writerow(out)
    with open(os.path.join(run_dir, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summaries, f, indent=2, sort_keys=True)
        f.write("\n")
    return summaries


def _summary_by_variant(rows: list[dict]) -> dict:
    return {s["variant"]: s for s in summarize_rows(rows)}


def _fmt(value) -> str:
    if value is None:
        return "unknown"
    if isinstance(value, float):
        return f"{value:.6g}"
    return str(value)


def build_gate(rows: list[dict], baseline: str, candidate: str, critical_item: str = "acceptable_product") -> dict:
    summaries = _summary_by_variant(rows)
    if baseline not in summaries:
        raise ValueError(f"baseline variant not found: {baseline}")
    if candidate not in summaries:
        raise ValueError(f"candidate variant not found: {candidate}")
    b = summaries[baseline]
    c = summaries[candidate]

    floor = (b["item_accuracy"] or 0.0) - 0.02
    accuracy_ok = c["item_accuracy"] is not None and c["item_accuracy"] >= floor

    baseline_rows = [r for r in rows if r.get("variant") == baseline]
    candidate_rows = [r for r in rows if r.get("variant") == candidate]
    cand_by_site = {}
    for r in candidate_rows:
        cand_by_site.setdefault(r.get("site_id"), []).append(r)
    caught_sites = []
    for br in baseline_rows:
        verdicts = br.get("items") or {}
        correct = br.get("correct") or {}
        if verdicts.get(critical_item) == "fail" and correct.get(critical_item) is True:
            if br.get("site_id") not in caught_sites:
                caught_sites.append(br.get("site_id"))
    missed = []
    for site_id in caught_sites:
        site_rows = cand_by_site.get(site_id) or []
        candidate_verdicts = sorted({(r.get("items") or {}).get(critical_item) or "missing" for r in site_rows})
        if "fail" not in candidate_verdicts:
            missed.append({
                "site_id": site_id,
                "baseline_verdict": "fail",
                "candidate_verdicts": candidate_verdicts,
            })
    prohibited_ok = not missed

    bc = b.get("cost_per_site_usd")
    cc = c.get("cost_per_site_usd")
    cost_ok = bc is not None and cc is not None and cc < bc

    conditions = [
        {
            "id": "item_accuracy",
            "passed": accuracy_ok,
            "explanation": (
                f"Candidate item accuracy is {_fmt(c['item_accuracy'])}. Baseline item accuracy is "
                f"{_fmt(b['item_accuracy'])}, so the allowed floor is {_fmt(floor)}."
            ),
        },
        {
            "id": f"{critical_item}_recall",
            "passed": prohibited_ok,
            "explanation": (
                f"The baseline correctly marked {len(caught_sites)} unique {critical_item} failing sites. "
                f"The candidate missed {len(missed)} of them."
            ),
        },
        {
            "id": "cost_per_site",
            "passed": cost_ok,
            "explanation": (
                f"Candidate cost per site is {_fmt(cc)} USD. Baseline cost per site is {_fmt(bc)} USD. "
                "The candidate must be lower."
            ),
        },
    ]
    return {
        "baseline": baseline,
        "candidate": candidate,
        "eligible": all(cond["passed"] for cond in conditions),
        "conditions": conditions,
        f"{critical_item}_misses": missed,
    }


def write_gate(run_dir: str, baseline: str, candidate: str, critical_item: str = "acceptable_product") -> dict:
    rows = read_rows(run_dir)
    result = build_gate(rows, baseline, candidate, critical_item)
    path = os.path.join(run_dir, f"gate_{candidate}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, sort_keys=True)
        f.write("\n")
    return result


def _cost_per_site(rows: list[dict], variant: str) -> float | None:
    selected = [r for r in rows if r.get("variant") == variant]
    if not selected:
        raise ValueError(f"variant not found: {variant}")
    costs = [r.get("cost_usd") for r in selected]
    if any(c is None for c in costs):
        return None
    return sum(float(c) for c in costs) / len(selected)


def build_roi(rows: list[dict], baseline: str, candidate: str, volumes: list[int], price_eur: float,
              approved_stores: int | None = None, daily_change_rate: float | None = None,
              usd_per_eur: float | None = None) -> dict:
    b_cost = _cost_per_site(rows, baseline)
    c_cost = _cost_per_site(rows, candidate)
    savings = b_cost - c_cost if b_cost is not None and c_cost is not None else None
    price_usd = price_eur * usd_per_eur if usd_per_eur is not None else None
    result = {
        "baseline": baseline,
        "candidate": candidate,
        "measured": {
            "baseline_cost_per_site_usd": b_cost,
            "candidate_cost_per_site_usd": c_cost,
            "savings_per_site_usd": savings,
        },
        "volume_scenarios": [],
        "offer_price": {
            "price_eur": price_eur,
            "price_label": "scenario",
            "usd_per_eur": usd_per_eur,
            "usd_per_eur_label": "scenario input" if usd_per_eur is not None else "not provided",
        },
        "break_even": {},
        "currency_note": (
            "Break-even is null unless a scenario USD per EUR rate is supplied. "
            "The benchmark does not invent a foreign exchange rate."
        ),
    }
    for volume in volumes:
        entry = {
            "label": "scenario",
            "stores_per_month": volume,
            "stores_per_month_label": "scenario",
            "baseline_monthly_cost_usd": b_cost * volume if b_cost is not None else None,
            "candidate_monthly_cost_usd": c_cost * volume if c_cost is not None else None,
            "monthly_savings_usd": savings * volume if savings is not None else None,
        }
        result["volume_scenarios"].append(entry)
    unconverted_sites = price_eur / savings if savings is not None and savings > 0 else None
    unconverted_months = {
        str(v): price_eur / (savings * v) if savings is not None and savings > 0 and savings * v else None
        for v in volumes
    }
    if savings is not None and savings > 0 and price_usd is not None:
        result["break_even"] = {
            "sites": price_usd / savings,
            "months_by_volume": {
                str(v): price_usd / (savings * v) if savings * v else None for v in volumes
            },
            "basis": "price converted with the supplied scenario USD per EUR rate",
            "sites_unconverted_numeric": unconverted_sites,
            "months_by_volume_unconverted_numeric": unconverted_months,
        }
    else:
        result["break_even"] = {
            "sites": None,
            "months_by_volume": {str(v): None for v in volumes},
            "basis": "converted break-even is unavailable because savings are unknown or not positive, or no scenario FX rate was supplied",
            "sites_unconverted_numeric": unconverted_sites,
            "months_by_volume_unconverted_numeric": unconverted_months,
            "unconverted_numeric_warning": "these numbers compare EUR and USD without conversion and are not financial figures",
        }
    if approved_stores is not None and daily_change_rate is not None:
        days = 30
        full_reviews = approved_stores * days
        changed_reviews = approved_stores * daily_change_rate * days
        full_cost = b_cost * full_reviews if b_cost is not None else None
        monitor_cost = c_cost * changed_reviews if c_cost is not None else None
        result["monitoring_scenario"] = {
            "label": "scenario",
            "approved_stores": approved_stores,
            "approved_stores_label": "scenario",
            "daily_change_rate": daily_change_rate,
            "daily_change_rate_label": "scenario fraction, for example 0.02 means 2 percent",
            "days_per_month": days,
            "days_per_month_label": "scenario",
            "full_rereview": {
                "variant": baseline,
                "reviews_per_month": full_reviews,
                "monthly_cost_usd": full_cost,
            },
            "monitor_triggered_rereview": {
                "variant": candidate,
                "reviews_per_month": changed_reviews,
                "monthly_cost_usd": monitor_cost,
                "keenable_monitor_cost_usd": None,
                "keenable_monitor_cost_note": "monitor requests are counted but not priced in this benchmark",
            },
            "monthly_savings_usd": full_cost - monitor_cost if full_cost is not None and monitor_cost is not None else None,
        }
    return result


def write_roi(run_dir: str, baseline: str, candidate: str, volumes: list[int], price_eur: float,
              approved_stores: int | None = None, daily_change_rate: float | None = None,
              usd_per_eur: float | None = None) -> dict:
    rows = read_rows(run_dir)
    result = build_roi(rows, baseline, candidate, volumes, price_eur, approved_stores, daily_change_rate, usd_per_eur)
    with open(os.path.join(run_dir, "roi.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, sort_keys=True)
        f.write("\n")
    return result
