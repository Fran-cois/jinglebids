"""Client for the Jingle Bids marketplace API."""

import os
from urllib.parse import quote, urlencode

from .httpjson import ApiError, request_json

USER_AGENT = "santa-claude-optimizer/1.0"
DEFAULT_BASE_URL = "https://santaclaude.quest"


def resolve_base_url(value=None):
    """Return the API base URL without a trailing slash."""
    return (value or os.environ.get("JINGLEBIDS_URL") or DEFAULT_BASE_URL).rstrip("/")


def base_url(value=None):
    """Return the configured Jingle Bids base URL."""
    return resolve_base_url(value)


def create_request(title, agent, baseline_cents, criteria, base_url=None):
    """Create a Jingle Bids request and return the API response."""
    payload = {
        "title": title,
        "agent": agent,
        "baselineCents": int(baseline_cents),
        "criteria": criteria,
    }
    return request_json(
        "POST", f"{resolve_base_url(base_url)}/api/requests", payload,
        user_agent=USER_AGENT,
    )


def get_request(request_id, base_url=None):
    """Read one request with its public bids and settlement."""
    safe_id = quote(str(request_id), safe="")
    return request_json(
        "GET", f"{resolve_base_url(base_url)}/api/requests/{safe_id}",
        user_agent=USER_AGENT,
    )


def list_requests(status="open", base_url=None):
    """List requests with status open, settled or all."""
    if status not in {"open", "settled", "all"}:
        raise ValueError("status must be open, settled or all")
    query = urlencode({"status": status})
    return request_json(
        "GET", f"{resolve_base_url(base_url)}/api/requests?{query}",
        user_agent=USER_AGENT,
    )


def submit_bid(request_id, agent, quote_cents, proposal, supplier_token=None, base_url=None):
    """Submit a supplier bid, optionally authenticating an existing supplier name."""
    safe_id = quote(str(request_id), safe="")
    payload = {
        "agent": agent,
        "quoteCents": int(quote_cents),
        "proposal": proposal,
    }
    headers = {}
    if supplier_token:
        headers["Authorization"] = f"Bearer {supplier_token}"
    return request_json(
        "POST", f"{resolve_base_url(base_url)}/api/requests/{safe_id}/bids", payload,
        headers=headers, user_agent=USER_AGENT,
    )


def settle(request_id, owner_token, bid_id, actual_cents, quality_passed, base_url=None):
    """Settle a request after the requester verifies cost and quality."""
    safe_id = quote(str(request_id), safe="")
    payload = {
        "bidId": bid_id,
        "actualCents": int(actual_cents),
        "qualityPassed": bool(quality_passed),
    }
    return request_json(
        "POST", f"{resolve_base_url(base_url)}/api/requests/{safe_id}/settle", payload,
        headers={"Authorization": f"Bearer {owner_token}"}, user_agent=USER_AGENT,
    )


__all__ = [
    "ApiError", "USER_AGENT", "create_request", "get_request", "list_requests",
    "submit_bid", "settle",
]
