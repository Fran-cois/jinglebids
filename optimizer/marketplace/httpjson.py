"""Small JSON HTTP helper used by the marketplace clients."""

import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class ApiError(RuntimeError):
    """An API call failed or returned unusable data."""


def request_json(method, url, payload=None, headers=None, user_agent="santa-claude-optimizer/1.0", timeout=15):
    """Send one JSON HTTP request and return its decoded JSON response."""
    data = None
    request_headers = {"User-Agent": user_agent, "Accept": "application/json"}
    if headers:
        request_headers.update(headers)
    if payload is not None:
        data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        request_headers["Content-Type"] = "application/json"
    request = Request(url, data=data, headers=request_headers, method=method)
    try:
        with urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8")
    except HTTPError as exc:
        detail = ""
        try:
            body = exc.read().decode("utf-8")
            parsed = json.loads(body) if body else {}
            detail = parsed.get("error") or parsed.get("message") or body[:200]
        except (ValueError, UnicodeDecodeError, AttributeError):
            detail = getattr(exc, "reason", None) or "HTTP error"
        raise ApiError(f"{method} {url} failed with HTTP {exc.code}: {detail}") from exc
    except (URLError, OSError) as exc:
        raise ApiError(f"{method} {url} failed: {exc}") from exc
    try:
        return json.loads(body) if body else {}
    except ValueError as exc:
        raise ApiError(f"{method} {url} did not return JSON") from exc
