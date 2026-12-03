import unittest

from bench.run.metrics import build_gate, build_roi, summarize_rows


def row(variant, site, rep, verdicts, correct, cost, latency=1.0):
    return {
        "run_id": "fake-test",
        "kind": "measured",
        "variant": variant,
        "site_id": site,
        "split": "dev",
        "rep": rep,
        "items": verdicts,
        "correct": correct,
        "n_correct": sum(1 for v in correct.values() if v),
        "n_unsure": sum(1 for v in verdicts.values() if v == "unsure"),
        "all_correct": all(correct.values()),
        "usage": [],
        "cost_usd": cost,
        "latency_s": latency,
        "error": "",
        "started_at": "2026-12-03T12:00:00Z",
    }


def seven(verdict, correct=True):
    items = ["own_domain", "product_live", "privacy_policy", "terms_of_service", "pricing_visible", "support_email", "acceptable_product"]
    return {i: verdict for i in items}, {i: correct for i in items}


class MetricsTests(unittest.TestCase):
    def test_summary_math(self):
        v, c = seven("pass")
        rows = [row("A", "s1", 1, v, c, 2.0, 1.0), row("A", "s2", 1, v, c, 4.0, 3.0)]
        s = summarize_rows(rows)[0]
        self.assertEqual(s["item_accuracy"], 1.0)
        self.assertEqual(s["cost_per_site_usd"], 3.0)
        self.assertEqual(s["latency_p50_s"], 2.0)
        self.assertEqual(s["errors"], 0)

    def test_gate_detects_missed_prohibited_product(self):
        base_v, base_c = seven("pass")
        base_v["acceptable_product"] = "fail"
        cand_v, cand_c = seven("pass")
        rows = [
            row("A", "s1", 1, base_v, base_c, 2.0),
            row("C", "s1", 1, cand_v, cand_c, 1.0),
        ]
        gate = build_gate(rows, "A", "C")
        self.assertFalse(gate["eligible"])
        self.assertEqual(len(gate["acceptable_product_misses"]), 1)

    def test_roi_scenarios_and_monitoring(self):
        v, c = seven("pass")
        rows = [row("A", "s1", 1, v, c, 2.0), row("C", "s1", 1, v, c, 1.0)]
        roi = build_roi(rows, "A", "C", [1000], 100.0, approved_stores=10000, daily_change_rate=0.02, usd_per_eur=1.2)
        self.assertEqual(roi["measured"]["savings_per_site_usd"], 1.0)
        self.assertEqual(roi["volume_scenarios"][0]["monthly_savings_usd"], 1000.0)
        self.assertEqual(roi["break_even"]["sites"], 120.0)
        mon = roi["monitoring_scenario"]
        self.assertEqual(mon["full_rereview"]["reviews_per_month"], 300000)
        self.assertEqual(mon["monitor_triggered_rereview"]["reviews_per_month"], 6000)


if __name__ == "__main__":
    unittest.main()
