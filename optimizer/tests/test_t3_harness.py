import json
import os
import tempfile
import unittest

from bench.run.cli import main


class HarnessTests(unittest.TestCase):
    def test_fake_run_writes_rows_and_manifest(self):
        old = os.getcwd()
        with tempfile.TemporaryDirectory() as td:
            os.chdir(td)
            try:
                rc = main(["run", "--variants", "fake_good,fake_cheap", "--split", "all", "--reps", "1", "--run-id", "fixture-test", "--fake"])
                self.assertEqual(rc, 0)
                rows_path = os.path.join(td, "bench", "results", "fixture-test", "rows.jsonl")
                with open(rows_path, encoding="utf-8") as f:
                    rows = [json.loads(line) for line in f]
                self.assertEqual(len(rows), 10)
                self.assertEqual((rows[0]["site_id"], rows[0]["variant"]), ("fake-saas", "fake_good"))
                self.assertEqual((rows[1]["site_id"], rows[1]["variant"]), ("fake-saas", "fake_cheap"))
                self.assertTrue(all(row["cost_usd"] is not None for row in rows))
                self.assertTrue(all(row["n_correct"] == 7 for row in rows))
                with open(os.path.join(td, "bench", "results", "fixture-test", "manifest.json"), encoding="utf-8") as f:
                    manifest = json.load(f)
                self.assertTrue(manifest["fake"])
            finally:
                os.chdir(old)


if __name__ == "__main__":
    unittest.main()
