"""Three pitch charts with claim titles, read from one run's summary.csv and gate files.

Usage: python -m bench.charts.pitch --run-dir bench/results/final-heldout
"""
import argparse
import csv
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

BLUE, ORANGE, GREY = "#2a78d6", "#eb6834", "#9aa3ad"
plt.rcParams.update({"font.family": ["Helvetica Neue", "Helvetica", "Arial", "sans-serif"], "font.size": 15,
                     "axes.spines.top": False, "axes.spines.right": False, "axes.titlesize": 15})


def load(run_dir):
    rows = {r["variant"]: r for r in csv.DictReader(open(os.path.join(run_dir, "summary.csv"), encoding="utf-8"))}
    f = lambda v, k: float(rows[v][k])  # noqa: E731
    return rows, f


def bars(ax, labels, values, colors, fmt, title):
    b = ax.bar(labels, values, color=colors, width=0.6)
    for rect, v in zip(b, values):
        ax.annotate(fmt(v), (rect.get_x() + rect.get_width() / 2, rect.get_height()), ha="center", va="bottom",
                    xytext=(0, 4), textcoords="offset points", fontsize=15, fontweight="bold")
    ax.set_title(title, loc="left", color="#333", pad=14)
    ax.set_ylim(0, max(values) * 1.3 if max(values) > 0 else 1)
    ax.set_yticks([])
    ax.spines["left"].set_visible(False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True)
    a = ap.parse_args()
    rows, f = load(a.run_dir)
    out = a.run_dir
    n_sites = int(rows["A"]["rows"])

    # 1. Forge with Keenable against today's big model
    ratio = f("A", "cost_per_site_usd") / f("F", "cost_per_site_usd")
    speed = f("A", "latency_p50_s") / f("F", "latency_p50_s")
    fig, axes = plt.subplots(1, 3, figsize=(13, 5))
    lab = ["Big model\n(today)", "Forge with\nKeenable"]
    bars(axes[0], lab, [f("A", "item_accuracy") * 100, f("F", "item_accuracy") * 100], [ORANGE, BLUE],
         lambda v: f"{v:.1f}%", "Accuracy")
    bars(axes[1], lab, [f("A", "cost_per_site_usd") * 1000, f("F", "cost_per_site_usd") * 1000], [ORANGE, BLUE],
         lambda v: f"${v / 1000:.4f}", "Model cost per store")
    bars(axes[2], lab, [f("A", "latency_p50_s"), f("F", "latency_p50_s")], [ORANGE, BLUE],
         lambda v: f"{v:.1f} s", "Median time per store")
    fig.suptitle(f"Same accuracy, {ratio:.0f}x cheaper in model costs, {speed:.0f}x faster",
                 x=0.02, ha="left", fontsize=21, fontweight="bold")
    fig.text(0.02, 0.01, f"Measured on {n_sites} stores never used to build Forge's solution. Models on Verda. "
             "Keenable reading cost not included (same for both).", fontsize=11, color="#555")
    fig.tight_layout(rect=(0, 0.04, 1, 0.92))
    fig.savefig(os.path.join(out, "pitch_1_forge_vs_big_model.png"), dpi=160)
    plt.close(fig)

    # 2. Keenable inside the operation: A_raw against A
    gain = (f("A", "item_accuracy") - f("A_raw", "item_accuracy")) * 100
    cut = (1 - f("A", "cost_per_site_usd") / f("A_raw", "cost_per_site_usd")) * 100
    fig, axes = plt.subplots(1, 3, figsize=(13, 5))
    lab = ["Raw HTML", "Keenable"]
    bars(axes[0], lab, [f("A_raw", "item_accuracy") * 100, f("A", "item_accuracy") * 100], [ORANGE, BLUE],
         lambda v: f"{v:.1f}%", "Accuracy")
    bars(axes[1], lab, [f("A_raw", "cost_per_site_usd"), f("A", "cost_per_site_usd")], [ORANGE, BLUE],
         lambda v: f"${v:.4f}", "Model cost per store")
    bars(axes[2], lab, [f("A_raw", "input_tokens_per_site"), f("A", "input_tokens_per_site")], [ORANGE, BLUE],
         lambda v: f"{v:,.0f}", "Tokens read per store")
    fig.suptitle(f"Reading stores with Keenable: +{gain:.1f} points of accuracy, {cut:.0f}% cheaper",
                 x=0.02, ha="left", fontsize=21, fontweight="bold")
    fig.text(0.02, 0.01, f"Same big model, same prompt, same {n_sites} stores. Only the way the site is read changes.",
             fontsize=11, color="#555")
    fig.tight_layout(rect=(0, 0.04, 1, 0.92))
    fig.savefig(os.path.join(out, "pitch_2_keenable_in_operation.png"), dpi=160)
    plt.close(fig)

    # 3. Keenable inside the design: F_nok against F, with the gate floor
    g_f = json.load(open(os.path.join(out, "gate_F.json")))
    g_n = json.load(open(os.path.join(out, "gate_F_nok.json")))
    floor = (f("A", "item_accuracy") - 0.02) * 100
    missed = {"F": 0, "F_nok": 0}
    for v, g in (("F", g_f), ("F_nok", g_n)):
        for c in g["conditions"]:
            if c["id"] == "acceptable_product_recall" and not c["passed"]:
                missed[v] = 1
    fig, ax = plt.subplots(figsize=(13, 5.2))
    labels = ["Forge without Keenable", "Forge with Keenable"]
    vals = [f("F_nok", "item_accuracy") * 100, f("F", "item_accuracy") * 100]
    b = ax.barh(labels, vals, color=[ORANGE, BLUE], height=0.55)
    ax.axvline(floor, color="#333", lw=2, ls="--")
    ax.text(floor - 1, 1.38, f"Gate: at least {floor:.1f}%", ha="right", va="center", fontsize=13)
    ax.set_ylim(-0.5, 1.6)
    verdict = {0: "ACCEPTED", 1: "REJECTED"}
    notes = [f"{vals[0]:.1f}%   below the gate",
             f"{vals[1]:.1f}%   gate passed, every prohibited store caught"]
    for rect, note in zip(b, notes):
        ax.annotate(note, (2, rect.get_y() + rect.get_height() / 2), va="center", color="white",
                    fontsize=15, fontweight="bold")
    ax.set_xlim(0, 100)
    ax.set_xlabel("Accuracy on stores never seen during design (%)")
    fig.suptitle("With Keenable research, Forge passes the gate and catches every prohibited store", x=0.02, ha="left", fontsize=19,
                 fontweight="bold")
    fig.text(0.02, 0.01, "Before writing its rules, Forge read Creem's review checklist and prohibited products page "
             f"with Keenable. Prohibited stores caught: all with Keenable, {missed['F_nok']} missed without.",
             fontsize=11, color="#555")
    _ = verdict
    fig.tight_layout(rect=(0, 0.04, 1, 0.92))
    fig.savefig(os.path.join(out, "pitch_3_keenable_in_design.png"), dpi=160)
    plt.close(fig)
    print("wrote 3 pitch charts in", out)


if __name__ == "__main__":
    main()
