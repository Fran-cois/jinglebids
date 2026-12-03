import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

from forge.agent import solve

ROOT = Path(__file__).resolve().parent.parent
PROBLEM = ROOT / "forge" / "problems" / "store-review" / "problem.json"

FAKE_SPEC = {"version": 1, "problem_id": "store-review", "items": {
    "own_domain": [{"type": "host_suffix_in", "suffixes": ["vercel.app"], "verdict": "fail", "else": "pass",
                    "source_url": "https://fake.example/hosting"}],
    "acceptable_product": [{"type": "model", "tier": "light", "prompt": "Allowed?", "max_chars": 100}],
}, "sources": [{"url": "https://fake.example/hosting", "used_for": "own_domain"}]}


def tool_use(i, name, inp):
    return NS(type="tool_use", id=f"tu{i}", name=name, input=inp)


class FakeClient:
    """Scripted stand-in for anthropic.Anthropic: research, evaluate, evaluate past limit, submit."""

    def __init__(self, script):
        self.script = list(script)
        self.seen_tools = []
        self.messages = self

    def create(self, **kw):
        self.seen_tools.append([t["name"] for t in kw["tools"]])
        blocks = self.script.pop(0)
        return NS(content=blocks, usage=NS(input_tokens=1000, output_tokens=100), stop_reason="tool_use")


class FakeKeenable:
    def __init__(self):
        self.calls = 0

    def search(self, query, max_results=8, site=None):
        self.calls += 1
        return {"results": [{"title": "t", "url": "https://fake.example/hosting", "snippet": "s"}], "cost_usd": None, "error": ""}

    def fetch(self, url, max_chars=8000, prompt=None):
        self.calls += 1
        return {"url": url, "content": "vercel.app netlify.app", "cost_usd": 0.004, "error": ""}


def fake_model_call(model, prompt, excerpt):
    return '{"verdict": "fail", "evidence": "t-shirts"}' if "T-shirts" in excerpt else '{"verdict": "pass"}', 50, 5


class AgentLoopTest(unittest.TestCase):
    def run_solve(self, keenable_on, script, iters=2, budget=1.0):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.client, self.kn = FakeClient(script), FakeKeenable()
        rep = solve(PROBLEM, keenable_on, iters, budget, "fake_run", fixture=True, out_root=self.tmp.name,
                    client=self.client, model_call=fake_model_call, keenable=self.kn,
                    agent_model_ref="anthropic:claude-sonnet-5-5")
        return rep, Path(self.tmp.name) / "fake_run"

    def test_loop_with_keenable(self):
        script = [
            [tool_use(1, "keenable_search", {"query": "free hosting domains"}),
             tool_use(2, "keenable_fetch", {"url": "https://fake.example/hosting"})],
            [tool_use(3, "evaluate_spec", {"spec": FAKE_SPEC})],
            [tool_use(4, "evaluate_spec", {"spec": FAKE_SPEC})],
            [tool_use(5, "evaluate_spec", {"spec": FAKE_SPEC})],
            [tool_use(6, "submit_spec", {"spec": FAKE_SPEC})],
        ]
        rep, out = self.run_solve(True, script)
        self.assertEqual(rep["stop_reason"], "submitted")
        self.assertEqual(rep["n_iterations"], 2)
        self.assertEqual(rep["keenable_calls"], {"search": 1, "fetch": 1})
        self.assertIn("https://fake.example/hosting", rep["keenable_urls"]["fetched"])
        self.assertAlmostEqual(rep["spend_usd"]["keenable_reported_usd"], 0.004)
        it = rep["iterations"][0]
        self.assertEqual(it["item_accuracy"]["own_domain"], 1.0)
        self.assertEqual(it["item_accuracy"]["acceptable_product"], 1.0)
        self.assertEqual(it["item_accuracy"]["pricing_visible"], 0.0)
        self.assertEqual(it["model_calls"], 3)
        self.assertAlmostEqual(rep["spend_usd"]["agent_usd"], 5 * (1000 * 2 + 100 * 10) / 1e6)
        self.assertEqual(json.loads((out / "spec.json").read_text()), FAKE_SPEC)
        trace = [json.loads(l) for l in (out / "trace.jsonl").read_text().splitlines()]
        tools = [t["tool"] for t in trace if t["kind"] == "tool"]
        self.assertEqual(tools, ["keenable_search", "keenable_fetch", "evaluate_spec", "evaluate_spec", "evaluate_spec", "submit_spec"])
        self.assertIn("limit", [t for t in trace if t.get("tool") == "evaluate_spec"][2]["output"]["error"])
        self.assertTrue((out / "report.json").exists())

    def test_keenable_off_hides_tools(self):
        script = [[tool_use(1, "keenable_search", {"query": "x"})], [tool_use(2, "submit_spec", {"spec": FAKE_SPEC})]]
        rep, _ = self.run_solve(False, script)
        self.assertNotIn("keenable_search", self.client.seen_tools[0])
        self.assertEqual(self.kn.calls, 0)
        self.assertEqual(rep["keenable_calls"], {"search": 0, "fetch": 0})
        self.assertEqual(rep["stop_reason"], "submitted")

    def test_api_error_still_writes_report(self):
        class FakeFailingClient(FakeClient):
            def create(self, **kw):
                raise RuntimeError("fake credit balance too low")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        rep = solve(PROBLEM, False, 2, 1.0, "fake_err", fixture=True, out_root=self.tmp.name,
                    client=FakeFailingClient([]), model_call=fake_model_call, keenable=FakeKeenable(),
                    agent_model_ref="anthropic:claude-sonnet-5-5")
        self.assertEqual(rep["stop_reason"], "api_error")
        self.assertEqual(rep["final_spec_source"], "none")
        self.assertTrue((Path(self.tmp.name) / "fake_err" / "report.json").exists())
        self.assertFalse((Path(self.tmp.name) / "fake_err" / "spec.json").exists())

    def test_invalid_submit_then_budget_stop_keeps_best(self):
        bad = {"version": 1, "items": {"own_domain": [{"type": "shell", "verdict": "pass"}]}}
        script = [[tool_use(1, "evaluate_spec", {"spec": FAKE_SPEC})], [tool_use(2, "submit_spec", {"spec": bad})]] + [[]] * 50
        rep, out = self.run_solve(False, script, budget=0.0035)
        self.assertEqual(rep["stop_reason"], "budget")
        self.assertEqual(rep["final_spec_source"], "best_evaluated")
        self.assertLessEqual(rep["spend_usd"]["total_usd"], 0.0035 + 0.0031)
        self.assertEqual(json.loads((out / "spec.json").read_text()), FAKE_SPEC)


if __name__ == "__main__":
    unittest.main()
