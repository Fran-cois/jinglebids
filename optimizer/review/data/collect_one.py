"""Collect or replace one site snapshot, using the same storage format as collect.py."""
import argparse
import json
import time

from review.data.augment import html_links
from review.data.collect import (
    SNAPSHOTS_DIR, batched, classify_link, fetch_raw, keenable_fetch,
    markdown_links, read_sites, utc_now, write_source_pages,
)


def choose_links(markdown, markdown_base, html, html_base, home_url, limit=4):
    chosen = {}
    seen = {home_url.rstrip("/")}
    for text, url in markdown_links(markdown, markdown_base) + html_links(html, html_base):
        if url.rstrip("/") in seen:
            continue
        seen.add(url.rstrip("/"))
        role = classify_link(text, url)
        if role != "other" and role not in chosen:
            chosen[role] = url
    return [(role, chosen[role]) for role in ("privacy", "terms", "pricing", "contact") if role in chosen][:limit]


def collect_one(site_id):
    row = next((site for site in read_sites() if site["site_id"] == site_id), None)
    if not row:
        raise SystemExit(f"unknown site ID: {site_id}")
    url = row["url"]
    errors = []
    home_result = keenable_fetch([url])[0]
    pages = []
    markdown = home_result.get("content") or ""
    if home_result.get("error") or not markdown.strip():
        errors.append(url)
    else:
        pages.append({"url": home_result.get("url") or url, "role": "home", "text": markdown, "fetched_at": utc_now()})

    raw_home = ""
    raw_home_url = url
    try:
        raw_home, raw_home_url = fetch_raw((pages[0]["url"] if pages else url))
    except Exception:
        pass

    jobs = choose_links(markdown, pages[0]["url"] if pages else url, raw_home, raw_home_url, url) if pages else []
    results = []
    if jobs:
        results = keenable_fetch([job_url for _, job_url in jobs])
    for (role, job_url), result in zip(jobs, results):
        content = result.get("content") or ""
        if result.get("error") or not content.strip():
            errors.append(job_url)
        else:
            pages.append({"url": result.get("url") or job_url, "role": role, "text": content, "fetched_at": utc_now()})
    write_source_pages(SNAPSHOTS_DIR / site_id / "keenable", pages[:5], errors)

    raw_pages = []
    raw_errors = list(errors)
    for page in pages[:5]:
        try:
            text, final_url = fetch_raw(page["url"])
            raw_pages.append({"url": final_url or page["url"], "role": page["role"], "text": text, "fetched_at": utc_now()})
        except Exception:
            raw_errors.append(page["url"])
        time.sleep(0.05)
    write_source_pages(SNAPSHOTS_DIR / site_id / "raw", raw_pages, raw_errors)
    print(json.dumps({"site_id": site_id, "keenable_pages": len(pages[:5]), "raw_pages": len(raw_pages), "errors": len(set(errors))}, sort_keys=True))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("site_id")
    args = parser.parse_args()
    collect_one(args.site_id)


if __name__ == "__main__":
    main()
