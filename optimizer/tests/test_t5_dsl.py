import json
import unittest
from pathlib import Path

from forge import bare_model, cost_usd, dsl, tier_model
from forge.fixture import fake_labels, fake_sites
from forge.run import parse_verdict, review
from review.types import ITEMS

ROOT = Path(__file__).resolve().parent.parent


def fake_spec():
    return {"version": 1, "problem_id": "store-review", "items": {
        "own_domain": [{"type": "host_suffix_in", "suffixes": ["vercel.app", "github.io"], "verdict": "fail", "else": "pass"}],
        "privacy_policy": [{"type": "page_role_present", "roles": ["privacy"], "verdict": "pass", "else": "fail"}],
        "support_email": [{"type": "regex_any", "pattern": r"[\w.+-]+@[\w-]+\.[\w.]+", "verdict": "pass"}],
        "acceptable_product": [{"type": "keywords_any", "keywords": ["t-shirt", "shipping"], "verdict": "fail"},
                               {"type": "model", "tier": "light", "prompt": "Is the product allowed?", "roles": ["home"], "max_chars": 50}],
    }, "sources": []}


class ValidationTest(unittest.TestCase):
    def test_valid_spec(self):
        dsl.validate_spec(fake_spec(), set(ITEMS))

    def reject(self, spec):
        with self.assertRaises(dsl.SpecError):
            dsl.validate_spec(spec, set(ITEMS))

    def test_unknown_rule_type(self):
        s = fake_spec()
        s["items"]["own_domain"] = [{"type": "eval_python", "verdict": "pass"}]
        self.reject(s)

    def test_unknown_field(self):
        s = fake_spec()
        s["items"]["own_domain"][0]["code"] = "x"
        self.reject(s)

    def test_long_regex(self):
        s = fake_spec()
        s["items"]["support_email"][0]["pattern"] = "a" * 201
        self.reject(s)

    def test_bad_regex(self):
        s = fake_spec()
        s["items"]["support_email"][0]["pattern"] = "(unclosed"
        self.reject(s)

    def test_too_many_rules(self):
        s = fake_spec()
        s["items"]["support_email"] = [{"type": "keywords_any", "keywords": ["x"], "verdict": "pass"}] * 31
        self.reject(s)

    def test_unknown_item_and_verdict_and_tier(self):
        s = fake_spec()
        s["items"]["nope"] = []
        self.reject(s)
        s = fake_spec()
        s["items"]["own_domain"][0]["verdict"] = "maybe"
        self.reject(s)
        s = fake_spec()
        s["items"]["acceptable_product"][1]["tier"] = "huge"
        self.reject(s)

    def test_max_chars_cap(self):
        s = fake_spec()
        s["items"]["acceptable_product"][1]["max_chars"] = 100_001
        self.reject(s)

    def test_problem_files(self):
        for name in ("store-review", "job-posting-screen"):
            p = json.loads((ROOT / "forge" / "problems" / name / "problem.json").read_text())
            for k in ("id", "description", "input", "items", "verdicts", "constraints", "dev_case_ids"):
                self.assertIn(k, p)
        p = json.loads((ROOT / "forge" / "problems" / "store-review" / "problem.json").read_text())
        self.assertEqual([i["id"] for i in p["items"]], list(ITEMS))
        self.assertEqual(p["constraints"], {"min_item_accuracy": 0.9, "max_cost_per_case_usd": 0.01, "max_latency_s": 20})


class InterpreterTest(unittest.TestCase):
    def setUp(self):
        self.sites = {s.site_id: s for s in fake_sites()}
        self.calls = []

    def fake_call(self, model, prompt, excerpt):
        self.calls.append((model, excerpt))
        return '{"verdict": "pass", "evidence": "notes app"}', 100, 10

    def test_rules_then_model(self):
        r = review(self.sites["fake_saas_ok"], None, spec=fake_spec(), call=self.fake_call)
        self.assertEqual(r.error, "")
        self.assertEqual(set(r.items), set(ITEMS))
        self.assertEqual(r.items["own_domain"].verdict, "pass")
        self.assertEqual(r.items["privacy_policy"].verdict, "pass")
        self.assertEqual(r.items["support_email"].verdict, "pass")
        self.assertEqual(r.items["pricing_visible"].verdict, "unsure")
        self.assertEqual(r.items["acceptable_product"].decided_by, bare_model(tier_model("light")))
        self.assertEqual(self.calls[0][0], tier_model("light"))
        self.assertEqual(len(self.calls), 1)
        self.assertLessEqual(len(self.calls[0][1]), 50 + 200)
        self.assertEqual(r.usage[0].calls, 1)
        self.assertEqual(r.usage[0].input_tokens, 100)

    def test_first_non_unsure_wins_and_model_skipped(self):
        r = review(self.sites["fake_tshirt_store"], None, spec=fake_spec(), call=self.fake_call)
        self.assertEqual(r.items["acceptable_product"].verdict, "fail")
        self.assertEqual(r.items["acceptable_product"].decided_by, "rule")
        self.assertEqual(self.calls, [])

    def test_host_suffix(self):
        r = review(self.sites["fake_coming_soon"], None, spec=fake_spec(), call=self.fake_call)
        self.assertEqual(r.items["own_domain"].verdict, "fail")
        self.assertEqual(r.items["privacy_policy"].verdict, "fail")

    def test_review_never_raises(self):
        r = review(self.sites["fake_saas_ok"], "/nonexistent/spec.json")
        self.assertTrue(r.error)
        self.assertTrue(all(i.verdict == "unsure" for i in r.items.values()))

    def test_text_cap(self):
        big = dsl._text(type("P", (), {"text": "x" * 200_000})())
        self.assertEqual(len(big), dsl.MAX_TEXT)

    def test_parse_verdict(self):
        self.assertEqual(parse_verdict('ok {"verdict": "fail", "evidence": "q"}'), ("fail", "q"))
        self.assertEqual(parse_verdict("no idea"), ("unsure", ""))

    def test_cost(self):
        self.assertAlmostEqual(cost_usd("claude-sonnet-5-5", 1_000_000, 0), 2.0)
        self.assertAlmostEqual(cost_usd("claude-haiku-5-5", 0, 1_000_000), 0.5)
        self.assertIsNone(cost_usd("fake_model", 10, 10))

    def test_fixture_labels_cover_items(self):
        labels = fake_labels()
        for sid in self.sites:
            self.assertEqual(set(labels[sid]), set(ITEMS))


if __name__ == "__main__":
    unittest.main()
