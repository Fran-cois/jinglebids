import datetime as dt
import os
import plistlib
import tempfile
import unittest

from bench.run.power import analyze_power, parse_powermetrics


class PowerTests(unittest.TestCase):
    def test_parse_and_analyze_plist(self):
        base = dt.datetime(2026, 12, 3, 12, 0, 0, tzinfo=dt.timezone.utc)
        docs = []
        powers = [(100, 0, 0), (200, 0, 0), (200, 0, 0)]
        for i, (cpu, gpu, ane) in enumerate(powers):
            docs.append({
                "timestamp": base + dt.timedelta(seconds=i),
                "processor": {"cpu_power": cpu, "gpu_power": gpu, "ane_power": ane},
            })
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "power.plist")
            with open(path, "wb") as f:
                f.write(plistlib.dumps(docs))
            samples = parse_powermetrics(path)
        self.assertEqual(len(samples), 3)
        result = analyze_power(samples, 0.5, site_reviews=2)
        self.assertAlmostEqual(result["idle_mean_mw"]["cpu_mw"], 100.0)
        self.assertAlmostEqual(result["net_local_energy_j"], 0.2)
        self.assertAlmostEqual(result["joules_per_site"], 0.1)
        self.assertEqual(result["remote_model_energy"], "unknown")


if __name__ == "__main__":
    unittest.main()
