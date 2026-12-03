"""Generate matplotlib charts for a benchmark run directory."""
import argparse
import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from review.types import ITEMS
from bench.run.metrics import read_rows, summarize_rows

BLUE = "#2a78d6"
ORANGE = "#eb6834"
COLORS = [BLUE, ORANGE]


def setup_style():
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Helvetica Neue", "Arial", "DejaVu Sans", "sans-serif"],
        "axes.spines.top": False,
        "axes.spines.right": False,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
    })


def is_fixture(run_dir: str, rows: list[dict]) -> bool:
    manifest_path = os.path.join(run_dir, "manifest.json")
    try:
        with open(manifest_path, encoding="utf-8") as f:
            manifest = json.load(f)
        if manifest.get("fake"):
            return True
        if str(manifest.get("run_id", "")).startswith("fixture-"):
            return True
    except (OSError, json.JSONDecodeError):
        pass
    return any(r.get("fixture") or str(r.get("run_id", "")).startswith("fixture-") for r in rows)


def finish(fig, path: str, fixture: bool):
    if fixture:
        fig.text(0.99, 0.01, "FIXTURE", ha="right", va="bottom", fontsize=10, color=ORANGE, weight="bold")
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def placeholder(title: str, message: str, path: str, fixture: bool):
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.axis("off")
    ax.set_title(title)
    ax.text(0.5, 0.5, message, ha="center", va="center", wrap=True)
    finish(fig, path, fixture)


def bar_values(ax, labels, values, colors=None):
    colors = colors or [COLORS[i % len(COLORS)] for i in range(len(values))]
    ax.bar(range(len(values)), values, color=colors)
    ax.set_xticks(range(len(values)))
    ax.set_xticklabels(labels, rotation=20, ha="right")


def bars_or_unknown(ax, labels, values, colors=None):
    if any(v is None for v in values):
        ax.text(0.5, 0.5, "unknown", ha="center", va="center", transform=ax.transAxes)
        ax.set_xticks([])
        return
    bar_values(ax, labels, values, colors)


def chart_cost_accuracy(summaries, path, fixture):
    fig, ax = plt.subplots(figsize=(7, 4.8))
    plotted = 0
    for i, s in enumerate(summaries):
        cost = s.get("cost_per_site_usd")
        acc = s.get("item_accuracy")
        if cost is None or acc is None:
            continue
        ax.scatter(cost, acc, s=70, color=COLORS[i % len(COLORS)])
        ax.annotate(s.get("variant", ""), (cost, acc), xytext=(5, 5), textcoords="offset points")
        plotted += 1
    if not plotted:
        plt.close(fig)
        placeholder("Cost and accuracy by variant", "No priced rows are available.", path, fixture)
        return
    ax.set_title("Cost and accuracy by variant")
    ax.set_xlabel("Cost per site in USD")
    ax.set_ylabel("Item accuracy")
    ax.set_ylim(0, 1.05)
    ax.grid(axis="y", alpha=0.25)
    finish(fig, path, fixture)


def _summary_map(summaries):
    return {s.get("variant"): s for s in summaries}


def chart_a_raw(summaries, path, fixture):
    smap = _summary_map(summaries)
    if "A" not in smap or "A_raw" not in smap:
        placeholder("A and A_raw comparison", "Variants A and A_raw are not both present.", path, fixture)
        return
    variants = ["A", "A_raw"]
    panels = [
        ("Tokens per site", [sum(smap[v].get(k) or 0 for k in ("input_tokens_per_site", "output_tokens_per_site")) for v in variants]),
        ("Cost per site in USD", [smap[v].get("cost_per_site_usd") for v in variants]),
        ("Item accuracy", [smap[v].get("item_accuracy") or 0 for v in variants]),
        ("Failed pages per site", [smap[v].get("failed_pages_per_site") or 0 for v in variants]),
    ]
    fig, axes = plt.subplots(2, 2, figsize=(9, 7))
    for ax, (title, values) in zip(axes.flat, panels):
        bars_or_unknown(ax, variants, values, [BLUE, ORANGE])
        ax.set_title(title)
    fig.suptitle("A and A_raw comparison")
    finish(fig, path, fixture)


def chart_accuracy_per_item(summaries, path, fixture):
    if not summaries:
        placeholder("Accuracy per checklist item", "No rows are available.", path, fixture)
        return
    fig, ax = plt.subplots(figsize=(9, 4.8))
    width = min(0.8 / max(1, len(summaries)), 0.25)
    x = list(range(len(ITEMS)))
    for si, s in enumerate(summaries):
        vals = [(s.get("per_item_accuracy") or {}).get(item) or 0 for item in ITEMS]
        offsets = [v + (si - (len(summaries) - 1) / 2.0) * width for v in x]
        ax.bar(offsets, vals, width=width, label=s.get("variant", ""), color=COLORS[si % len(COLORS)])
    ax.set_xticks(x)
    ax.set_xticklabels(ITEMS, rotation=35, ha="right")
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("Accuracy")
    ax.set_title("Accuracy per checklist item")
    ax.legend()
    ax.grid(axis="y", alpha=0.25)
    finish(fig, path, fixture)


def chart_latency(summaries, path, fixture):
    fig, ax = plt.subplots(figsize=(8, 4.8))
    labels = [s.get("variant", "") for s in summaries]
    x = list(range(len(labels)))
    width = 0.34
    p50 = [s.get("latency_p50_s") or 0 for s in summaries]
    p95 = [s.get("latency_p95_s") or 0 for s in summaries]
    ax.bar([v - width / 2 for v in x], p50, width=width, label="p50", color=BLUE)
    ax.bar([v + width / 2 for v in x], p95, width=width, label="p95", color=ORANGE)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=20, ha="right")
    ax.set_ylabel("Latency in seconds")
    ax.set_title("Latency by variant")
    ax.legend()
    ax.grid(axis="y", alpha=0.25)
    finish(fig, path, fixture)


def _load_roi(run_dir):
    try:
        with open(os.path.join(run_dir, "roi.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def chart_monthly_cost(run_dir, path, fixture):
    roi = _load_roi(run_dir)
    scenarios = (roi or {}).get("volume_scenarios") or []
    if not scenarios:
        placeholder("Monthly cost at scenario volumes", "roi.json is missing or has no volume scenarios.", path, fixture)
        return
    labels = [str(s.get("stores_per_month")) for s in scenarios]
    base = [s.get("baseline_monthly_cost_usd") for s in scenarios]
    cand = [s.get("candidate_monthly_cost_usd") for s in scenarios]
    if any(v is None for v in base + cand):
        placeholder("Monthly cost at scenario volumes", "Costs are unknown because a price is missing.", path, fixture)
        return
    fig, ax = plt.subplots(figsize=(8, 4.8))
    x = list(range(len(labels)))
    width = 0.34
    ax.bar([v - width / 2 for v in x], base, width=width, label=roi.get("baseline", "baseline"), color=BLUE)
    ax.bar([v + width / 2 for v in x], cand, width=width, label=roi.get("candidate", "candidate"), color=ORANGE)
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_xlabel("Scenario stores per month")
    ax.set_ylabel("Monthly cost in USD")
    ax.set_title("Monthly cost at scenario volumes")
    ax.legend()
    ax.grid(axis="y", alpha=0.25)
    finish(fig, path, fixture)


def chart_monitoring(run_dir, path, fixture):
    roi = _load_roi(run_dir)
    mon = (roi or {}).get("monitoring_scenario")
    if not mon:
        placeholder("Full and monitor-triggered re-review", "roi.json has no monitoring scenario.", path, fixture)
        return
    full = (mon.get("full_rereview") or {}).get("monthly_cost_usd")
    trig = (mon.get("monitor_triggered_rereview") or {}).get("monthly_cost_usd")
    if full is None or trig is None:
        placeholder("Full and monitor-triggered re-review", "Costs are unknown because a price is missing.", path, fixture)
        return
    fig, ax = plt.subplots(figsize=(6.5, 4.5))
    labels = ["full re-review", "monitor-triggered"]
    bar_values(ax, labels, [full, trig], [BLUE, ORANGE])
    ax.set_ylabel("Monthly cost in USD")
    ax.set_title("Full and monitor-triggered re-review")
    ax.grid(axis="y", alpha=0.25)
    finish(fig, path, fixture)


def chart_forge(summaries, path, fixture):
    smap = _summary_map(summaries)
    if "F" not in smap or "F_nok" not in smap:
        return False
    variants = ["F", "F_nok"]
    panels = [
        ("Cost per site in USD", [smap[v].get("cost_per_site_usd") for v in variants]),
        ("Item accuracy", [smap[v].get("item_accuracy") or 0 for v in variants]),
        ("Latency p50 in seconds", [smap[v].get("latency_p50_s") or 0 for v in variants]),
        ("Model calls per site", [smap[v].get("model_calls_per_site") or 0 for v in variants]),
    ]
    fig, axes = plt.subplots(2, 2, figsize=(9, 7))
    for ax, (title, values) in zip(axes.flat, panels):
        bars_or_unknown(ax, variants, values, [BLUE, ORANGE])
        ax.set_title(title)
    fig.suptitle("F and F_nok comparison")
    finish(fig, path, fixture)
    return True


def generate_charts(run_dir: str) -> list[str]:
    setup_style()
    rows = read_rows(run_dir)
    summaries = summarize_rows(rows)
    fixture = is_fixture(run_dir, rows)
    outputs = [
        ("cost_vs_accuracy.png", lambda p: chart_cost_accuracy(summaries, p, fixture)),
        ("a_vs_a_raw.png", lambda p: chart_a_raw(summaries, p, fixture)),
        ("accuracy_per_item.png", lambda p: chart_accuracy_per_item(summaries, p, fixture)),
        ("latency.png", lambda p: chart_latency(summaries, p, fixture)),
        ("monthly_cost_scenarios.png", lambda p: chart_monthly_cost(run_dir, p, fixture)),
        ("monitoring_comparison.png", lambda p: chart_monitoring(run_dir, p, fixture)),
    ]
    written = []
    for filename, maker in outputs:
        path = os.path.join(run_dir, filename)
        maker(path)
        written.append(path)
    forge_path = os.path.join(run_dir, "f_nok_vs_f.png")
    if chart_forge(summaries, forge_path, fixture):
        written.append(forge_path)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m bench.charts")
    parser.add_argument("--run-dir", required=True)
    args = parser.parse_args(argv)
    try:
        written = generate_charts(args.run_dir)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for path in written:
        print(f"wrote {path}")
    print(f"charts {len(written)}")
    return 0
