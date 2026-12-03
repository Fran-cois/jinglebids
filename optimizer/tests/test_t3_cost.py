import unittest

from bench.run.cost import cost_for_usage


class CostTests(unittest.TestCase):
    def test_sonnet_cost_uses_prices_file(self):
        usage = [{"provider": "anthropic", "model": "claude-sonnet-5-5", "calls": 1, "input_tokens": 1_000_000, "output_tokens": 1_000_000}]
        self.assertAlmostEqual(cost_for_usage(usage), 12.0)

    def test_missing_model_price_is_none_not_zero(self):
        usage = [{"provider": "anthropic", "model": "missing-model", "calls": 1, "input_tokens": 10, "output_tokens": 10}]
        self.assertIsNone(cost_for_usage(usage))

    def test_keenable_fetch_uses_configured_official_list_price(self):
        usage = [{"provider": "keenable", "model": "fetch", "calls": 4, "input_tokens": 0, "output_tokens": 0}]
        self.assertAlmostEqual(cost_for_usage(usage), 0.016)

    def test_keenable_monitor_is_not_priced(self):
        usage = [{"provider": "keenable", "model": "monitor", "calls": 4, "input_tokens": 0, "output_tokens": 0}]
        self.assertEqual(cost_for_usage(usage), 0.0)

    def test_unpriced_model_call_is_unknown_even_without_tokens(self):
        usage = [{"provider": "verda", "model": "local-model", "calls": 1, "input_tokens": 0, "output_tokens": 0}]
        self.assertIsNone(cost_for_usage(usage))


if __name__ == "__main__":
    unittest.main()
