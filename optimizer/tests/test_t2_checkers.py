import json
import os
import unittest
from unittest import mock

from review.checkers import llm
from review.checkers.rules import review_rules
from review.checkers.run import EXCERPT_CAP, PAGE_CAP, excerpts, pages_block, review
from review.checkers.snapshot_io import read_snapshot, sha256
from review.types import ITEMS, Page, SiteSnapshot

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures", "t2_sites")


def fake_page(url, role, text):
    return Page(url=url, role=role, text=text, sha256=sha256(text), fetched_at="2026-12-03T00:00:00Z")


def fake_site(url="https://acme-tools.com/", pages=None, source="keenable"):
    return SiteSnapshot(site_id="fake_site", url=url, source=source, pages=tuple(pages or ()))


class FakeCaller:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, model, system, prompt, max_tokens):
        self.calls.append((model, prompt))
        a = self.answers.pop(0) if self.answers else {"verdict": "unsure", "evidence": ""}
        return json.dumps(a), 100, 10


SAAS_HOME = ("# Acme Tools\nShip faster. [Pricing](/pricing) [Privacy Policy](/privacy) "
             "[Terms of Service](/terms). Contact support@acme-tools.com. Pro plan $19 per month.")


class TestRules(unittest.TestCase):
    def test_saas_passes(self):
        r = review_rules(fake_site(pages=[fake_page("https://acme-tools.com/", "home", SAAS_HOME)]))
        for i in ("own_domain", "privacy_policy", "terms_of_service", "pricing_visible", "support_email"):
            self.assertEqual(r[i].verdict, "pass", i)
        self.assertEqual(r["acceptable_product"].verdict, "unsure")
        self.assertEqual(r["product_live"].verdict, "unsure")
        self.assertIn("support@acme-tools.com", r["support_email"].evidence)

    def test_free_host_and_coming_soon(self):
        site = fake_site("https://acme.vercel.app/", [fake_page("https://acme.vercel.app/", "home",
                                                                "Coming soon! Join the waitlist.")])
        r = review_rules(site)
        self.assertEqual(r["own_domain"].verdict, "fail")
        self.assertEqual(r["product_live"].verdict, "fail")
        self.assertEqual(r["support_email"].verdict, "unsure")

    def test_physical_goods_and_prohibited(self):
        shop = fake_page("https://shirts.com/", "home", "Add to cart. Free shipping over $50. Size guide.")
        self.assertEqual(review_rules(fake_site(pages=[shop]))["acceptable_product"].verdict, "fail")
        cbd = fake_page("https://x.com/", "home", "Premium CBD oil subscriptions")
        self.assertEqual(review_rules(fake_site("https://oil.com", [cbd]))["acceptable_product"].verdict, "fail")

    def test_image_email_ignored(self):
        p = fake_page("https://a.com/", "home", "logo@2x.png only")
        self.assertEqual(review_rules(fake_site(pages=[p]))["support_email"].verdict, "unsure")


class TestVariants(unittest.TestCase):
    """Pins the Anthropic path; the Verda defaults are covered in test_t6_models.py."""

    def setUp(self):
        env = mock.patch.dict(os.environ, {"REVIEW_BIG_MODEL": "anthropic:claude-sonnet-5-5",
                                           "REVIEW_LIGHT_MODEL": "anthropic:claude-haiku-5-5"})
        env.start()
        self.addCleanup(env.stop)
        self.site = fake_site(pages=[fake_page("https://acme-tools.com/", "home", SAAS_HOME)])

    def test_a_parses_items_and_usage(self):
        fake_big = FakeCaller([{"items": {i: {"verdict": "pass", "evidence": "x"} for i in ITEMS}}])
        r = review(self.site, "A", callers={"anthropic": fake_big})
        self.assertEqual(r.error, "")
        self.assertTrue(all(r.items[i].verdict == "pass" for i in ITEMS))
        self.assertEqual(r.usage[0].model, "claude-sonnet-5-5")
        self.assertEqual((r.usage[0].calls, r.usage[0].input_tokens), (1, 100))

    def test_a_raw_strips_scripts_and_caps(self):
        html = "<html><script>var secret=1;</script><style>.a{}</style><p>Hello</p>" + "x" * 70000
        site = fake_site(pages=[fake_page("https://a.com/", "home", html)], source="raw")
        block = pages_block(site, raw=True)
        self.assertNotIn("secret", block)
        self.assertIn("Hello", block)
        self.assertLessEqual(len(block), PAGE_CAP)

    def test_b_has_no_usage(self):
        r = review(self.site, "B")
        self.assertEqual(r.usage, [])
        self.assertEqual(set(r.items), set(ITEMS))

    def test_c_escalates_only_unsure(self):
        fake_light = FakeCaller([{"verdict": "pass", "evidence": "live"},
                                 {"verdict": "unsure", "evidence": ""}])
        fake_big = FakeCaller([{"verdict": "pass", "evidence": "software"}])

        def fake_router(model, *a):
            return (fake_light if model == "claude-haiku-5-5" else fake_big)(model, *a)
        r = review(self.site, "C", callers={"anthropic": fake_router})
        self.assertEqual(r.error, "")
        self.assertEqual(len(fake_light.calls), 2)  # product_live and acceptable_product
        self.assertEqual(len(fake_big.calls), 1)
        self.assertEqual(r.items["own_domain"].decided_by, "rule")
        self.assertEqual(r.items["product_live"].decided_by, "claude-haiku-5-5")
        self.assertEqual(r.items["acceptable_product"].decided_by, "claude-sonnet-5-5")
        self.assertEqual({u.model: u.calls for u in r.usage},
                         {"claude-haiku-5-5": 2, "claude-sonnet-5-5": 1})
        for _, prompt in fake_light.calls + fake_big.calls:
            self.assertLessEqual(len(prompt), EXCERPT_CAP + 1000)

    def test_excerpt_cap(self):
        site = fake_site(pages=[fake_page("https://a.com/", "home", "price $5 " * 5000)])
        self.assertLessEqual(len(excerpts(site, "pricing_visible")), EXCERPT_CAP)

    def test_never_raises(self):
        def fake_broken(*a):
            raise llm.ModelError("boom")
        r = review(self.site, "A", callers={"anthropic": fake_broken})
        self.assertIn("boom", r.error)
        self.assertTrue(all(r.items[i].verdict == "unsure" for i in ITEMS))
        r = review(None, "B")
        self.assertTrue(r.error)
        r = review(self.site, "nope")
        self.assertIn("unknown variant", r.error)

    def test_d_reports_verda_error(self):
        def fake_verda(*a):
            raise llm.ModelError("Verda model not enabled")
        r = review(self.site, "D", callers={"verda": fake_verda})
        self.assertIn("Verda model not enabled", r.error)

    def test_bad_model_json(self):
        r = review(self.site, "A", callers={"anthropic": lambda *a: ("no json here", 1, 1)})
        self.assertIn("JSON", r.error)

    def test_parse_json_with_braces_in_strings(self):
        self.assertEqual(llm.parse_json('ok ```json\n{"a": "x}y"}\n```')["a"], "x}y")


class TestFixtures(unittest.TestCase):
    def test_fixtures_load(self):
        for sid in ("plausible", "gazewarp"):
            s = read_snapshot(FIXTURES, sid, "keenable")
            self.assertTrue(s.pages)
            self.assertEqual(s.pages[0].sha256, sha256(s.pages[0].text))
        self.assertEqual(review(read_snapshot(FIXTURES, "gazewarp"), "B").items["own_domain"].verdict, "fail")
        self.assertEqual(review(read_snapshot(FIXTURES, "plausible"), "B").items["own_domain"].verdict, "pass")


if __name__ == "__main__":
    unittest.main()
