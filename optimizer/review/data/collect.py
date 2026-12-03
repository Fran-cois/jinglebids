"""Build the frozen snapshot corpus with Keenable and direct HTTP fetches."""
import csv
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent
SNAPSHOTS_DIR = DATA_DIR / "snapshots"
USER_AGENT = "santa-claude-review/1.0"
RAW_CAP = 2 * 1024 * 1024
TIMEOUT = 15
CALL_LOG = DATA_DIR / "keenable_calls.jsonl"


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_sites(path=None):
    path = Path(path) if path else DATA_DIR / "sites.csv"
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _log_call(kind, count, detail=""):
    record = {"at": utc_now(), "kind": kind, "count": count, "detail": detail}
    with CALL_LOG.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")


def keenable_fetch(urls, max_chars=50000):
    if not urls:
        return []
    key = os.environ.get("KEENABLE_API_KEY")
    if not key:
        raise RuntimeError("KEENABLE_API_KEY is not set")
    body = {"urls": list(urls), "content": {"max_chars": max_chars}, "retrieval": {"max_age_hours": 0}}
    request = urllib.request.Request(
        "https://api.keenable.ai/v1/fetch",
        data=json.dumps(body).encode("utf-8"),
        headers={"X-API-Key": key, "Content-Type": "application/json"},
        method="POST",
    )
    _log_call("fetch", 1, f"{len(urls)} urls")
    with urllib.request.urlopen(request, timeout=90) as response:
        payload = json.load(response)
    results = payload.get("results", [])
    if len(results) != len(urls):
        raise RuntimeError(f"Keenable returned {len(results)} results for {len(urls)} URLs")
    return results


def markdown_links(markdown, base_url):
    """Extract Markdown links as (anchor text, absolute URL)."""
    found = []
    pattern = re.compile(r"\[([^\]\n]{0,160})\]\((https?://[^\s)]+|/[^\s)]+|mailto:[^\s)]+)\)")
    for match in pattern.finditer(markdown or ""):
        text, target = match.groups()
        if target.startswith("mailto:"):
            continue
        target = target.split("#", 1)[0].rstrip(".,;")
        absolute = urllib.parse.urljoin(base_url, target)
        found.append((re.sub(r"\s+", " ", text).strip(), absolute))
    return found


def same_site(url, root_url):
    url_host = urllib.parse.urlparse(url).netloc.lower().split(":", 1)[0]
    root_host = urllib.parse.urlparse(root_url).netloc.lower().split(":", 1)[0]
    if url_host == root_host:
        return True
    free_hosts = ("vercel.app", "netlify.app", "github.io", "pages.dev")
    if any(root_host.endswith("." + host) or root_host == host for host in free_hosts):
        return False
    root_parts = root_host.split(".")
    if len(root_parts) >= 2:
        root_domain = ".".join(root_parts[-2:])
        return url_host == root_domain or url_host.endswith("." + root_domain)
    return False


def classify_link(text, url):
    joined = (text + " " + urllib.parse.urlparse(url).path + " " + urllib.parse.urlparse(url).query).lower()
    if re.search(r"privacy|gdpr|data protection", joined):
        return "privacy"
    if re.search(r"terms|conditions|legal|imprint|acceptable.use", joined):
        return "terms"
    if re.search(r"pricing|prices|plans?|billing|cost", joined):
        return "pricing"
    if re.search(r"contact|support|help|sales|demo", joined):
        return "contact"
    return "other"


def discover_page_urls(home_markdown, home_url, limit=4):
    selected = {}
    links = markdown_links(home_markdown, home_url)
    for text, url in links:
        if not same_site(url, home_url):
            continue
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https"):
            continue
        clean = urllib.parse.urlunparse((parsed.scheme, parsed.netloc, parsed.path or "/", "", parsed.query, ""))
        if clean.rstrip("/") == home_url.rstrip("/"):
            continue
        role = classify_link(text, clean)
        if role != "other" and role not in selected:
            selected[role] = clean
    ordered = []
    for role in ("pricing", "privacy", "terms", "contact"):
        if role in selected:
            ordered.append((role, selected[role]))
    return ordered[:limit]


def batched(values, size):
    for index in range(0, len(values), size):
        yield values[index:index + size]


def write_source_pages(site_dir, pages, errors):
    site_dir.mkdir(parents=True, exist_ok=True)
    texts_dir = site_dir / "texts"
    texts_dir.mkdir(exist_ok=True)
    metadata = []
    for index, page in enumerate(pages):
        name = f"{index:02d}_{page['role']}.txt"
        path = texts_dir / name
        path.write_text(page["text"], encoding="utf-8")
        metadata.append({
            "url": page["url"],
            "role": page["role"],
            "sha256": sha256_text(page["text"]),
            "fetched_at": page["fetched_at"],
            "text_file": "texts/" + name,
        })
    (site_dir / "pages.json").write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    error_text = json.dumps(sorted(set(errors)), indent=2) + "\n"
    (site_dir / "fetch_errors.json").write_text(error_text, encoding="utf-8")
    (site_dir / "fetch_errors").write_text(error_text, encoding="utf-8")


def fetch_raw(url):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        raw = response.read(RAW_CAP + 1)
        if len(raw) > RAW_CAP:
            raw = raw[:RAW_CAP]
        content_type = response.headers.get("Content-Type", "")
        match = re.search(r"charset=([^;\s]+)", content_type, re.I)
        encoding = match.group(1) if match else "utf-8"
        try:
            return raw.decode(encoding, errors="replace"), response.geturl()
        except LookupError:
            return raw.decode("utf-8", errors="replace"), response.geturl()


def collect():
    sites = read_sites()
    home_by_input = {}
    errors = {site["site_id"]: [] for site in sites}
    home_inputs = [site["url"] for site in sites]
    for batch in batched(home_inputs, 20):
        results = keenable_fetch(batch)
        for input_url, result in zip(batch, results):
            home_by_input[input_url] = result
        time.sleep(0.2)

    jobs = []
    home_jobs = []
    for site in sites:
        site_id = site["site_id"]
        input_url = site["url"]
        result = home_by_input.get(input_url) or {}
        content = result.get("content") or ""
        if result.get("error") or not content.strip():
            errors[site_id].append(input_url)
            continue
        home_jobs.append((site, input_url, result))
        for role, url in discover_page_urls(content, result.get("url") or input_url):
            jobs.append({"site_id": site_id, "input_url": input_url, "url": url, "role": role})

    sub_results = {}
    for batch in batched(jobs, 20):
        try:
            results = keenable_fetch([job["url"] for job in batch])
        except Exception:
            for job in batch:
                errors[job["site_id"]].append(job["url"])
            raise
        for job, result in zip(batch, results):
            sub_results[(job["site_id"], job["url"])] = (job, result)
        time.sleep(0.2)

    for site, input_url, home_result in home_jobs:
        site_id = site["site_id"]
        pages = [{"url": home_result.get("url") or input_url, "role": "home", "text": home_result.get("content") or "", "fetched_at": utc_now()}]
        for job in jobs:
            if job["site_id"] != site_id:
                continue
            result = sub_results.get((site_id, job["url"]), (job, {}))[1]
            content = result.get("content") or ""
            if result.get("error") or not content.strip():
                errors[site_id].append(job["url"])
                continue
            pages.append({"url": result.get("url") or job["url"], "role": job["role"], "text": content, "fetched_at": utc_now()})
        write_source_pages(SNAPSHOTS_DIR / site_id / "keenable", pages[:5], errors[site_id])

    for site in sites:
        site_id = site["site_id"]
        kdir = SNAPSHOTS_DIR / site_id / "keenable"
        metadata_path = kdir / "pages.json"
        raw_errors = list(errors[site_id])
        raw_pages = []
        if metadata_path.exists():
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            for page in metadata:
                try:
                    text, final_url = fetch_raw(page["url"])
                    raw_pages.append({"url": final_url or page["url"], "role": page["role"], "text": text, "fetched_at": utc_now()})
                except Exception:
                    raw_errors.append(page["url"])
                time.sleep(0.05)
        write_source_pages(SNAPSHOTS_DIR / site_id / "raw", raw_pages, raw_errors)

    stats = {
        "finished_at": utc_now(),
        "sites": len(sites),
        "keenable_pages": sum(len(json.loads((SNAPSHOTS_DIR / s["site_id"] / "keenable" / "pages.json").read_text())) for s in sites if (SNAPSHOTS_DIR / s["site_id"] / "keenable" / "pages.json").exists()),
        "raw_pages": sum(len(json.loads((SNAPSHOTS_DIR / s["site_id"] / "raw" / "pages.json").read_text())) for s in sites if (SNAPSHOTS_DIR / s["site_id"] / "raw" / "pages.json").exists()),
    }
    (DATA_DIR / "collection_stats.json").write_text(json.dumps(stats, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(stats, sort_keys=True))


if __name__ == "__main__":
    collect()
