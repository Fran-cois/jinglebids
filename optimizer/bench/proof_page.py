"""Generate a static proof page for one benchmark run."""
import argparse
import csv
import glob
import html
import json
import os
import shlex
import shutil
import sys
from pathlib import Path

CSS_SOURCE = Path(__file__).with_name("proof_assets") / "proof.css"
MISSING = "not measured"


def escape(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def parse_number(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text or text.lower() in {"none", "null", "nan", "unknown"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def fmt_number(value, digits=6) -> str:
    if value is None:
        return MISSING
    number = parse_number(value)
    if number is None:
        return MISSING
    return f"{number:.{digits}g}"


def fmt_percent(value) -> str:
    number = parse_number(value)
    if number is None:
        return MISSING
    return f"{number * 100:.1f}%"


def fmt_money(value) -> str:
    number = parse_number(value)
    if number is None:
        return MISSING
    return f"${number:.6g}"


def fmt_seconds(value) -> str:
    number = parse_number(value)
    if number is None:
        return MISSING
    return f"{number:.3g} s"


def measurement(value, formatted, label="measured") -> str:
    if value is None or formatted == MISSING:
        return f'<span class="missing">not measured</span> <span class="tag unknown">unknown</span>'
    return f'<span class="value">{escape(formatted)}</span> <span class="tag {escape(label)}">{escape(label)}</span>'


def read_json_file(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f), ""
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"{type(exc).__name__}"


def load_inputs(run_dir: str) -> dict:
    data = {"run_dir": run_dir}
    summary_path = os.path.join(run_dir, "summary.csv")
    summaries = []
    summary_error = ""
    if os.path.exists(summary_path):
        try:
            with open(summary_path, encoding="utf-8", newline="") as f:
                summaries = list(csv.DictReader(f))
        except (OSError, csv.Error) as exc:
            summary_error = type(exc).__name__
    data["summaries"] = summaries
    data["summary_present"] = os.path.exists(summary_path) and not summary_error
    data["summary_error"] = summary_error

    gates = []
    for path in sorted(glob.glob(os.path.join(run_dir, "gate_*.json"))):
        value, error = read_json_file(path)
        if isinstance(value, dict):
            value = dict(value)
            value["_file"] = os.path.basename(path)
            if not value.get("candidate"):
                value["candidate"] = os.path.basename(path)[5:-5]
            gates.append(value)
    data["gates"] = gates
    data["gates_present"] = bool(gates)

    roi, roi_error = read_json_file(os.path.join(run_dir, "roi.json"))
    data["roi"] = roi if isinstance(roi, dict) else None
    data["roi_present"] = isinstance(roi, dict)
    data["roi_error"] = roi_error if os.path.exists(os.path.join(run_dir, "roi.json")) else ""

    manifest, manifest_error = read_json_file(os.path.join(run_dir, "manifest.json"))
    data["manifest"] = manifest if isinstance(manifest, dict) else None
    data["manifest_present"] = isinstance(manifest, dict)
    data["manifest_error"] = manifest_error if os.path.exists(os.path.join(run_dir, "manifest.json")) else ""

    rows = []
    rows_present = False
    rows_path = os.path.join(run_dir, "rows.jsonl")
    if os.path.exists(rows_path):
        rows_present = True
        try:
            with open(rows_path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        value = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(value, dict):
                        rows.append(value)
        except OSError:
            rows_present = False
    data["rows"] = rows
    data["rows_present"] = rows_present
    return data


def summary_by_variant(summaries: list[dict]) -> dict:
    return {row.get("variant", ""): row for row in summaries if row.get("variant")}


def row_number(row: dict, key: str):
    return parse_number(row.get(key)) if row else None


def is_fixture(data: dict) -> bool:
    manifest = data.get("manifest") or {}
    if manifest.get("fake") is True:
        return True
    return any(row.get("fixture") is True for row in data.get("rows") or [])


def select_gate(gates: list[dict]):
    if not gates:
        return None
    for gate in gates:
        if gate.get("eligible") is True:
            return gate
    return gates[0]


def reason_for_condition(condition: dict) -> str:
    ident = condition.get("id")
    if ident == "item_accuracy":
        return "Accuracy was below the allowed floor."
    if ident == "acceptable_product_recall":
        return "It missed a prohibited product that the baseline caught."
    if ident == "cost_per_site":
        return "It did not cost less per site than the baseline."
    return "A gate condition failed."


def verdict_details(data: dict, gate: dict) -> list[str]:
    summaries = summary_by_variant(data["summaries"])
    baseline_row = summaries.get(gate.get("baseline"))
    candidate_row = summaries.get(gate.get("candidate"))
    details = []
    base_accuracy = row_number(baseline_row, "item_accuracy")
    cand_accuracy = row_number(candidate_row, "item_accuracy")
    if base_accuracy is not None and cand_accuracy is not None:
        if abs(cand_accuracy - base_accuracy) < 0.000001:
            details.append("same accuracy")
        elif cand_accuracy > base_accuracy:
            details.append("higher accuracy")
        else:
            details.append("lower accuracy inside the gate floor")
    base_cost = row_number(baseline_row, "cost_per_site_usd")
    cand_cost = row_number(candidate_row, "cost_per_site_usd")
    if base_cost is not None and cand_cost is not None:
        if cand_cost < base_cost:
            details.append("lower cost per site")
        elif cand_cost == base_cost:
            details.append("the same cost per site")
        else:
            details.append("higher cost per site")
    return details


def rejection_summary(gate: dict) -> str:
    failed = {condition.get("id") for condition in gate.get("conditions") or [] if condition.get("passed") is False}
    reasons = []
    if "acceptable_product_recall" in failed or gate.get("acceptable_product_misses"):
        reasons.append("it missed a prohibited product")
    if "item_accuracy" in failed:
        reasons.append("accuracy was below the allowed floor")
    if "cost_per_site" in failed:
        reasons.append("it did not cost less per site")
    if not reasons:
        reasons.append("one or more gate conditions failed")
    return " and ".join(reasons)


def render_verdict(data: dict) -> str:
    gates = data["gates"]
    if not gates:
        body = '<p class="verdict-line">Gate not run yet. <span class="tag unknown">unknown</span></p>'
    else:
        gate = select_gate(gates)
        candidate = escape(gate.get("candidate", "unknown candidate"))
        baseline = escape(gate.get("baseline", "unknown baseline"))
        if gate.get("eligible") is True:
            details = verdict_details(data, gate)
            suffix = f", with {' and '.join(details)}" if details else ""
            sentence = f"Passes the gate: {candidate} is eligible against {baseline}{suffix}."
        else:
            sentence = f"Rejected: {candidate} failed the gate against {baseline} because {rejection_summary(gate)}."
        body = f'<p class="verdict-line">{sentence} <span class="tag measured">measured</span></p>'
    return f'''
<section class="panel verdict" aria-labelledby="verdict-title">
  <h2 id="verdict-title">Verdict</h2>
  {body}
</section>'''


def render_savings(data: dict) -> str:
    gate = select_gate(data["gates"])
    roi = data.get("roi")
    pair = gate
    if pair is None and roi and roi.get("baseline") and roi.get("candidate"):
        pair = roi
    parts = []
    if pair is None:
        parts.append('<p>not run yet</p>')
    else:
        baseline = pair.get("baseline")
        candidate = pair.get("candidate")
        measured = {}
        roi_matches = False
        if roi:
            measured = roi.get("measured") or {}
            roi_matches = roi.get("baseline") == baseline and roi.get("candidate") == candidate
        summaries = summary_by_variant(data["summaries"])
        b_cost = parse_number(measured.get("baseline_cost_per_site_usd")) if roi_matches else None
        c_cost = parse_number(measured.get("candidate_cost_per_site_usd")) if roi_matches else None
        savings = parse_number(measured.get("savings_per_site_usd")) if roi_matches else None
        if b_cost is None:
            b_cost = row_number(summaries.get(baseline), "cost_per_site_usd")
        if c_cost is None:
            c_cost = row_number(summaries.get(candidate), "cost_per_site_usd")
        if savings is None and b_cost is not None and c_cost is not None:
            savings = b_cost - c_cost
        share = savings / 2 if savings is not None else None
        source_note = "roi.json" if roi_matches else "summary.csv arithmetic"
        if gate is None and roi_matches:
            note = "Gate not run yet; the split below uses the measured per-site saving in roi.json."
        elif not data["roi_present"]:
            note = "roi.json not run yet; the split below uses measured per-site costs from summary.csv when available."
        elif not roi_matches:
            note = "roi.json does not match the selected gate; the split below uses summary.csv when available."
        else:
            note = "The split below uses the measured per-site saving in roi.json."
        parts.append(f'<p class="note">{escape(note)}</p>')
        parts.append(f'''
<div class="savings-grid">
  <div><span class="label">Baseline cost per site ({escape(baseline)})</span>{measurement(b_cost, fmt_money(b_cost))}</div>
  <div><span class="label">Candidate cost per site ({escape(candidate)})</span>{measurement(c_cost, fmt_money(c_cost))}</div>
  <div><span class="label">Measured saving per site</span>{measurement(savings, fmt_money(savings))}</div>
  <div><span class="label">Requester share per site</span>{measurement(share, fmt_money(share))}</div>
  <div><span class="label">Supplier share per site</span>{measurement(share, fmt_money(share))}</div>
  <div><span class="label">Split source</span><span class="value">{escape(source_note)}</span></div>
</div>''')
    if roi:
        scenarios = roi.get("volume_scenarios") or []
        if scenarios:
            rows = []
            for scenario in scenarios:
                volume = parse_number(scenario.get("stores_per_month"))
                monthly = parse_number(scenario.get("monthly_savings_usd"))
                rows.append(
                    "<tr>"
                    f"<td>{measurement(volume, fmt_number(volume, 8), 'estimated')}</td>"
                    f"<td>{measurement(monthly, fmt_money(monthly), 'estimated')}</td>"
                    "</tr>"
                )
            parts.append(f'''
<h3>Scenario volumes</h3>
<div class="table-scroll"><table>
<thead><tr><th>Stores per month</th><th>Monthly saving</th></tr></thead>
<tbody>{''.join(rows)}</tbody>
</table></div>''')
    elif gate is not None:
        parts.append('<p>ROI scenarios not run yet.</p>')
    return f'''
<section class="panel" aria-labelledby="savings-title">
  <h2 id="savings-title">Savings split</h2>
  {''.join(parts)}
</section>'''


def render_variants(data: dict) -> str:
    if not data["summary_present"]:
        body = "<p>not run yet</p>"
    elif not data["summaries"]:
        body = "<p>No variants present in summary.csv.</p>"
    else:
        rows = []
        for row in data["summaries"]:
            accuracy = row_number(row, "item_accuracy")
            unsure = row_number(row, "unsure_rate")
            cost = row_number(row, "cost_per_site_usd")
            latency = row_number(row, "latency_p95_s")
            calls = row_number(row, "model_calls_per_site")
            rows.append(
                "<tr>"
                f'<th scope="row">{escape(row.get("variant", ""))}</th>'
                f"<td>{measurement(accuracy, fmt_percent(accuracy))}</td>"
                f"<td>{measurement(unsure, fmt_percent(unsure))}</td>"
                f"<td>{measurement(cost, fmt_money(cost))}</td>"
                f"<td>{measurement(latency, fmt_seconds(latency))}</td>"
                f"<td>{measurement(calls, fmt_number(calls))}</td>"
                "</tr>"
            )
        body = f'''
<div class="table-scroll"><table class="variants">
<thead><tr><th>Variant</th><th>Accuracy</th><th>Unsure rate</th><th>Cost per site</th><th>p95 latency</th><th>Model calls per site</th></tr></thead>
<tbody>{''.join(rows)}</tbody>
</table></div>'''
    return f'''
<section class="panel" aria-labelledby="variants-title">
  <h2 id="variants-title">Variant results</h2>
  {body}
</section>'''


def render_rejected(data: dict) -> str:
    if not data["gates"]:
        body = "<p>not run yet</p>"
    else:
        rejected = [gate for gate in data["gates"] if gate.get("eligible") is False]
        if not rejected:
            body = "<p>No rejected candidate in the gate files present.</p>"
        else:
            blocks = []
            for gate in rejected:
                failed = [c for c in gate.get("conditions") or [] if c.get("passed") is False]
                reasons = []
                for condition in failed:
                    reasons.append(f"<li>{escape(reason_for_condition(condition))}</li>")
                if gate.get("acceptable_product_misses") and not any("prohibited product" in r for r in reasons):
                    reasons.append("<li>It missed a prohibited product that the baseline caught.</li>")
                if not reasons:
                    reasons.append("<li>The gate file says the candidate is not eligible, but gives no failed condition.</li>")
                details = []
                for condition in failed:
                    details.append(
                        f'<li><strong>{escape(condition.get("id", "condition"))}:</strong> '
                        f'{escape(condition.get("explanation", "no explanation recorded"))} '
                        '<span class="tag measured">measured</span></li>'
                    )
                detail_html = f'<ul class="evidence-list">{"".join(details)}</ul>' if details else ""
                blocks.append(f'''
<article class="rejection">
  <h3>{escape(gate.get("candidate", "unknown candidate"))} against {escape(gate.get("baseline", "unknown baseline"))}</h3>
  <ul>{''.join(reasons)}</ul>
  {detail_html}
  <p><span class="tag measured">measured</span></p>
</article>''')
            body = "".join(blocks)
    return f'''
<section class="panel" aria-labelledby="rejected-title">
  <h2 id="rejected-title">Rejected candidate</h2>
  {body}
</section>'''


def comparison_block(title: str, without_name: str, with_name: str, summaries: dict) -> str:
    without = summaries.get(without_name)
    withkeenable = summaries.get(with_name)
    if without is None or withkeenable is None:
        return ""
    cells = []
    for label, key, formatter in (
        ("Accuracy", "item_accuracy", fmt_percent),
        ("Cost per site", "cost_per_site_usd", fmt_money),
        ("p95 latency", "latency_p95_s", fmt_seconds),
        ("Failed pages per site", "failed_pages_per_site", fmt_number),
    ):
        wv = row_number(without, key)
        kv = row_number(withkeenable, key)
        delta = None if wv is None or kv is None else kv - wv
        cells.append(
            "<tr>"
            f"<th scope=\"row\">{escape(label)}</th>"
            f"<td>{measurement(wv, formatter(wv))}</td>"
            f"<td>{measurement(kv, formatter(kv))}</td>"
            f"<td>{measurement(delta, formatter(delta) if delta is not None else MISSING)}</td>"
            "</tr>"
        )
    return f'''
<h3>{escape(title)}</h3>
<div class="table-scroll"><table>
<thead><tr><th>Measure</th><th>Without Keenable ({escape(without_name)})</th><th>With Keenable ({escape(with_name)})</th><th>Difference, with minus without</th></tr></thead>
<tbody>{''.join(cells)}</tbody>
</table></div>'''


def render_keenable_comparison(data: dict) -> str:
    summaries = summary_by_variant(data["summaries"])
    blocks = [
        comparison_block("A against A_raw", "A_raw", "A", summaries),
        comparison_block("F_nok against F", "F_nok", "F", summaries),
    ]
    body = "".join(block for block in blocks if block)
    if not body:
        body = "<p>not run yet</p>"
    return f'''
<section class="panel" aria-labelledby="keenable-title">
  <h2 id="keenable-title">Without Keenable / with Keenable</h2>
  {body}
</section>'''


def find_nested(value, keys):
    if isinstance(value, dict):
        for key in keys:
            if key in value and value[key] not in (None, ""):
                return value[key]
        for child in value.values():
            found = find_nested(child, keys)
            if found not in (None, ""):
                return found
    elif isinstance(value, list):
        for child in value:
            found = find_nested(child, keys)
            if found not in (None, ""):
                return found
    return None


def checkout_events(value) -> list[dict]:
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    if isinstance(value, dict):
        for key in ("events", "history", "states"):
            if isinstance(value.get(key), list):
                events = [item for item in value[key] if isinstance(item, dict)]
                if events:
                    return events
        return [value]
    return []


def find_in_events(events: list[dict], keys: tuple, reverse: bool = False):
    ordered = list(reversed(events)) if reverse else events
    for event in ordered:
        found = find_nested(event, keys)
        if found not in (None, ""):
            return found
    return None


def load_checkout(path):
    if not path:
        return {"provided": False}
    value, error = read_json_file(path)
    if not isinstance(value, (dict, list)):
        return {"provided": True, "error": error or "not a JSON object"}
    events = checkout_events(value)
    return {
        "provided": True,
        "state": find_in_events(events, ("state", "status", "offer_state", "checkout_status"), reverse=True),
        "checkout_id": find_in_events(events, ("checkout_id", "id"), reverse=True),
        "created_at": find_in_events(events, ("created_at", "created", "createdAt")),
        "updated_at": find_in_events(events, ("updated_at", "updated", "updatedAt"), reverse=True),
        "paid_at": find_in_events(events, ("paid_at", "completed_at", "paidAt", "completedAt"), reverse=True),
    }


def keenable_counts(data: dict) -> tuple[dict, bool]:
    counts = {"fetch": 0.0, "search": 0.0, "monitor": 0.0, "other": 0.0}
    saw_usage = False
    for row in data.get("rows") or []:
        for usage in row.get("usage") or []:
            if not isinstance(usage, dict) or usage.get("provider") != "keenable":
                continue
            calls = parse_number(usage.get("calls")) or 0.0
            model = str(usage.get("model") or "other")
            key = model if model in ("fetch", "search", "monitor") else "other"
            counts[key] += calls
            saw_usage = True
    if saw_usage or data.get("rows_present"):
        counts["total"] = sum(counts.values())
        return counts, True

    total = 0.0
    saw_total = False
    for row in data.get("summaries") or []:
        value = row_number(row, "keenable_calls")
        if value is not None:
            total += value
            saw_total = True
    if saw_total:
        return {"total": total, "fetch": None, "search": None, "monitor": None, "other": None}, True
    return {"total": None, "fetch": None, "search": None, "monitor": None, "other": None}, False

def render_partner_strip(data: dict, checkout: dict) -> str:
    counts, counted = keenable_counts(data)
    if counted:
        count_cells = []
        total = counts.get("total")
        count_cells.append(f'<div><span class="label">Keenable total calls</span>{measurement(total, fmt_number(total, 8))}</div>')
        for name in ("fetch", "search", "monitor"):
            value = counts.get(name)
            count_cells.append(f'<div><span class="label">Keenable {name} calls</span>{measurement(value, fmt_number(value, 8))}</div>')
        other = counts.get("other")
        if other:
            count_cells.append(f'<div><span class="label">Keenable other calls</span>{measurement(other, fmt_number(other, 8))}</div>')
        keenable_html = f'<div class="partner-grid">{"".join(count_cells)}</div>'
    else:
        keenable_html = "<p>Keenable calls not run yet or not measured.</p>"
    outside = data.get("keenable_outside") or []
    if outside:
        lines = "".join(
            f'<li>{escape(str(e.get("stage", "")))}: {escape(str(e.get("fetch", "unknown")))} fetch requests'
            f'{", " + escape(str(e["pages"])) + " pages" if e.get("pages") else ""} '
            f'<span class="tag measured">measured</span> <small>({escape(str(e.get("source", "")))})</small></li>'
            for e in outside)
        keenable_html += f"<p>Keenable calls made before this run (not counted above):</p><ul>{lines}</ul>"
    if not checkout.get("provided"):
        creem_html = '<p>Creem checkout state not provided. <span class="tag unknown">unknown</span></p>'
    elif checkout.get("error"):
        creem_html = f'<p>Creem checkout state file unreadable: {escape(checkout["error"])}. <span class="tag unknown">unknown</span></p>'
    else:
        pieces = []
        for label, key in (
            ("State", "state"),
            ("Checkout ID", "checkout_id"),
            ("Created", "created_at"),
            ("Updated", "updated_at"),
            ("Paid", "paid_at"),
        ):
            value = checkout.get(key)
            shown = escape(value) if value not in (None, "") else "unknown"
            pieces.append(f'<div><span class="label">{escape(label)}</span><span class="value">{shown}</span></div>')
        creem_html = f'<div class="partner-grid">{"".join(pieces)}</div>'
    return f'''
<section class="panel" aria-labelledby="partners-title">
  <h2 id="partners-title">Partner strip</h2>
  <h3>Keenable</h3>
  {keenable_html}
  <h3>Creem</h3>
  {creem_html}
</section>'''


def variant_arg(manifest: dict) -> str:
    pieces = []
    for entry in manifest.get("variants") or []:
        if isinstance(entry, dict):
            name = str(entry.get("name") or "")
            spec = entry.get("spec_path")
            pieces.append(f"{name}={spec}" if spec else name)
    return ",".join(piece for piece in pieces if piece)


def render_reproduce(data: dict) -> str:
    manifest = data.get("manifest")
    if not manifest:
        body = "<p>not run yet</p>"
    else:
        run_id = manifest.get("run_id") or "unknown"
        split = manifest.get("split") or "unknown"
        reps = manifest.get("reps")
        variants = variant_arg(manifest)
        command = None
        if variants and split != "unknown" and reps is not None and run_id != "unknown":
            argv = [
                "python3", "-m", "bench.run", "run",
                "--variants", variants,
                "--split", str(split),
                "--reps", str(reps),
                "--run-id", str(run_id),
            ]
            if manifest.get("limit") is not None:
                argv.extend(["--limit", str(manifest.get("limit"))])
            if manifest.get("workers") not in (None, 1):
                argv.extend(["--workers", str(manifest.get("workers"))])
            if manifest.get("fake") is True:
                argv.append("--fake")
            command = shlex.join(argv)
        data_hash = manifest.get("data_manifest_sha256") or "unknown"
        rows = [
            f'<div><span class="label">Run ID</span><span class="value">{escape(run_id)}</span></div>',
            f'<div><span class="label">Data manifest hash</span><span class="value hash">{escape(data_hash)}</span></div>',
        ]
        command_html = f'<pre><code>{escape(command)}</code></pre>' if command else '<p>Benchmark command unknown because the manifest is incomplete.</p>'
        body = f'<div class="partner-grid">{"".join(rows)}</div>{command_html}'
    return f'''
<section class="panel" aria-labelledby="reproduce-title">
  <h2 id="reproduce-title">Reproduce</h2>
  {body}
</section>'''


def render_html(data: dict, checkout: dict) -> str:
    title_run = (data.get("manifest") or {}).get("run_id") or os.path.basename(os.path.abspath(data["run_dir"])) or "unknown"
    banner = ''
    if is_fixture(data):
        banner = '<div class="fixture-banner" role="alert">FIXTURE, not a real result</div>'
    sections = [
        render_verdict(data),
        render_savings(data),
        render_variants(data),
        render_rejected(data),
        render_keenable_comparison(data),
        render_partner_strip(data, checkout),
        render_reproduce(data),
    ]
    return f'''<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Proof page {escape(title_run)}</title>
  <link rel="stylesheet" href="proof.css">
</head>
<body>
  <header class="masthead">
    <div class="shell masthead-inner">
      <div>
        <p class="eyebrow">Store Review Optimizer</p>
        <h1>Proof page</h1>
        <p class="lede">One benchmark run, with every number labeled measured, estimated or unknown.</p>
      </div>
    </div>
  </header>
  <main class="shell">
    {banner}
    {''.join(sections)}
  </main>
</body>
</html>
'''


def build_page(run_dir: str, out_dir: str, checkout_state: str | None = None) -> tuple[str, str]:
    data = load_inputs(run_dir)
    checkout = load_checkout(checkout_state)
    outside = os.path.join(run_dir, "keenable_outside_run.json")
    if os.path.exists(outside):
        with open(outside, encoding="utf-8") as fh:
            data["keenable_outside"] = json.load(fh)
    os.makedirs(out_dir, exist_ok=True)
    html_text = render_html(data, checkout)
    index_path = os.path.join(out_dir, "index.html")
    css_path = os.path.join(out_dir, "proof.css")
    with open(index_path, "w", encoding="utf-8") as f:
        f.write(html_text)
    shutil.copyfile(CSS_SOURCE, css_path)
    return index_path, css_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python3 -m bench.proof_page")
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--checkout-state")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        index_path, css_path = build_page(args.run_dir, args.out, args.checkout_state)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"wrote {index_path}")
    print(f"wrote {css_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
