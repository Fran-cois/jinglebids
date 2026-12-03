"""Keenable REST client (standard library only).

Request and response shapes from the saved Keenable docs (llms.txt, monitors.md, read 3 Dec 2026).
The key is read from KEENABLE_API_KEY and sent in the X-API-Key header; it is never logged.
"""
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://api.keenable.ai"
MAX_RPS = 10
FETCH_BATCH = 20

_lock = threading.Lock()
_last = [0.0]
CALLS = {"fetch": 0, "search": 0, "monitors": 0}


class KeenableError(Exception):
    def __init__(self, status, message):
        super().__init__(f"HTTP {status}: {message}")
        self.status = status


def _throttle():
    with _lock:
        wait = _last[0] + 1.0 / MAX_RPS - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.monotonic()


def _http(method, url, headers, body):
    """Send one request; return (status, headers, parsed_json). Tests replace this."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            raw = resp.read().decode()
            return resp.status, dict(resp.headers), (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            parsed = {"message": raw[:300]}
        return e.code, dict(e.headers or {}), parsed


def request(method, path, body=None, params=None, extra_headers=None, kind="monitors", retries=5):
    key = os.environ.get("KEENABLE_API_KEY")
    if not key:
        raise KeenableError(401, "KEENABLE_API_KEY is not set")
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    headers = {"X-API-Key": key, "Content-Type": "application/json", **(extra_headers or {})}
    for attempt in range(retries + 1):
        _throttle()
        CALLS[kind] = CALLS.get(kind, 0) + 1
        status, hdrs, data = _http(method, url, headers, body)
        if status == 429 and attempt < retries:
            ra = {k.lower(): v for k, v in hdrs.items()}.get("retry-after")
            try:
                wait = float(ra) if ra else 2 ** attempt
            except ValueError:
                wait = 2 ** attempt
            time.sleep(min(wait, 60))
            continue
        if status >= 500 and attempt < 2:
            time.sleep(2 ** attempt)
            continue
        if status >= 400:
            err = data.get("error", data) if isinstance(data, dict) else {}
            msg = err.get("code", "") + " " + str(err.get("message", "")) if isinstance(err, dict) else str(err)
            raise KeenableError(status, msg.strip()[:300])
        return data
    raise KeenableError(429, "rate limited after retries")


def _err_text(err):
    if isinstance(err, dict):
        return f"{err.get('code', '')} {err.get('message', '')}".strip() or "error"
    return str(err)


def fetch(urls, max_age_hours=None):
    """Fetch pages as Markdown. Returns [{url, content, error}] in input order."""
    out = []
    for i in range(0, len(urls), FETCH_BATCH):
        batch = list(urls[i:i + FETCH_BATCH])
        body = {"urls": batch}
        if max_age_hours is not None:
            body["retrieval"] = {"max_age_hours": max_age_hours}
        try:
            data = request("POST", "/v1/fetch", body, kind="fetch")
        except KeenableError as e:
            out += [{"url": u, "content": "", "error": str(e)} for u in batch]
            continue
        by_url = {}
        for r in data.get("results", []):
            by_url.setdefault(r.get("url"), r)
        results = data.get("results", [])
        for j, u in enumerate(batch):
            r = by_url.get(u) or (results[j] if j < len(results) else None)
            if r is None:
                out.append({"url": u, "content": "", "error": "missing from response"})
            elif r.get("error"):
                out.append({"url": u, "content": "", "error": _err_text(r["error"])})
            else:
                out.append({"url": u, "content": r.get("content") or "", "error": ""})
    return out


def search(query, max_results=10):
    data = request("POST", "/v1/search", {"query": query, "max_results": max_results}, kind="search")
    return [{"title": r.get("title", ""), "url": r.get("url", ""), "excerpt": r.get("snippet", "")}
            for r in data.get("results", [])]
