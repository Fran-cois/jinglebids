"""Second use case: a problem.json with its own data_dir and items (fake shop detection)."""
import csv
import json
import tempfile
import unittest
from pathlib import Path

from bench.run.metrics import build_gate, row_items, summarize_group
from forge.agent import load_problem
from review.checkers.run import review_problem
from review.data.loader import load_labels, load_sites
from review.score.grader import grade
from review.types import ITEMS, ItemResult, ReviewResult, Page, SiteSnapshot

REPO = Path(__file__).resolve().parent.parent
PROBLEM = REPO / "forge" / "problems" / "fake-shop" / "problem.json"


def write_case(root, site_id, split, label):
    d = root / "snapshots" / site_id / "keenable"
    (d / "texts").mkdir(parents=True)
    (d / "texts" / "00_home.txt").write_text("Shop home", encoding="utf-8")
    (d / "pages.json").write_text(json.dumps([{"url": f"https://{site_id}.example", "role": "home",
                                               "text_file": "texts/00_home.txt", "sha256": "x",
                                               "fetched_at": "2026-12-03T00:00:00Z"}]))
    return {"site_id": site_id, "url": f"https://{site_id}.example", "split": split, "label": label}


class DataDirTest(unittest.TestCase):
    def test_loader_reads_another_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rows = [write_case(root, "a", "dev", "pass"), write_case(root, "b", "heldout", "fail")]
            with (root / "sites.csv").open("w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)
            (root / "labels.json").write_text(json.dumps({"a": {"not_listed_fake": "pass"}}))
            self.assertEqual([s.site_id for s in load_sites("dev", "keenable", root)], ["a"])
            self.assertEqual([s.site_id for s in load_sites("heldout", "keenable", root)], ["b"])
            self.assertEqual(load_labels(root)["a"]["not_listed_fake"], "pass")

    def test_problem_has_data_dir_and_one_item(self):
        problem = json.loads(PROBLEM.read_text())
        self.assertEqual(problem["data_dir"], "usecases/fake-shop/data")
        self.assertEqual([it["id"] for it in problem["items"]], ["not_listed_fake"])

    def test_forge_reads_dev_ids_from_data_dir(self):
        problem = load_problem(PROBLEM)
        with (REPO / problem["data_dir"] / "sites.csv").open() as f:
            dev = [r["site_id"] for r in csv.DictReader(f) if r["split"] == "dev"]
        self.assertEqual(problem["dev_case_ids"], dev)
        self.assertTrue(dev)


class ItemsTest(unittest.TestCase):
    def test_grade_with_other_items(self):
        r = ReviewResult(site_id="s", variant="A", items={"not_listed_fake": ItemResult("not_listed_fake", "fail")})
        g = grade(r, {"s": {"not_listed_fake": "fail"}}, items=("not_listed_fake",))
        self.assertEqual(g["correct"], {"not_listed_fake": True})
        self.assertEqual(g["n_labeled"], 1)

    def test_store_review_items_unchanged(self):
        rows = [{"items": {i: "pass" for i in ITEMS}}]
        self.assertEqual(row_items(rows), ITEMS)
        self.assertEqual(row_items([{"items": {"not_listed_fake": "pass"}}]), ("not_listed_fake",))

    def test_summary_and_gate_on_other_item(self):
        def row(variant, site, verdict, ok, cost):
            return {"variant": variant, "site_id": site, "items": {"not_listed_fake": verdict},
                    "correct": {"not_listed_fake": ok}, "n_correct": int(ok), "n_labeled": 1,
                    "n_unsure": int(verdict == "unsure"), "cost_usd": cost, "latency_s": 1.0, "usage": []}
        rows = [row("A", "x", "fail", True, 0.01), row("A", "y", "pass", True, 0.01),
                row("F", "x", "pass", False, 0.0), row("F", "y", "pass", True, 0.0)]
        s = summarize_group([r for r in rows if r["variant"] == "F"])
        self.assertEqual(s["per_item_accuracy"], {"not_listed_fake": 0.5})
        g = build_gate(rows, "A", "F", "not_listed_fake")
        self.assertFalse(g["eligible"])
        self.assertEqual(g["not_listed_fake_misses"][0]["site_id"], "x")
        self.assertEqual(build_gate(rows, "A", "A", "not_listed_fake")["conditions"][1]["passed"], True)


class BaselineTest(unittest.TestCase):
    def test_review_problem_uses_problem_items(self):
        problem = json.loads(PROBLEM.read_text())
        site = SiteSnapshot(site_id="s", url="https://s.example", source="keenable",
                            pages=(Page(url="https://s.example", role="home", text="Hello", sha256="", fetched_at=""),))
        seen = {}

        def fake(model, system, prompt, max_tokens):
            seen["prompt"] = prompt
            return '{"items": {"not_listed_fake": {"verdict": "fail", "evidence": "x"}}}', 100, 20

        r = review_problem(site, "A", problem, callers={"verda": fake, "anthropic": fake})
        self.assertEqual(r.error, "")
        self.assertEqual(r.items["not_listed_fake"].verdict, "fail")
        self.assertIn("not_listed_fake", seen["prompt"])
        self.assertEqual(r.usage[0].calls, 1)


if __name__ == "__main__":
    unittest.main()
