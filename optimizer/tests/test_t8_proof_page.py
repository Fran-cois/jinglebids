import csv
import json
import os
import tempfile
import unittest

from bench.proof_page import main


SUMMARY_FIELDS = [
    "variant", "rows", "item_accuracy", "all_correct_rate", "unsure_rate",
    "cost_per_site_usd", "cost_per_correct_item_usd", "model_calls_per_site",
    "keenable_calls", "keenable_calls_per_site", "latency_p50_s", "latency_p95_s",
    "errors", "input_tokens_per_site", "output_tokens_per_site", "failed_pages_per_site",
]


def fake_summary_row(variant, accuracy, unsure, cost, p95, calls, keenable=0, failed=0):
    return {
        "variant": variant,
        "rows": "2",
        "item_accuracy": str(accuracy),
        "all_correct_rate": str(accuracy),
        "unsure_rate": str(unsure),
        "cost_per_site_usd": "" if cost is None else str(cost),
        "cost_per_correct_item_usd": "",
        "model_calls_per_site": str(calls),
        "keenable_calls": str(keenable),
        "keenable_calls_per_site": str(keenable / 2 if keenable else 0),
        "latency_p50_s": str(p95),
        "latency_p95_s": str(p95),
        "errors": "0",
        "input_tokens_per_site": "100",
        "output_tokens_per_site": "10",
        "failed_pages_per_site": str(failed),
    }


def fake_write_summary(run_dir, rows):
    with open(os.path.join(run_dir, "summary.csv"), "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=SUMMARY_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def fake_write_json(run_dir, name, value):
    with open(os.path.join(run_dir, name), "w", encoding="utf-8") as f:
        json.dump(value, f, indent=2, sort_keys=True)
        f.write("\n")


def fake_full_run(run_dir):
    os.makedirs(run_dir, exist_ok=True)
    variants = [
        ("A", 0.95, 0.02, 0.05, 1.2, 1, 30, 0),
        ("A_raw", 0.80, 0.08, 0.055, 1.4, 1, 0, 1),
        ("C", 0.94, 0.03, 0.01, 0.4, 2, 30, 0),
        ("D", 0.70, 0.10, 0.02, 0.5, 1, 30, 0),
        ("F", 0.93, 0.02, 0.015, 0.6, 1, 30, 0),
        ("F_nok", 0.88, 0.06, 0.014, 0.7, 1, 30, 0),
    ]
    fake_write_summary(run_dir, [fake_summary_row(*v) for v in variants])
    fake_write_json(run_dir, "gate_C.json", {
        "baseline": "A",
        "candidate": "C",
        "eligible": True,
        "conditions": [
            {"id": "item_accuracy", "passed": True, "explanation": "Candidate item accuracy is 0.94. Baseline item accuracy is 0.95, so the allowed floor is 0.93."},
            {"id": "cost_per_site", "passed": True, "explanation": "Candidate cost per site is 0.01 USD. Baseline cost per site is 0.05 USD. The candidate must be lower."},
        ],
        "acceptable_product_misses": [],
    })
    fake_write_json(run_dir, "gate_D.json", {
        "baseline": "A",
        "candidate": "D",
        "eligible": False,
        "conditions": [
            {"id": "item_accuracy", "passed": False, "explanation": "Candidate item accuracy is 0.70. Baseline item accuracy is 0.95, so the allowed floor is 0.93."},
        ],
        "acceptable_product_misses": [{"site_id": "site-1", "baseline_verdict": "fail", "candidate_verdicts": ["pass"]}],
    })
    fake_write_json(run_dir, "roi.json", {
        "baseline": "A",
        "candidate": "C",
        "measured": {
            "baseline_cost_per_site_usd": 0.05,
            "candidate_cost_per_site_usd": 0.01,
            "savings_per_site_usd": 0.04,
        },
        "volume_scenarios": [
            {"label": "scenario", "stores_per_month": 1000, "monthly_savings_usd": 40.0}
        ],
    })
    fake_write_json(run_dir, "manifest.json", {
        "run_id": "proof-test",
        "fake": False,
        "variants": [{"name": name, "spec_path": None} for name in ("A", "A_raw", "C", "D", "F", "F_nok")],
        "split": "all",
        "reps": 2,
        "data_manifest_sha256": "abc123",
    })
    rows = [
        {"variant": "A", "fixture": False, "usage": [
            {"provider": "keenable", "model": "fetch", "calls": 2},
            {"provider": "keenable", "model": "search", "calls": 1},
        ]},
        {"variant": "C", "fixture": False, "usage": [
            {"provider": "keenable", "model": "fetch", "calls": 2},
            {"provider": "keenable", "model": "monitor", "calls": 1},
        ]},
    ]
    with open(os.path.join(run_dir, "rows.jsonl"), "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")


def fake_generate(run_dir, out_dir, checkout_state=None):
    argv = ["--run-dir", run_dir, "--out", out_dir]
    if checkout_state:
        argv.extend(["--checkout-state", checkout_state])
    return main(argv)


class ProofPageTests(unittest.TestCase):
    def test_generates_required_sections_in_order(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = os.path.join(td, "run")
            out_dir = os.path.join(td, "out")
            fake_full_run(run_dir)
            checkout_path = os.path.join(td, "checkout.json")
            with open(checkout_path, "w", encoding="utf-8") as f:
                json.dump({"state": "paid", "checkout_id": "chk_test", "updated_at": "2026-12-03T15:00:00Z"}, f)

            self.assertEqual(fake_generate(run_dir, out_dir, checkout_path), 0)
            self.assertTrue(os.path.exists(os.path.join(out_dir, "index.html")))
            self.assertTrue(os.path.exists(os.path.join(out_dir, "proof.css")))
            with open(os.path.join(out_dir, "index.html"), encoding="utf-8") as f:
                html = f.read()

            sections = [
                "Verdict",
                "Savings split",
                "Variant results",
                "Rejected candidate",
                "Without Keenable / with Keenable",
                "Partner strip",
                "Reproduce",
            ]
            positions = [html.index(section) for section in sections]
            self.assertEqual(positions, sorted(positions))
            self.assertIn("Passes the gate", html)
            self.assertIn("lower cost per site", html)
            self.assertIn("Requester share", html)
            self.assertIn("Supplier share", html)
            for variant in ("A", "A_raw", "C", "D", "F", "F_nok"):
                self.assertIn(f"<th scope=\"row\">{variant}</th>", html)
            self.assertIn("measured", html)
            self.assertIn("estimated", html)
            self.assertIn("Candidate item accuracy is 0.70", html)
            self.assertIn('allowed floor is 0.93. <span class="tag measured">measured</span></li>', html)
            self.assertIn("missed a prohibited product", html)
            self.assertIn("<h3>A against A_raw</h3>", html)
            self.assertIn("<h3>F_nok against F</h3>", html)
            self.assertIn("paid", html)
            self.assertIn("chk_test", html)
            self.assertIn("fetch", html)
            self.assertIn("search", html)
            self.assertIn("monitor", html)
            self.assertIn("abc123", html)
            self.assertIn("python3 -m bench.run run", html)
            self.assertNotIn("FIXTURE, not a real result", html)
            with open(os.path.join(out_dir, "proof.css"), encoding="utf-8") as f:
                css = f.read()
            self.assertIn("#a94312", css)
            self.assertIn("overflow-x", css)
            self.assertNotIn("http://", css)
            self.assertNotIn("https://", css)

    def test_missing_inputs_are_not_invented(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = os.path.join(td, "empty-run")
            out_dir = os.path.join(td, "out")
            os.makedirs(run_dir)
            self.assertEqual(fake_generate(run_dir, out_dir), 0)
            with open(os.path.join(out_dir, "index.html"), encoding="utf-8") as f:
                html = f.read()
            self.assertIn("not run yet", html)
            self.assertIn("not measured", html)
            self.assertIn("Gate not run yet", html)
            self.assertNotIn("FIXTURE, not a real result", html)

    def test_fixture_banner_appears_when_manifest_or_rows_say_fixture(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = os.path.join(td, "run")
            out_dir = os.path.join(td, "out")
            os.makedirs(run_dir)
            fake_write_json(run_dir, "manifest.json", {"run_id": "fixture-x", "fake": True})
            self.assertEqual(fake_generate(run_dir, out_dir), 0)
            with open(os.path.join(out_dir, "index.html"), encoding="utf-8") as f:
                html = f.read()
            self.assertIn("FIXTURE, not a real result", html)

    def test_reproduce_command_includes_limit_and_workers(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = os.path.join(td, "run")
            out_dir = os.path.join(td, "out")
            os.makedirs(run_dir)
            fake_write_json(run_dir, "manifest.json", {
                "run_id": "real-run",
                "fake": False,
                "variants": [{"name": "A", "spec_path": None}],
                "split": "dev",
                "reps": 1,
                "limit": 7,
                "workers": 4,
                "data_manifest_sha256": "hash",
            })
            self.assertEqual(fake_generate(run_dir, out_dir), 0)
            with open(os.path.join(out_dir, "index.html"), encoding="utf-8") as f:
                html = f.read()
            self.assertIn("--limit 7", html)
            self.assertIn("--workers 4", html)


    def test_roi_only_still_supports_the_savings_split(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = os.path.join(td, "run")
            out_dir = os.path.join(td, "out")
            os.makedirs(run_dir)
            fake_write_json(run_dir, "roi.json", {
                "baseline": "A",
                "candidate": "C",
                "measured": {
                    "baseline_cost_per_site_usd": 0.05,
                    "candidate_cost_per_site_usd": 0.01,
                    "savings_per_site_usd": 0.04,
                },
                "volume_scenarios": [],
            })
            self.assertEqual(fake_generate(run_dir, out_dir), 0)
            with open(os.path.join(out_dir, "index.html"), encoding="utf-8") as f:
                html = f.read()
            self.assertIn("Gate not run yet", html)
            self.assertIn("Requester share per site", html)
            self.assertIn("$0.02", html)


    def test_checkout_state_reads_common_creem_camel_case_keys(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = os.path.join(td, "run")
            out_dir = os.path.join(td, "out")
            os.makedirs(run_dir)
            checkout_path = os.path.join(td, "checkout.json")
            with open(checkout_path, "w", encoding="utf-8") as f:
                json.dump({"status": "completed", "id": "chk_camel", "createdAt": "2026-12-03T15:05:00Z"}, f)
            self.assertEqual(fake_generate(run_dir, out_dir, checkout_path), 0)
            with open(os.path.join(out_dir, "index.html"), encoding="utf-8") as f:
                html = f.read()
            self.assertIn("completed", html)
            self.assertIn("chk_camel", html)
            self.assertIn("2026-12-03T15:05:00Z", html)


    def test_checkout_event_list_uses_the_latest_state(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = os.path.join(td, "run")
            out_dir = os.path.join(td, "out")
            os.makedirs(run_dir)
            checkout_path = os.path.join(td, "checkout.json")
            with open(checkout_path, "w", encoding="utf-8") as f:
                json.dump([
                    {"status": "checkout_open", "createdAt": "2026-12-03T15:01:00Z"},
                    {"status": "paid", "paidAt": "2026-12-03T15:03:00Z", "id": "chk_events"},
                ], f)
            self.assertEqual(fake_generate(run_dir, out_dir, checkout_path), 0)
            with open(os.path.join(out_dir, "index.html"), encoding="utf-8") as f:
                html = f.read()
            self.assertIn('<span class="label">State</span><span class="value">paid</span>', html)
            self.assertIn("2026-12-03T15:03:00Z", html)


    def test_keenable_breakdown_is_unknown_without_rows_jsonl(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = os.path.join(td, "run")
            out_dir = os.path.join(td, "out")
            os.makedirs(run_dir)
            fake_write_summary(run_dir, [fake_summary_row("A", 1.0, 0.0, 0.05, 1.0, 1, keenable=30)])
            self.assertEqual(fake_generate(run_dir, out_dir), 0)
            with open(os.path.join(out_dir, "index.html"), encoding="utf-8") as f:
                html = f.read()
            self.assertIn("Keenable total calls", html)
            self.assertIn('<span class="label">Keenable fetch calls</span><span class="missing">not measured</span>', html)


    def test_blank_summary_number_is_not_measured(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = os.path.join(td, "run")
            out_dir = os.path.join(td, "out")
            os.makedirs(run_dir)
            fake_write_summary(run_dir, [fake_summary_row("A", 1.0, 0.0, None, 1.0, 1)])
            self.assertEqual(fake_generate(run_dir, out_dir), 0)
            with open(os.path.join(out_dir, "index.html"), encoding="utf-8") as f:
                html = f.read()
            self.assertIn("not measured", html)


if __name__ == "__main__":
    unittest.main()
