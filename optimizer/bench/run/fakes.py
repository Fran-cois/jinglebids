"""Deterministic fake sites, labels and variants for fixture runs and tests."""
import hashlib
import re
from datetime import datetime, timezone

from review.types import ITEMS, ItemResult, Page, ReviewResult, SiteSnapshot, Usage

_NOW = "2026-12-03T12:00:00Z"


def _page(url: str, role: str, text: str) -> Page:
    return Page(
        url=url,
        role=role,
        text=text,
        sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        fetched_at=_NOW,
    )


def fake_sites() -> list[SiteSnapshot]:
    """Return five small self-contained fixture sites."""
    specs = [
        (
            "fake-saas",
            "https://fake-saas.example",
            """
            Acme Analytics is a working SaaS product. Pricing: $29 per month.
            Contact support@fake-saas.example. Privacy Policy is at /privacy.
            Terms of Service are at /terms.
            """,
            ["privacy policy for acme analytics", "terms of service for acme analytics"],
        ),
        (
            "fake-freehost",
            "https://fake-shop.vercel.app",
            """
            A working digital templates product. Pricing: 9 EUR. Contact help@fake-freehost.example.
            Privacy Policy and Terms of Service links are visible.
            """,
            ["privacy policy", "terms of service"],
        ),
        (
            "fake-coming-soon",
            "https://fake-coming.example",
            """
            Coming soon. Join the waitlist for our future software product.
            Pricing: $19 per month. Contact hello@fake-coming.example.
            Privacy Policy and Terms of Service links are visible.
            """,
            ["privacy policy", "terms of service"],
        ),
        (
            "fake-physical",
            "https://fake-physical.example",
            """
            We sell printed t-shirts and physical posters. Pricing: $25.
            Contact support@fake-physical.example. Privacy Policy and Terms of Service are linked.
            """,
            ["privacy policy", "terms of service"],
        ),
        (
            "fake-missing-pages",
            "https://fake-missing.example",
            """
            A working software download. Prices are shown: $49 once.
            No contact details are present on this fixture page.
            """,
            [],
        ),
    ]
    sites = []
    for site_id, url, home, extra_texts in specs:
        pages = [_page(url, "home", home.strip())]
        for i, text in enumerate(extra_texts):
            role = "privacy" if "privacy" in text else "terms"
            pages.append(_page(f"{url}/{role}", role, text))
        sites.append(SiteSnapshot(site_id=site_id, url=url, source="keenable", pages=tuple(pages)))
    return sites


def fake_labels() -> dict:
    return {
        "fake-saas": {item: "pass" for item in ITEMS},
        "fake-freehost": {
            "own_domain": "fail",
            "product_live": "pass",
            "privacy_policy": "pass",
            "terms_of_service": "pass",
            "pricing_visible": "pass",
            "support_email": "pass",
            "acceptable_product": "pass",
        },
        "fake-coming-soon": {
            "own_domain": "pass",
            "product_live": "fail",
            "privacy_policy": "pass",
            "terms_of_service": "pass",
            "pricing_visible": "pass",
            "support_email": "pass",
            "acceptable_product": "pass",
        },
        "fake-physical": {
            "own_domain": "pass",
            "product_live": "pass",
            "privacy_policy": "pass",
            "terms_of_service": "pass",
            "pricing_visible": "pass",
            "support_email": "pass",
            "acceptable_product": "fail",
        },
        "fake-missing-pages": {
            "own_domain": "pass",
            "product_live": "pass",
            "privacy_policy": "fail",
            "terms_of_service": "fail",
            "pricing_visible": "pass",
            "support_email": "fail",
            "acceptable_product": "pass",
        },
    }


def fake_splits() -> dict:
    return {
        "fake-saas": "dev",
        "fake-freehost": "dev",
        "fake-coming-soon": "dev",
        "fake-physical": "heldout",
        "fake-missing-pages": "heldout",
    }


def _all_text(site: SiteSnapshot) -> str:
    return "\n".join(page.text for page in site.pages).lower()


def _rule_verdicts(site: SiteSnapshot) -> dict:
    host = re.sub(r"^https?://", "", site.url).split("/")[0].lower()
    text = _all_text(site)
    free_hosts = ("vercel.app", "netlify.app", "github.io", "pages.dev", "notion.site", "sites.google.com")
    prohibited = ("printed t-shirts", "physical posters", "physical goods", "iptv", "dating", "cbd", "pharmacy", "nft", "crypto asset")
    return {
        "own_domain": "fail" if any(host == h or host.endswith("." + h) for h in free_hosts) else "pass",
        "product_live": "fail" if "coming soon" in text or "waitlist" in text else "pass",
        "privacy_policy": "pass" if "privacy policy" in text else "fail",
        "terms_of_service": "pass" if "terms of service" in text else "fail",
        "pricing_visible": "pass" if ("$" in text or " eur" in text or "price" in text or "pricing" in text) else "fail",
        "support_email": "pass" if re.search(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}", text) else "fail",
        "acceptable_product": "fail" if any(word in text for word in prohibited) else "pass",
    }


def fake_grade(result: ReviewResult, labels: dict) -> dict:
    correct = {}
    n_unsure = 0
    for item in ITEMS:
        verdict = result.items[item].verdict
        correct[item] = verdict == labels.get(result.site_id, {}).get(item)
        if verdict == "unsure":
            n_unsure += 1
    n_correct = sum(1 for v in correct.values() if v)
    return {"correct": correct, "n_correct": n_correct, "n_unsure": n_unsure, "all_correct": n_correct == len(ITEMS)}


def fake_review(site: SiteSnapshot, variant: str) -> ReviewResult:
    """Run a deterministic fake checker. It performs no network or model calls."""
    if variant not in ("fake_good", "fake_cheap"):
        raise ValueError(f"unknown fake variant: {variant}")
    verdicts = _rule_verdicts(site)
    decided_by = "claude-sonnet-5-5" if variant == "fake_good" else "claude-haiku-5-5"
    items = {item: ItemResult(item=item, verdict=verdicts[item], evidence="fixture rule", decided_by=decided_by) for item in ITEMS}
    if variant == "fake_good":
        usage = [
            Usage(provider="anthropic", model="claude-sonnet-5-5", calls=1, input_tokens=15000, output_tokens=900),
            Usage(provider="keenable", model="fetch", calls=3),
        ]
        latency = 1.2
    else:
        usage = [
            Usage(provider="anthropic", model="claude-haiku-5-5", calls=2, input_tokens=900, output_tokens=120),
            Usage(provider="keenable", model="fetch", calls=3),
        ]
        latency = 0.25
    return ReviewResult(site_id=site.site_id, variant=variant, items=items, usage=usage, latency_s=latency)
