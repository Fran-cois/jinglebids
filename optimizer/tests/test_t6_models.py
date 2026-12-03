import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from forge import cost_usd, tier_model
from forge.agent import openai_tools, solve, tool_defs
from review.checkers import llm, models
from review.checkers.run import review
from review.checkers.smoke import load_prices
from review.types import ITEMS, Page, SiteSnapshot

ROOT = Path(__file__).resolve().parent.parent
PROBLEM = ROOT / "forge" / "problems" / "store-review" / "problem.json"
NO_OVERRIDES = {k: "" for k in models.DEFAULTS}

SAAS = ("# Acme\n[Privacy Policy](/privacy) [Terms of Service](/terms). support@acme-tools.com. $19 per month.")
FAKE_SPEC = {"version": 1, "problem_id": "store-review", "items": {
    "acceptable_product": [{"type": "model", "tier": "light", "prompt": "Allowed?", "max_chars": 100}]}}


def fake_site():
    return SiteSnapshot("fake_site", "https://acme-tools.com/", "keenable",
                        (Page("https://acme-tools.com/", "home", SAAS, "x", "t"),))


class TestSetting(unittest.TestCase):
    def test_defaults_are_verda(self):
        with mock.patch.dict(os.environ, NO_OVERRIDES):
            self.assertEqual(models.big(), ("verda", "kimi-k3-1-pro"))
            self.assertEqual(models.light(), ("verda", "deepseek-4-1-flash-1017"))
            self.assertEqual(models.agent(), ("verda", "kimi-k3-1-pro"))
            self.assertEqual(tier_model("light"), "verda:deepseek-4-1-flash-1017")

    def test_overrides_and_parse(self):
        with mock.patch.dict(os.environ, {"REVIEW_BIG_MODEL": "anthropic:claude-sonnet-5-5"}):
            self.assertEqual(models.big(), ("anthropic", "claude-sonnet-5-5"))
        self.assertEqual(models.parse("claude-haiku-5-5"), ("anthropic", "claude-haiku-5-5"))
        self.assertEqual(models.parse("glm-5-4"), ("verda", "glm-5-4"))
        with self.assertRaises(ValueError):
            models.parse("openai:gpt")

    def test_prices(self):
        self.assertAlmostEqual(cost_usd("verda:kimi-k3-1-pro", 1_000_000, 1_000_000), 12.0)
        self.assertAlmostEqual(cost_usd("deepseek-4-1-flash-1017", 1_000_000, 1_000_000), 0.75)
        self.assertIsNone(cost_usd("glm-5-4", 10, 10))
        prices, _ = load_prices()
        self.assertEqual(prices["kimi-k3-1-pro"], (2.0, 10.0))
        self.assertNotIn("glm-5-4", prices)


class TestCheckersOnVerda(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, NO_OVERRIDES)
        env.start()
        self.addCleanup(env.stop)

    def test_a_uses_big_verda(self):
        seen = []

        def fake_verda(model, system, prompt, max_tokens):
            seen.append((model, max_tokens))
            return json.dumps({"items": {i: {"verdict": "pass", "evidence": "x"} for i in ITEMS}}), 100, 10
        r = review(fake_site(), "A", callers={"verda": fake_verda})
        self.assertEqual(r.error, "")
        self.assertEqual(seen[0][0], "kimi-k3-1-pro")
        self.assertGreaterEqual(seen[0][1], 2000)
        self.assertEqual((r.usage[0].provider, r.usage[0].model), ("verda", "kimi-k3-1-pro"))
        self.assertEqual(r.items["own_domain"].decided_by, "kimi-k3-1-pro")

    def test_c_light_then_big_on_verda(self):
        def fake_verda(model, system, prompt, max_tokens):
            v = "unsure" if model == "deepseek-4-1-flash-1017" and "acceptable_product" in prompt else "pass"
            return json.dumps({"verdict": v, "evidence": "x"}), 50, 5
        r = review(fake_site(), "C", callers={"verda": fake_verda})
        self.assertEqual(r.error, "")
        self.assertEqual({u.provider for u in r.usage}, {"verda"})
        self.assertEqual(r.items["acceptable_product"].decided_by, "kimi-k3-1-pro")
        self.assertEqual(r.items["product_live"].decided_by, "deepseek-4-1-flash-1017")

    def test_verda_call_sets_agent_and_token_floor(self):
        sent = {}

        def fake_post(url, headers, body, timeout=120, retries=4):
            sent.update(headers=headers, body=body)
            return {"choices": [{"message": {"content": "ok"}}], "usage": {"prompt_tokens": 3, "completion_tokens": 4}}
        with mock.patch.object(llm, "_post", fake_post), \
                mock.patch.dict(os.environ, {"VERDA_INFERENCE_API_KEY": "fake_key"}):
            self.assertEqual(llm.verda_call("kimi-k3-1-pro", "s", "p", 300), ("ok", 3, 4))
        self.assertIn("User-Agent", sent["headers"])
        self.assertEqual(sent["body"]["max_tokens"], 2000)
        self.assertEqual(sent["body"]["temperature"], 0)


def tc(i, name, args):
    return {"id": f"call{i}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


class FakeChat:
    """Scripted stand-in for the Verda chat endpoint (OpenAI-compatible shape)."""

    def __init__(self, script):
        self.script, self.bodies = list(script), []

    def __call__(self, body):
        self.bodies.append(json.loads(json.dumps(body)))
        calls = self.script.pop(0)
        msg = {"role": "assistant", "content": "", "tool_calls": calls} if calls else {"role": "assistant", "content": "thinking"}
        return {"choices": [{"message": msg, "finish_reason": "tool_calls" if calls else "stop"}],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 100}}


class TestForgeOpenAILoop(unittest.TestCase):
    def test_loop_on_verda(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        chat = FakeChat([[], [tc(1, "evaluate_spec", {"spec": FAKE_SPEC})], [tc(2, "submit_spec", {"spec": FAKE_SPEC})]])
        fake_model_call = lambda model, prompt, excerpt: ('{"verdict": "pass"}', 50, 5)
        with mock.patch.dict(os.environ, NO_OVERRIDES):
            rep = solve(PROBLEM, False, 2, 1.0, "fake_verda", fixture=True, out_root=tmp.name,
                        client=chat, model_call=fake_model_call)
        self.assertEqual(rep["stop_reason"], "submitted")
        self.assertEqual(rep["agent_model"], "verda:kimi-k3-1-pro")
        self.assertEqual(rep["n_iterations"], 1)
        self.assertEqual(rep["agent_usage"]["calls"], 3)
        self.assertAlmostEqual(rep["spend_usd"]["agent_usd"], 3 * (1000 * 2 + 100 * 10) / 1e6)
        self.assertEqual(chat.bodies[0]["model"], "kimi-k3-1-pro")
        self.assertEqual(chat.bodies[0]["messages"][0]["role"], "system")
        self.assertNotIn("keenable_search", [t["function"]["name"] for t in chat.bodies[0]["tools"]])
        last = chat.bodies[-1]["messages"]
        self.assertEqual(last[-1]["role"], "tool")
        self.assertEqual(last[-1]["tool_call_id"], "call1")
        self.assertTrue((Path(tmp.name) / "fake_verda" / "spec.json").exists())

    def test_tool_shape(self):
        t = openai_tools(tool_defs(True))
        self.assertEqual([x["function"]["name"] for x in t],
                         ["keenable_search", "keenable_fetch", "evaluate_spec", "submit_spec"])
        self.assertEqual(t[0]["type"], "function")


if __name__ == "__main__":
    unittest.main()
