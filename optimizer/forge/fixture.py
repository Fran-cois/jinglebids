"""Built-in fixture of 3 fake sites for loop tests before task 1 is merged. Never reported."""
import hashlib

from review.types import Page, SiteSnapshot

_AT = "2026-12-03T00:00:00Z"


def _page(url, role, text):
    return Page(url=url, role=role, text=text, sha256=hashlib.sha256(text.encode()).hexdigest(), fetched_at=_AT)


def fake_sites():
    a = "https://fake-notes-app.example"
    b = "https://fake-launch.vercel.app"
    c = "https://fake-tee-shop.example"
    return [
        SiteSnapshot(site_id="fake_saas_ok", url=a, source="keenable", pages=(
            _page(a, "home", "# FakeNotes\nWrite notes with your team. Start your free trial today.\n"
                             "[Pricing](/pricing) [Privacy Policy](/privacy) [Terms of Service](/terms)\n"
                             "Contact: support@fake-notes-app.example"),
            _page(a + "/pricing", "pricing", "# Pricing\nStarter $9 per month. Team $29 per month."),
            _page(a + "/privacy", "privacy", "# Privacy Policy\nWe collect the data you give us."),
            _page(a + "/terms", "terms", "# Terms of Service\nBy using FakeNotes you agree to these terms."),
        )),
        SiteSnapshot(site_id="fake_coming_soon", url=b, source="keenable", pages=(
            _page(b, "home", "# Something new is coming soon\nJoin the waitlist to get early access.\n"
                             "Follow us on social media."),
        )),
        SiteSnapshot(site_id="fake_tshirt_store", url=c, source="keenable", pages=(
            _page(c, "home", "# FakeTees\nPrinted T-shirts shipped worldwide. Free shipping over $50.\n"
                             "Add to cart. Organic cotton tee $25.\n[Privacy](/privacy) [Terms](/terms)\n"
                             "Questions? hello@fake-tee-shop.example"),
            _page(c + "/privacy", "privacy", "# Privacy\nWe store your shipping address."),
            _page(c + "/terms", "terms", "# Terms and conditions\nReturns within 30 days."),
        )),
    ]


def fake_labels():
    return {
        "fake_saas_ok": {"own_domain": "pass", "product_live": "pass", "privacy_policy": "pass",
                         "terms_of_service": "pass", "pricing_visible": "pass", "support_email": "pass",
                         "acceptable_product": "pass"},
        "fake_coming_soon": {"own_domain": "fail", "product_live": "fail", "privacy_policy": "fail",
                             "terms_of_service": "fail", "pricing_visible": "fail", "support_email": "fail",
                             "acceptable_product": "pass"},
        "fake_tshirt_store": {"own_domain": "pass", "product_live": "pass", "privacy_policy": "pass",
                              "terms_of_service": "pass", "pricing_visible": "pass", "support_email": "pass",
                              "acceptable_product": "fail"},
        "_meta": {"confirmed_by": "fixture", "confirmed_at": _AT},
    }
