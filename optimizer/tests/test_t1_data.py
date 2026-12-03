import csv
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from review.types import ITEMS, ItemResult, ReviewResult
from review.score.grader import grade
import review.data.loader as loader
import review.data.label as label_tool
import review.data.freeze as freeze


fake_labels = {
    "fake_site": {item: "pass" for item in ITEMS},
    "_meta": {"confirmed_by": "fake_human", "confirmed_at": "2026-12-03T00:00:00Z"},
}


class GraderTests(unittest.TestCase):
    def result(self, verdicts):
        return ReviewResult(
            site_id="fake_site",
            variant="B",
            items={item: ItemResult(item=item, verdict=verdicts[item]) for item in ITEMS},
        )

    def test_grade_counts_correct_and_unsure(self):
        verdicts = {item: "pass" for item in ITEMS}
        verdicts["own_domain"] = "fail"
        verdicts["pricing_visible"] = "unsure"
        scored = grade(self.result(verdicts), fake_labels)
        self.assertEqual(scored["n_correct"], 5)
        self.assertEqual(scored["n_unsure"], 1)
        self.assertFalse(scored["all_correct"])
        self.assertFalse(scored["correct"]["own_domain"])
        self.assertFalse(scored["correct"]["pricing_visible"])

    def test_grade_all_correct(self):
        scored = grade(self.result({item: "pass" for item in ITEMS}), fake_labels)
        self.assertEqual(scored["n_correct"], 7)
        self.assertTrue(scored["all_correct"])


class LoaderFixture:
    def __init__(self, root):
        self.root = Path(root)

    def write(self):
        data = self.root / "data"
        rows = [
            ["site_id", "url", "why_included", "split"],
            ["fake_one", "https://one.example", "fake dev", "dev"],
            ["fake_two", "https://two.example", "fake heldout", "heldout"],
        ]
        data.mkdir(parents=True)
        with (data / "sites.csv").open("w", newline="", encoding="utf-8") as handle:
            csv.writer(handle).writerows(rows)
        for row in rows[1:]:
            for source in ("keenable", "raw"):
                directory = data / "snapshots" / row[0] / source
                (directory / "texts").mkdir(parents=True)
                text = "fake text " + row[0] + " " + source
                (directory / "texts" / "00_home.txt").write_text(text, encoding="utf-8")
                metadata = [{
                    "url": row[1], "role": "home",
                    "sha256": __import__("hashlib").sha256(text.encode()).hexdigest(),
                    "fetched_at": "2026-12-03T00:00:00Z", "text_file": "texts/00_home.txt",
                }]
                (directory / "pages.json").write_text(json.dumps(metadata), encoding="utf-8")
                (directory / "fetch_errors.json").write_text(json.dumps([]), encoding="utf-8")
        return data


class LoaderTests(unittest.TestCase):
    def test_load_sites_filters_split_and_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            data = LoaderFixture(temporary).write()
            with patch.object(loader, "DATA_DIR", data):
                heldout = loader.load_sites("heldout", source="raw")
                self.assertEqual(len(heldout), 1)
                self.assertEqual(heldout[0].site_id, "fake_two")
                self.assertEqual(heldout[0].source, "raw")
                self.assertEqual(heldout[0].pages[0].text, "fake text fake_two raw")
                self.assertEqual(len(loader.load_sites("dev")), 1)
                self.assertEqual(len(loader.load_sites("all")), 2)

    def test_load_labels_raises_until_confirmed_file_exists(self):
        with tempfile.TemporaryDirectory() as temporary:
            data = Path(temporary)
            with patch.object(loader, "DATA_DIR", data):
                with self.assertRaises(FileNotFoundError):
                    loader.load_labels()
                (data / "labels.json").write_text(json.dumps(fake_labels), encoding="utf-8")
                self.assertEqual(loader.load_labels()["fake_site"]["own_domain"], "pass")


class LabelToolTests(unittest.TestCase):
    def test_enter_accepts_proposal_and_writes_after_answer(self):
        with tempfile.TemporaryDirectory() as temporary:
            data = Path(temporary)
            proposals = {
                "fake_one": {
                    item: {"verdict": "pass", "evidence_url": "https://one.example", "quote": "fake quote", "proposed_by": "fake_rule"}
                    for item in ITEMS
                }
            }
            (data / "labels.proposed.json").write_text(json.dumps(proposals), encoding="utf-8")
            with (data / "sites.csv").open("w", newline="", encoding="utf-8") as handle:
                csv.writer(handle).writerows([
                    ["site_id", "url", "why_included", "split"],
                    ["fake_one", "https://one.example", "fake", "dev"],
                ])
            answers = ["fake_human"] + [""] + ["q"] + [""] * 20
            with patch.object(label_tool, "DATA_DIR", data), \
                 patch.object(label_tool, "PROPOSED_PATH", data / "labels.proposed.json"), \
                 patch.object(label_tool, "LABELS_PATH", data / "labels.json"), \
                 patch("builtins.input", side_effect=answers):
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(label_tool.main([]), 0)
            written = json.loads((data / "labels.json").read_text(encoding="utf-8"))
            self.assertEqual(written["fake_one"], {"own_domain": "pass"})
            self.assertEqual(written["_meta"]["confirmed_by"], "fake_human")
            self.assertIn("confirmed_at", written["_meta"])


class FreezeTests(unittest.TestCase):
    def test_manifest_marks_absent_labels_without_inventing_a_hash(self):
        with tempfile.TemporaryDirectory() as temporary:
            data = Path(temporary)
            (data / "sites.csv").write_text("site_id,url,why_included,split\n", encoding="utf-8")
            with patch.object(freeze, "DATA_DIR", data):
                manifest = freeze.build_manifest()
            self.assertTrue(manifest["files"]["sites.csv"]["exists"])
            self.assertFalse(manifest["files"]["labels.json"]["exists"])
            self.assertIsNone(manifest["files"]["labels.json"]["sha256"])


if __name__ == "__main__":
    unittest.main()
