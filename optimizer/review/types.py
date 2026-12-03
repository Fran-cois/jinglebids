"""Shared types for the store review benchmark. Integrator-owned: import, never edit."""
from dataclasses import dataclass, field

ITEMS = ("own_domain", "product_live", "privacy_policy", "terms_of_service",
         "pricing_visible", "support_email", "acceptable_product")
VERDICTS = ("pass", "fail", "unsure")
VARIANTS = ("A", "A_raw", "B", "C", "D", "F", "F_nok")
# A_raw differs from A only in how the input pages were fetched (raw HTML, no Keenable).
# F and F_nok are specs written by the generic Forge agent; they see the same Keenable
# snapshots as input and differ only in whether Forge could research with Keenable.
SOURCE_FOR = {"A": "keenable", "A_raw": "raw", "B": "keenable", "C": "keenable",
              "D": "keenable", "F": "keenable", "F_nok": "keenable"}


@dataclass(frozen=True)
class Page:
    url: str
    role: str          # home, pricing, privacy, terms, contact or other
    text: str          # Markdown from Keenable, or raw HTML
    sha256: str        # of text, UTF-8
    fetched_at: str    # ISO 8601 UTC


@dataclass(frozen=True)
class SiteSnapshot:
    site_id: str
    url: str
    source: str                 # "keenable" or "raw"
    pages: tuple                # tuple of Page
    fetch_errors: tuple = ()    # URLs that failed to load


@dataclass
class ItemResult:
    item: str
    verdict: str                # one of VERDICTS
    evidence: str = ""          # short quote or URL, at most 300 characters
    decided_by: str = ""        # "rule" or a model ID


@dataclass
class Usage:
    provider: str               # "anthropic", "verda" or "keenable"
    model: str                  # model ID, or "fetch" or "search"
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class ReviewResult:
    site_id: str
    variant: str
    items: dict                 # item ID -> ItemResult, all 7 keys present
    usage: list = field(default_factory=list)   # list of Usage
    latency_s: float = 0.0
    error: str = ""
