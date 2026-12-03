"""Minimal Keenable REST client (standard library). The key is read from KEENABLE_API_KEY, never logged."""
import json
import os
import urllib.error
import urllib.request

BASE = "https://api.keenable.ai/v1"


def _post(path, body, timeout=60):
    key = os.environ.get("KEENABLE_API_KEY")
    headers = {"Content-Type": "application/json", "X-Keenable-Title": "santa-claude-forge"}
    if key:
        headers["X-API-Key"] = key
    else:
        path += "/public"
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return {"error": f"HTTP {e.code}"}
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        return {"error": type(e).__name__}


def _cost(item):
    c = ((item or {}).get("usage") or {}).get("cost") or {}
    return float(c["amount"]) if isinstance(c.get("amount"), (int, float)) else None


def search(query, max_results=8, site=None):
    """Return {"results": [{title, url, snippet}], "cost_usd": float, "error": str}."""
    body = {"query": query, "max_results": max(1, min(int(max_results), 20)), "snippet_max_length": 400}
    if site:
        body["site"] = site
    d = _post("/search", body)
    res = [{"title": r.get("title", ""), "url": r.get("url", ""), "snippet": (r.get("snippet") or "")[:400]}
           for r in d.get("results", [])]
    return {"results": res, "cost_usd": _cost(d), "error": d.get("error", "")}


def fetch(url, max_chars=8000, prompt=None):
    """Return {"url", "content", "cost_usd", "error"} for one page."""
    body = {"urls": [url], "content": {"max_chars": max(500, min(int(max_chars), 20000))}}
    if prompt:
        body["content"]["prompt"] = prompt
    d = _post("/fetch", body)
    r = (d.get("results") or [{}])[0]
    content = r.get("content") or r.get("markdown") or ""
    return {"url": r.get("url", url), "content": content, "cost_usd": _cost(r),
            "error": d.get("error", "") or r.get("error", "") or ("" if content else "empty")}
