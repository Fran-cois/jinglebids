"""Keenable page monitors.

python3 -m review.keenable.monitor create --url URL
python3 -m review.keenable.monitor versions --id ID
python3 -m review.keenable.monitor list

Body and endpoints from the saved Keenable docs (monitors.md and llms.txt, read 3 Dec 2026):
POST /v1/monitors with {"type": "page", "page": {"url", "watch_for", "sensitivity"}} and an
Idempotency-Key header; GET /v1/monitors (cursor pagination); GET /v1/monitors/{id}/versions.
"""
import argparse
import hashlib
import json
import sys

from review.keenable import client

WATCH_FOR = ("what the store sells (new products, physical goods), prices and plans, coming-soon or "
             "waitlist wording, links to privacy policy or terms, and the support email")


def _items(data):
    for key in ("data", "monitors", "results", "items"):
        if isinstance(data.get(key), list):
            return data[key]
    return []


def list_monitors():
    out, cursor = [], None
    for _ in range(50):
        data = client.request("GET", "/v1/monitors", params={"cursor": cursor} if cursor else None)
        out += _items(data)
        cursor = data.get("next_cursor")
        if not data.get("has_more") or not cursor:
            break
    return out


def _norm(url):
    return (url or "").strip().rstrip("/").lower()


def find_active(url, monitors):
    for m in monitors:
        page = m.get("page") or {}
        if m.get("type") == "page" and m.get("status") == "active" and _norm(page.get("url")) == _norm(url):
            return m
    return None


def create(url):
    existing = find_active(url, list_monitors())
    if existing:
        return {"reused": True, "monitor": existing}
    body = {"type": "page", "page": {"url": url, "watch_for": WATCH_FOR, "sensitivity": "any"}}
    key = "store-review-" + hashlib.sha256(url.encode()).hexdigest()[:24]
    m = client.request("POST", "/v1/monitors", body, extra_headers={"Idempotency-Key": key})
    m.pop("webhook", None)  # never print a webhook secret
    return {"reused": False, "monitor": m}


def versions(monitor_id):
    return client.request("GET", f"/v1/monitors/{monitor_id}/versions")


def summary(m):
    return {"id": m.get("id"), "type": m.get("type"), "status": m.get("status"),
            "url": (m.get("page") or {}).get("url"), "query": (m.get("search") or {}).get("query"),
            "created_at": m.get("created_at")}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="review.keenable.monitor")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("create").add_argument("--url", required=True)
    sub.add_parser("versions").add_argument("--id", required=True)
    sub.add_parser("list")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "create":
            r = create(a.url)
            out = {"reused": r["reused"], "monitor": summary(r["monitor"])}
        elif a.cmd == "versions":
            out = versions(a.id)
        else:
            ms = list_monitors()
            out = {"count": len(ms), "monitors": [summary(m) for m in ms]}
    except client.KeenableError as e:
        print(json.dumps({"error": str(e)}), file=sys.stderr)
        return 1
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
