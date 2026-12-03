"""Second, independent labeler for the store review test set.

Claude (a model family not used by any benchmarked variant, which run on Verda) reads
each site's Keenable snapshot and proposes a verdict per item, with evidence. We then
compare with the first proposals (review/data/labels.proposed.json):

- items where both labelers agree go into labels.json, marked "two labelers agree";
- items where they disagree go to review/data/labels.disagreements.json for a human.

Usage:
    python3 -m review.data.second_label run        # calls Claude, writes labels.claude.json
    python3 -m review.data.second_label merge      # writes labels.json and the disagreements
    python3 -m review.data.second_label review     # human settles each disagreement in the terminal
"""

import concurrent.futures
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

from review.checkers.items import ITEM_DEFS, ROLE_ORDER
from review.data.loader import load_sites
from review.types import ITEMS

DATA = Path(__file__).resolve().parent
PROPOSED = DATA / "labels.proposed.json"
CLAUDE = DATA / "labels.claude.json"
LABELS = DATA / "labels.json"
DISAGREE = DATA / "labels.disagreements.json"
MODEL = os.environ.get("SECOND_LABEL_MODEL", "claude-sonnet-5-5")
CAP = 60_000


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _site_text(site):
    order = {role: i for i, role in enumerate(ROLE_ORDER)}
    parts = []
    for page in sorted(site.pages, key=lambda p: order.get(p.role, len(order))):
        parts.append(f"=== PAGE role={page.role} url={page.url} ===\n{page.text}")
    return "\n\n".join(parts)[:CAP]


def _prompt(site):
    defs = "\n".join(f"- {item}: {ITEM_DEFS[item]}" for item in ITEMS)
    return (
        "You label a test set for Creem's public store review checklist. For the website below, "
        "decide each item as pass or fail. Use only the pages given. Quote short evidence.\n\n"
        f"Site URL: {site.url}\n\nItems:\n{defs}\n\n"
        'Answer with JSON only: {"<item>": {"verdict": "pass"|"fail", "evidence": "<short quote or URL>"}, ...} '
        "with all 7 items.\n\n" + _site_text(site)
    )


def _ask(prompt):
    body = json.dumps({"model": MODEL, "max_tokens": 2000,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, headers={
        "x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01",
        "content-type": "application/json", "user-agent": "santa-claude-labeler/1.0"})
    with urllib.request.urlopen(req, timeout=180) as resp:
        data = json.load(resp)
    text = "".join(block.get("text", "") for block in data.get("content", []))
    match = re.search(r"\{.*\}", text, re.S)
    return json.loads(match.group(0)), data.get("usage", {})


def run():
    sites = load_sites("all")
    out, usage_total = {}, {"input_tokens": 0, "output_tokens": 0}

    def one(site):
        for attempt in range(3):
            try:
                return site.site_id, *_ask(_prompt(site))
            except Exception as exc:  # retry, then record the failure
                err = f"{type(exc).__name__}: {str(exc)[:200]}"
                time.sleep(2 * (attempt + 1))
        return site.site_id, {"_error": err}, {}

    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        for site_id, labels, usage in pool.map(one, sites):
            out[site_id] = labels
            for k in usage_total:
                usage_total[k] += int(usage.get(k, 0) or 0)
            print(site_id, "ok" if "_error" not in labels else labels["_error"])
    out["_meta"] = {"model": MODEL, "labeled_at": _now(), "usage": usage_total}
    CLAUDE.write_text(json.dumps(out, indent=2, sort_keys=True))
    print("wrote", CLAUDE, "usage", usage_total)


def merge():
    first = json.loads(PROPOSED.read_text())
    second = json.loads(CLAUDE.read_text())
    labels, disagreements, agree, total = {}, [], 0, 0
    for site_id, items in first.items():
        if site_id.startswith("_"):
            continue
        labels[site_id] = {}
        for item in ITEMS:
            a = items.get(item, {}).get("verdict")
            b = second.get(site_id, {}).get(item, {}).get("verdict")
            total += 1
            if a in ("pass", "fail") and a == b:
                labels[site_id][item] = a
                agree += 1
            else:
                disagreements.append({"site_id": site_id, "item": item, "first": a, "second": b,
                                      "first_evidence": items.get(item, {}).get("quote", ""),
                                      "first_url": items.get(item, {}).get("evidence_url", ""),
                                      "second_evidence": second.get(site_id, {}).get(item, {}).get("evidence", "")})
    labels["_meta"] = {"method": "two independent labelers agree (rules plus Devin reading; Claude "
                                 f"{second.get('_meta', {}).get('model', '?')}); disagreements settled by a human",
                       "agreed_items": agree, "total_items": total,
                       "human_settled_items": 0, "built_at": _now()}
    LABELS.write_text(json.dumps(labels, indent=2, sort_keys=True))
    DISAGREE.write_text(json.dumps(disagreements, indent=2))
    print(f"agreed {agree}/{total}; {len(disagreements)} disagreements written to {DISAGREE.name}")


def review():
    labels = json.loads(LABELS.read_text())
    todo = json.loads(DISAGREE.read_text())
    who = input("Your name or initials: ").strip() or "unknown"
    left = [d for d in todo if d["item"] not in labels.get(d["site_id"], {})]
    print(f"{len(left)} disagreements to settle. p = pass, f = fail, s = skip, q = quit.")
    for d in left:
        print(f"\n{d['site_id']} :: {d['item']}  ({ITEM_DEFS[d['item']]})")
        print(f"  labeler 1: {d['first']}  {d['first_url']}  {d['first_evidence'][:200]}")
        print(f"  labeler 2: {d['second']}  {d['second_evidence'][:200]}")
        answer = input("  your verdict [p/f/s/q]: ").strip().lower()
        if answer == "q":
            break
        if answer in ("p", "f"):
            labels.setdefault(d["site_id"], {})[d["item"]] = "pass" if answer == "p" else "fail"
            meta = labels["_meta"]
            meta["human_settled_items"] = meta.get("human_settled_items", 0) + 1
            meta["human"] = who
            meta["human_settled_at"] = _now()
            LABELS.write_text(json.dumps(labels, indent=2, sort_keys=True))
    missing = sum(1 for d in todo if d["item"] not in labels.get(d["site_id"], {}))
    print(f"\nDone for now. {missing} disagreements still open. Then run: python3 -m review.data.freeze")


if __name__ == "__main__":
    {"run": run, "merge": merge, "review": review}[sys.argv[1] if len(sys.argv) > 1 else "run"]()
