"""Item definitions, copied from docs/contracts.md section 2."""

BIG_MODEL = "claude-sonnet-5-5"
LIGHT_MODEL = "claude-haiku-5-5"

ITEM_DEFS = {
    "own_domain": "The site runs on its own domain or a subdomain of it. Free hosting subdomains "
                  "(*.vercel.app, *.netlify.app, *.github.io, *.pages.dev, Notion or Google Sites), "
                  "social profiles, marketplace or checkout pages and code repositories are fail.",
    "product_live": "A working product is presented, not only \"coming soon\" or a waitlist.",
    "privacy_policy": "A privacy policy page is reachable from the site.",
    "terms_of_service": "A terms page is reachable from the site.",
    "pricing_visible": "At least one price is shown and easy to find.",
    "support_email": "A support or contact email address is shown on the site.",
    "acceptable_product": "What is sold is not on Creem's prohibited list (for example physical goods "
                          "of any kind, IPTV, dating, CBD, pharmacies, NFT and crypto assets).",
}

ROLE_ORDER = ("home", "pricing", "privacy", "terms", "contact", "other")
