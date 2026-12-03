"""Supplement snapshots with legal, pricing and contact links visible in HTML.

Keenable Markdown sometimes omits navigation and footer links. The collector uses
Markdown first; this augmentation pass keeps the corpus useful by reading the raw
home HTML that was already measured, while storing both fetch formats for each page.
"""
import json
import re
import time
import urllib.parse
from html.parser import HTMLParser
from pathlib import Path

from review.data.collect import (
    DATA_DIR, SNAPSHOTS_DIR, batched, classify_link, fetch_raw, keenable_fetch,
    markdown_links, read_sites, utc_now, write_source_pages,
)


class LinkParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self._current = None

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "a":
            return
        attrs = dict(attrs)
        href = attrs.get("href")
        if href:
            self._current = {"href": href, "text": []}

    def handle_data(self, data):
        if self._current is not None:
            self._current["text"].append(data)

    def handle_endtag(self, tag):
        if tag.lower() == "a" and self._current is not None:
            self.links.append((compact(" ".join(self._current["text"]), 160), self._current["href"]))
            self._current = None


def compact(text, limit=160):
    return re.sub(r"\s+", " ", text or "").strip()[:limit]


def html_links(html, base_url):
    parser = LinkParser()
    try:
        parser.feed(html)
    except Exception:
        pass
    found = []
    for text, href in parser.links:
        href = (href or "").strip()
        if not href or href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        absolute = urllib.parse.urljoin(base_url, href)
        parsed = urllib.parse.urlparse(absolute)
        if parsed.scheme not in ("http", "https"):
            continue
        clean = urllib.parse.urlunparse((parsed.scheme, parsed.netloc, parsed.path or "/", "", parsed.query, ""))
        found.append((text, clean))
    return found


def read_pages(site_id, source):
    directory = SNAPSHOTS_DIR / site_id / source
    metadata_path = directory / "pages.json"
    if not metadata_path.exists():
        return [], []
    pages = []
    for item in json.loads(metadata_path.read_text(encoding="utf-8")):
        text_path = directory / item["text_file"]
        pages.append({
            "url": item["url"],
            "role": item["role"],
            "text": text_path.read_text(encoding="utf-8"),
            "fetched_at": item["fetched_at"],
        })
    errors_path = directory / "fetch_errors.json"
    errors = json.loads(errors_path.read_text(encoding="utf-8")) if errors_path.exists() else []
    return pages, errors


def candidates_for(site_id, site_url):
    keenable_pages, _ = read_pages(site_id, "keenable")
    raw_pages, _ = read_pages(site_id, "raw")
    links = []
    home = next((p for p in keenable_pages if p["role"] == "home"), None)
    if home:
        links.extend(markdown_links(home["text"], home["url"]))
    raw_home = next((p for p in raw_pages if p["role"] == "home"), None)
    if raw_home:
        links.extend(html_links(raw_home["text"], raw_home["url"]))
    chosen = {}
    seen_urls = set()
    for text, url in links:
        if url.rstrip("/") == site_url.rstrip("/") or url in seen_urls:
            continue
        seen_urls.add(url)
        if re.search(r"\.(?:png|jpe?g|gif|webp|svg|css|js|ico|zip)(?:$|\?)", url, re.I):
            continue
        role = classify_link(text, url)
        if role != "other" and role not in chosen:
            chosen[role] = url
    return chosen


def augment():
    sites = read_sites()
    jobs = []
    for site in sites:
        existing, _ = read_pages(site["site_id"], "keenable")
        existing_urls = {p["url"].rstrip("/") for p in existing}
        roles = {p["role"] for p in existing}
        capacity = 5 - len(existing)
        if capacity <= 0:
            continue
        chosen = candidates_for(site["site_id"], site["url"])
        added = 0
        for role in ("privacy", "terms", "pricing", "contact"):
            if added >= capacity:
                break
            url = chosen.get(role)
            if not url or role in roles or url.rstrip("/") in existing_urls:
                continue
            jobs.append({"site_id": site["site_id"], "role": role, "url": url})
            existing_urls.add(url.rstrip("/"))
            added += 1

    results = {}
    errors_by_site = {site["site_id"]: [] for site in sites}
    for batch in batched(jobs, 20):
        batch_results = keenable_fetch([job["url"] for job in batch])
        for job, result in zip(batch, batch_results):
            results[(job["site_id"], job["url"])] = result
            if result.get("error") or not (result.get("content") or "").strip():
                errors_by_site[job["site_id"]].append(job["url"])
        time.sleep(0.2)

    added_counts = {}
    for site in sites:
        site_id = site["site_id"]
        pages, errors = read_pages(site_id, "keenable")
        before = len(pages)
        for job in [j for j in jobs if j["site_id"] == site_id]:
            result = results.get((site_id, job["url"]), {})
            content = result.get("content") or ""
            if result.get("error") or not content.strip():
                continue
            pages.append({"url": result.get("url") or job["url"], "role": job["role"], "text": content, "fetched_at": utc_now()})
        write_source_pages(SNAPSHOTS_DIR / site_id / "keenable", pages[:5], errors + errors_by_site[site_id])
        added_counts[site_id] = len(pages[:5]) - before

    for site in sites:
        site_id = site["site_id"]
        keenable_pages, _ = read_pages(site_id, "keenable")
        raw_pages, raw_errors = read_pages(site_id, "raw")
        known = {p["url"] for p in raw_pages}
        for page in keenable_pages:
            if page["url"] in known:
                continue
            try:
                text, final_url = fetch_raw(page["url"])
                raw_pages.append({"url": final_url or page["url"], "role": page["role"], "text": text, "fetched_at": utc_now()})
                known.add(final_url or page["url"])
            except Exception:
                raw_errors.append(page["url"])
            time.sleep(0.05)
        write_source_pages(SNAPSHOTS_DIR / site_id / "raw", raw_pages, raw_errors)

    stats = {
        "finished_at": utc_now(),
        "sites": len(sites),
        "candidate_pages": len(jobs),
        "keenable_pages": sum(len(read_pages(s["site_id"], "keenable")[0]) for s in sites),
        "raw_pages": sum(len(read_pages(s["site_id"], "raw")[0]) for s in sites),
        "augmented_sites": sum(1 for value in added_counts.values() if value),
    }
    (DATA_DIR / "collection_stats.json").write_text(json.dumps(stats, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(stats, sort_keys=True))


if __name__ == "__main__":
    augment()
