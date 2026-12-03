"""Build a small snapshot of one site with live Keenable fetches (and raw HTML for A_raw).

python3 -m review.keenable.build_fixture --site-id ID --url URL --out tests/fixtures/t2_sites
"""
import argparse
import re
import urllib.request
from urllib.parse import urljoin, urlparse

from review.checkers.rules import links
from review.checkers.snapshot_io import now_iso, sha256, write_snapshot
from review.keenable import client
from review.types import Page, SiteSnapshot

ROLE_PATTERNS = (("pricing", r"pricing|/plans"), ("privacy", r"privacy[ -_]?policy|/privacy/?$|^privacy$"),
                 ("terms", r"terms|conditions|\btos\b"), ("contact", r"contact|support"))


def discover(home_url, text):
    host = urlparse(home_url).hostname
    found = {}
    for label, url in links(text):
        full = urljoin(home_url, url.split("#")[0])
        if urlparse(full).hostname != host or full.rstrip("/") == home_url.rstrip("/"):
            continue
        if re.search(r"\.(png|jpe?g|gif|webp|svg|avif|pdf|css|js)$", urlparse(full).path, re.I):
            continue
        for role, pat in ROLE_PATTERNS:
            if role not in found and (re.search(pat, label, re.I) or re.search(pat, urlparse(full).path, re.I)):
                found[role] = full
    return found


def raw_get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "store-review-bench/0.1"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", errors="replace")


def build(site_id, url, out):
    home = client.fetch([url])[0]
    if home["error"]:
        raise SystemExit(f"home fetch failed: {home['error']}")
    roles = discover(url, home["content"])
    extra = client.fetch(list(roles.values())) if roles else []
    pages, errors = [Page(url, "home", home["content"], sha256(home["content"]), now_iso())], []
    for (role, u), r in zip(roles.items(), extra):
        if r["error"]:
            errors.append(u)
        else:
            pages.append(Page(u, role, r["content"], sha256(r["content"]), now_iso()))
    write_snapshot(out, SiteSnapshot(site_id, url, "keenable", tuple(pages), tuple(errors)))
    raw_pages, raw_errors = [], []
    for p in pages:
        try:
            html = raw_get(p.url)
            raw_pages.append(Page(p.url, p.role, html, sha256(html), now_iso()))
        except Exception:
            raw_errors.append(p.url)
    write_snapshot(out, SiteSnapshot(site_id, url, "raw", tuple(raw_pages), tuple(raw_errors)))
    print(f"{site_id}: keenable pages {[p.role for p in pages]}, errors {errors}; "
          f"raw pages {len(raw_pages)}, raw errors {raw_errors}; keenable calls {client.CALLS}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site-id", required=True)
    ap.add_argument("--url", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    build(a.site_id, a.url, a.out)


if __name__ == "__main__":
    main()
