"""Client for the Creem TEST API."""

import os
from urllib.parse import urlencode

from .httpjson import ApiError, request_json

USER_AGENT = "santa-claude-optimizer/1.0"
TEST_BASE_URL = "https://test-api.creem.io/v1"


def resolve_base_url(value=None):
    """Return the Creem TEST API base URL without a trailing slash."""
    return (value or os.environ.get("CREEM_API_BASE_URL") or TEST_BASE_URL).rstrip("/")


def base_url(value=None):
    """Return the configured Creem TEST API base URL."""
    return resolve_base_url(value)


def _api_key(api_key=None):
    key = api_key or os.environ.get("CREEM_API_KEY")
    if not key:
        raise ApiError("CREEM_API_KEY is not set")
    return key


def create_checkout(product_id, request_id, metadata, api_key=None, base_url=None):
    """Create a TEST checkout and return its API object with a normalized url key."""
    payload = {
        "product_id": product_id,
        "request_id": request_id,
        "metadata": metadata or {},
    }
    data = request_json(
        "POST", f"{resolve_base_url(base_url)}/checkouts", payload,
        headers={"x-api-key": _api_key(api_key)}, user_agent=USER_AGENT,
    )
    if not isinstance(data, dict) or not data.get("id"):
        raise ApiError("Creem checkout response has no id")
    url = data.get("url") or data.get("checkout_url") or data.get("checkoutUrl")
    if not url:
        raise ApiError("Creem checkout response has no checkout URL")
    result = dict(data)
    result["url"] = url
    return result


def get_checkout(checkout_id, api_key=None, base_url=None):
    """Retrieve one checkout by ID from the Creem TEST API."""
    query = urlencode({"checkout_id": checkout_id})
    data = request_json(
        "GET", f"{resolve_base_url(base_url)}/checkouts?{query}",
        headers={"x-api-key": _api_key(api_key)}, user_agent=USER_AGENT,
    )
    if not isinstance(data, dict) or not data.get("status"):
        raise ApiError("Creem checkout response has no status")
    return data


def checkout_is_paid(checkout):
    """Return true when a checkout object has a completed or paid status."""
    return str(checkout.get("status", "")).lower() in {"completed", "paid"}


def is_paid(checkout_id, api_key=None, base_url=None):
    """Return true when Creem reports the checkout as completed or paid."""
    return checkout_is_paid(get_checkout(checkout_id, api_key=api_key, base_url=base_url))


__all__ = [
    "ApiError", "TEST_BASE_URL", "USER_AGENT", "create_checkout", "get_checkout",
    "checkout_is_paid", "is_paid",
]
