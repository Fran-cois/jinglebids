"""Variant B: rules only, no model. Answers unsure whenever rules cannot decide."""
import re
from urllib.parse import urlparse

from review.types import ITEMS, ItemResult

# Free hosting, social, marketplace, checkout and code repository hosts. Creem's Account Reviews
# page (https://docs.creem.io/merchant-of-record/account-reviews/account-reviews, read 3 Dec 2026)
# refuses free hosting such as vercel.app and github.io, Notion pages, social profiles and
# marketplace pages; contracts section 2 lists the same categories.
FREE_HOST_SUFFIXES = (
    "vercel.app", "netlify.app", "github.io", "pages.dev", "notion.site", "notion.so",
    "sites.google.com", "herokuapp.com", "web.app", "firebaseapp.com", "glitch.me", "replit.app",
    "repl.co", "onrender.com", "wixsite.com", "carrd.co", "framer.website", "framer.app",
    "webflow.io", "gitbook.io", "surge.sh", "fly.dev", "myshopify.com", "blogspot.com",
    "wordpress.com", "substack.com", "bubbleapps.io", "lovable.app", "bolt.host",
    # social profiles
    "twitter.com", "x.com", "facebook.com", "instagram.com", "linkedin.com", "tiktok.com",
    "youtube.com", "reddit.com", "linktr.ee",
    # marketplace and checkout pages
    "gumroad.com", "etsy.com", "amazon.com", "producthunt.com", "lemonsqueezy.com",
    "buy.stripe.com", "checkout.stripe.com", "creem.io", "paddle.com", "appsumo.com",
    # code repositories
    "github.com", "gitlab.com", "bitbucket.org", "huggingface.co",
)

COMING_SOON = re.compile(r"\b(coming soon|launching soon|join (?:the|our) waitlist|waitlist|"
                         r"waiting list|notify me when|under construction)\b", re.I)
CURRENCY = re.compile(r"(?:[$\u20ac\u00a3]\s?\d[\d,.]*|\d[\d,.]*\s?(?:\u20ac|USD|EUR|GBP)\b|"
                      r"\b(?:USD|EUR|GBP)\s?\d[\d,.]*)", re.I)
EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
EMAIL_SKIP = re.compile(r"\.(?:png|jpe?g|gif|webp|svg|avif)$|@(?:example|sentry|domain)\.", re.I)
MD_LINK = re.compile(r"\[([^\]]{0,120})\]\(([^)\s]+)")
HREF = re.compile(r"<a\b[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.{0,200}?)</a>", re.I | re.S)

LINK_PATTERNS = {
    "privacy_policy": re.compile(r"privacy[ _-]?(?:policy|notice)|/privacy/?$|^\s*privacy\s*$|datenschutz|"
                                r"confidentialit", re.I),
    "terms_of_service": re.compile(r"terms|\btos\b|conditions|/legal/?$|^\s*legal\s*$|agb\b|cgu|cgv", re.I),
    "pricing_visible": re.compile(r"pricing|\bplans?\b|prices?\b", re.I),
}
ROLE_FOR = {"privacy_policy": "privacy", "terms_of_service": "terms", "pricing_visible": "pricing"}

# Physical goods signals: shipping, cart, sizes.
PHYSICAL = {
    "shipping": re.compile(r"\b(free shipping|shipping|delivery within|ships in|ships to)\b", re.I),
    "cart": re.compile(r"\b(add to (?:cart|bag|basket)|shopping (?:cart|bag)|view cart|checkout cart)\b", re.I),
    "sizes": re.compile(r"\b(size guide|select (?:a )?size|sizes?:\s|XS\b.*\bXL\b|S\s*/\s*M\s*/\s*L)", re.I),
}
# Prohibited categories, from Creem's Prohibited Products page
# (https://docs.creem.io/faq/prohibited-products, read 3 Dec 2026).
PROHIBITED = re.compile(r"\b(IPTV|CBD|cannabidiol|dating site|dating app|online pharmacy|pharmac(?:y|ies)|"
                        r"nutraceutical|NFT|crypto(?:currency)? (?:token|coin|presale)|casino|gambling|"
                        r"sportsbook|sweepstakes|lotter(?:y|ies)|vape|vaping|e-?cigarette|tobacco|"
                        r"firearm|ammunition|essay writing service|timeshare|spyware|"
                        r"multi-level marketing|\bMLM\b|counterfeit|replica watches|escort)\b", re.I)


def host_of(url):
    return (urlparse(url if "://" in url else "https://" + url).hostname or "").lower().rstrip(".")


def links(text):
    """(label, url) pairs from Markdown links and HTML anchors."""
    out = [(m.group(1), m.group(2)) for m in MD_LINK.finditer(text)]
    out += [(re.sub(r"<[^>]+>", " ", m.group(2)), m.group(1)) for m in HREF.finditer(text)]
    return out


def snippet(text, m, width=80):
    s = text[max(0, m.start() - width): m.end() + width]
    return re.sub(r"\s+", " ", s).strip()[:300]


def _r(item, verdict, evidence=""):
    return ItemResult(item=item, verdict=verdict, evidence=evidence[:300], decided_by="rule")


def check_own_domain(site):
    host = host_of(site.url)
    if not host or "." not in host:
        return _r("own_domain", "unsure", f"cannot parse host from {site.url}")
    for suf in FREE_HOST_SUFFIXES:
        if host == suf or host.endswith("." + suf):
            return _r("own_domain", "fail", f"host {host} is on {suf}")
    if re.fullmatch(r"[\d.]+", host):
        return _r("own_domain", "fail", f"host {host} is a bare IP address")
    return _r("own_domain", "pass", f"host {host}")


def check_linked_page(site, item):
    role, pat = ROLE_FOR[item], LINK_PATTERNS[item]
    for p in site.pages:
        if p.role == role and p.text.strip():
            if item != "pricing_visible":
                return _r(item, "pass", f"{role} page {p.url}")
    if item == "pricing_visible":
        return None
    for p in site.pages:
        for label, url in links(p.text):
            if re.search(r"\.(png|jpe?g|gif|webp|svg|avif)$", url, re.I):
                continue
            if pat.search(label) or pat.search(url.split("?")[0].split("#")[0]):
                return _r(item, "pass", f"link '{label.strip()[:60]}' to {url} on {p.url}")
    return _r(item, "unsure", f"no {role} page or link found")


def check_pricing(site):
    ordered = sorted(site.pages, key=lambda p: p.role != "pricing")
    for p in ordered:
        m = CURRENCY.search(p.text)
        if m:
            return _r("pricing_visible", "pass", f"{p.url}: {snippet(p.text, m, 50)}")
    has_pricing = [p.url for p in site.pages if p.role == "pricing"]
    return _r("pricing_visible", "unsure",
              f"pricing page {has_pricing[0]} without a price" if has_pricing else "no price found")


def check_email(site):
    for p in site.pages:
        for m in EMAIL.finditer(p.text):
            if not EMAIL_SKIP.search(m.group(0)):
                return _r("support_email", "pass", f"{m.group(0)} on {p.url}")
        for label, url in links(p.text):
            if url.lower().startswith("mailto:") and "@" in url:
                return _r("support_email", "pass", f"{url[7:]} on {p.url}")
    return _r("support_email", "unsure", "no email address found")


def check_live(site):
    home = [p for p in site.pages if p.role == "home"] or list(site.pages[:1])
    for p in home:
        m = COMING_SOON.search(p.text)
        if m:
            return _r("product_live", "fail", f"{p.url}: {snippet(p.text, m)}")
    return _r("product_live", "unsure", "no coming-soon phrase; rules cannot confirm a working product")


def check_acceptable(site):
    for p in site.pages:
        m = PROHIBITED.search(p.text)
        if m:
            return _r("acceptable_product", "fail", f"prohibited keyword on {p.url}: {snippet(p.text, m)}")
    hits = {}
    for p in site.pages:
        for name, pat in PHYSICAL.items():
            m = pat.search(p.text)
            if m and name not in hits:
                hits[name] = f"{p.url}: {snippet(p.text, m, 40)}"
    if len(hits) >= 2:
        return _r("acceptable_product", "fail", "physical goods signals: " + " | ".join(hits.values()))
    return _r("acceptable_product", "unsure", "no strong prohibited or physical-goods signal")


def review_rules(site):
    """Return {item: ItemResult} for all 7 items."""
    if not site.pages:
        out = {i: _r(i, "unsure", "no pages in snapshot") for i in ITEMS}
        out["own_domain"] = check_own_domain(site)
        return out
    return {
        "own_domain": check_own_domain(site),
        "product_live": check_live(site),
        "privacy_policy": check_linked_page(site, "privacy_policy"),
        "terms_of_service": check_linked_page(site, "terms_of_service"),
        "pricing_visible": check_pricing(site),
        "support_email": check_email(site),
        "acceptable_product": check_acceptable(site),
    }
