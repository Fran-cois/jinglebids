"""Read and write snapshot folders: <root>/<site_id>/<source>/pages.json plus one text file per page.

The reader also accepts a bare list of pages and the field names `text`, `text_file`, `file` or
`path`, so it can read Task 1 snapshots if their field names differ slightly.
"""
import hashlib
import json
import os
from datetime import datetime, timezone

from review.types import Page, SiteSnapshot


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_snapshot(root, site_id, source="keenable"):
    folder = os.path.join(root, site_id, source)
    with open(os.path.join(folder, "pages.json"), encoding="utf-8") as f:
        data = json.load(f)
    meta = data if isinstance(data, dict) else {}
    rows = meta.get("pages", data if isinstance(data, list) else [])
    errors = meta.get("fetch_errors", [])
    ef = os.path.join(folder, "fetch_errors.json")
    if not errors and os.path.exists(ef):
        with open(ef, encoding="utf-8") as f:
            errors = json.load(f)
    pages = []
    for r in rows:
        text = r.get("text")
        if text is None:
            name = r.get("text_file") or r.get("file") or r.get("path")
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                text = f.read()
        pages.append(Page(url=r["url"], role=r.get("role", "other"), text=text,
                          sha256=r.get("sha256") or sha256(text), fetched_at=r.get("fetched_at", "")))
    url = meta.get("url") or (pages[0].url if pages else "")
    return SiteSnapshot(site_id=site_id, url=url, source=meta.get("source", source),
                        pages=tuple(pages), fetch_errors=tuple(errors))


def write_snapshot(root, snap):
    folder = os.path.join(root, snap.site_id, snap.source)
    os.makedirs(folder, exist_ok=True)
    rows = []
    for i, p in enumerate(snap.pages):
        name = f"page_{i:02d}_{p.role}.{'html' if snap.source == 'raw' else 'md'}"
        with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
            f.write(p.text)
        rows.append({"url": p.url, "role": p.role, "text_file": name, "sha256": p.sha256,
                     "fetched_at": p.fetched_at})
    with open(os.path.join(folder, "pages.json"), "w", encoding="utf-8") as f:
        json.dump({"site_id": snap.site_id, "url": snap.url, "source": snap.source, "pages": rows,
                   "fetch_errors": list(snap.fetch_errors)}, f, indent=2)


def list_sites(root):
    return sorted(d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d)))
