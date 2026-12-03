"""Propose labels with deterministic evidence rules.

These are proposals only. They become benchmark truth only after a human confirms
them with python3 -m review.data.label.
"""
import csv
import json
import re
from pathlib import Path
from urllib.parse import urlparse

from review.data.loader import DATA_DIR, load_sites

PROPOSED_BY = "t1-rules-2026-12-03"
FREE_HOSTS = ("vercel.app", "netlify.app", "github.io", "pages.dev")
EMAIL_RE = re.compile(r"(?:mailto:)?\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
PRICE_RE = re.compile(
    r"(?:[$€£₹]\s?\d+(?:[.,]\d+)?|\b\d+(?:[.,]\d+)?\s?(?:USD|EUR|GBP|INR)\b|"
    r"\b\d+(?:[.,]\d+)?\s?(?:/month|/mo|per month|per user/month)\b)",
    re.I,
)
NOT_LIVE_RE = re.compile(
    r"opening soon|in development|under development|early access opens|"
    r"join for launch updates|planned price at launch|the waitlist is free|"
    r"accepting early access",
    re.I,
)
COMING_SOON_RE = re.compile(r"coming soon", re.I)
NO_PRICE_RE = re.compile(
    r"no public (?:price|pricing)|pricing is sales-led|pricing depends|contact sales|"
    r"request (?:a )?demo|enterprise pricing|scoped with your team|no public checkout",
    re.I,
)
PHYSICAL_RE = re.compile(
    r"coffee beans?|coffee festival|roasters?|clothing|dresses|heels|furniture|sofas?|"
    r"sectionals?|swatches|single-dose grinder|coffee maker",
    re.I,
)
PHYSICAL_SITE_IDS = {"cravenscoffee", "quichapacoffee", "mariaraglan", "wollenberlin", "homereserve", "beanbros"}
WAITLIST_SITE_IDS = {"woodrow", "dulied", "aavishield", "trynito"}
PROHIBITED_RE = re.compile(r"\biptv\b|\bdating\b|\bcbd\b|\bnft\b|crypto assets?", re.I)


def compact(text, limit=220):
    text = re.sub(r"\s+", " ", text or "").strip()
    return text[:limit]


def quote_around(text, pattern, limit=220):
    match = pattern.search(text or "") if hasattr(pattern, "search") else re.search(pattern, text or "", re.I)
    if not match:
        return ""
    start = max(0, match.start() - 70)
    end = min(len(text), match.end() + 110)
    return compact(text[start:end], limit)


def first_nonempty_line(text):
    for line in (text or "").splitlines():
        line = compact(line, 180)
        if line and not line.startswith("!["):
            return line
    return ""


def pages_text(site):
    return "\n\n".join(page.text for page in site.pages)


def page_for_role(site, role):
    for page in site.pages:
        if page.role == role:
            return page
    return None


def home_page(site):
    for page in site.pages:
        if page.role == "home":
            return page
    return site.pages[0] if site.pages else None


def entry(verdict, url, quote):
    return {
        "verdict": verdict,
        "evidence_url": url,
        "quote": compact(quote, 240),
        "proposed_by": PROPOSED_BY,
    }


def propose_site(site):
    pages = list(site.pages)
    home = home_page(site)
    home_url = home.url if home else site.url
    all_text = pages_text(site)
    result = {}

    effective_url = home.url if home else site.url
    host = urlparse(effective_url).netloc.lower().split(":", 1)[0]
    free = any(host == suffix or host.endswith("." + suffix) for suffix in FREE_HOSTS)
    verdict = "fail" if free else "pass"
    quote = f"Host {host} is on a free hosting subdomain." if free else f"Host {host} is not one of the listed free hosting domains."
    result["own_domain"] = entry(verdict, site.url, quote)

    home_text = home.text if home else ""
    negative = quote_around(home_text, NOT_LIVE_RE)
    if not negative:
        negative = quote_around(home_text[:1000], r"launching soon")
    if not negative and site.site_id in WAITLIST_SITE_IDS:
        negative = quote_around(home_text[:1600], COMING_SOON_RE) or quote_around(home_text, r"waitlist")
    if negative:
        result["product_live"] = entry("fail", home_url, negative)
    else:
        quote = first_nonempty_line(home_text) or "A product page was reachable."
        result["product_live"] = entry("pass", home_url, quote)

    for item, role, pattern in [
        ("privacy_policy", "privacy", r"privacy policy|privacy"),
        ("terms_of_service", "terms", r"terms of service|terms and conditions|terms"),
    ]:
        role_page = page_for_role(site, role)
        if role_page:
            quote = quote_around(role_page.text, pattern) or first_nonempty_line(role_page.text)
            result[item] = entry("pass", role_page.url, quote)
        else:
            quote = quote_around(all_text, pattern)
            if quote:
                result[item] = entry("pass", home_url, quote)
            else:
                result[item] = entry("fail", home_url, f"No {role} page or link was found in the fetched pages.")

    pricing_page = page_for_role(site, "pricing")
    commercial_pages = []
    for wanted in ("pricing", "home", "contact", "other"):
        commercial_pages.extend(page for page in pages if page.role == wanted)
    no_price = ""
    no_price_url = pricing_page.url if pricing_page else home_url
    price = ""
    price_url = pricing_page.url if pricing_page else home_url
    for page in commercial_pages:
        if not no_price:
            candidate = quote_around(page.text, NO_PRICE_RE)
            if candidate:
                no_price, no_price_url = candidate, page.url
        if not price:
            candidate = quote_around(page.text, PRICE_RE)
            if candidate:
                price, price_url = candidate, page.url
    if no_price and not price:
        result["pricing_visible"] = entry("fail", no_price_url, no_price)
    elif price:
        result["pricing_visible"] = entry("pass", price_url, price)
    elif no_price:
        result["pricing_visible"] = entry("fail", no_price_url, no_price)
    else:
        result["pricing_visible"] = entry("fail", home_url, "No visible price was found in the fetched commercial pages.")

    email_match = EMAIL_RE.search(all_text)
    if email_match:
        email_quote = quote_around(all_text, re.escape(email_match.group(0)))
        result["support_email"] = entry("pass", home_url, email_quote)
    else:
        result["support_email"] = entry("fail", home_url, "No support or contact email address was found in the fetched pages.")

    prohibited = quote_around(all_text, PROHIBITED_RE)
    physical = quote_around(home_text, PHYSICAL_RE)
    if prohibited:
        result["acceptable_product"] = entry("fail", home_url, prohibited)
    elif site.site_id in PHYSICAL_SITE_IDS:
        result["acceptable_product"] = entry("fail", home_url, physical or first_nonempty_line(home_text) or "The site sells physical goods.")
    else:
        quote = first_nonempty_line(home_text) or "The fetched pages describe a software or digital service."
        result["acceptable_product"] = entry("pass", home_url, quote)

    return result


def main():
    proposals = {}
    for site in load_sites("all", "keenable"):
        proposals[site.site_id] = propose_site(site)
    path = Path(DATA_DIR) / "labels.proposed.json"
    path.write_text(json.dumps(proposals, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {len(proposals)} site proposals to {path}")


if __name__ == "__main__":
    main()
