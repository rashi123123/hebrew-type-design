"""Each original brief exercises actual compiled output in its declared usage context."""
import json
import unittest
from pathlib import Path

from fontstudio import build, drawing
from fontstudio.knowledge import guide
from tests.studio_fixture import brief, drawing_set

CASES = json.loads((Path(__file__).resolve().parents[1] / "benchmarks/cases.json").read_text(encoding="utf-8"))


class CorpusTests(unittest.TestCase):
    def test_all_use_cases_compile_and_point_to_actual_report_entries(self):
        for case in CASES:
            with self.subTest(case=case["profile"]):
                c = brief(case["modules"])
                for name in ("sizes", "prompt", "brief", "use", "tradition"):
                    if name in case:
                        c[name] = case[name]
                c.update(qa_profile=case["profile"], words=[c["words"][0], case["text"]])
                contract = drawing.contract(c)
                self.assertEqual(set(guide(contract)["glyphs"]), set(c["controls"]))
                files, reports = build.compile_family({"400": drawing_set(c, full=True)}, contract)
                for name in files:
                    report = reports[name][0]
                    self.assertEqual(report["rubric"]["profile"], case["profile"])
                    self.assertIn(case["text"], report["layouts"])
                    blocks = {f["rule_id"] for f in report["findings"] if f["severity"] == "block"}
                    needs_bidi = report["layouts"][case["text"]]["engine"] == "browser-required"
                    self.assertFalse(blocks)
                    if needs_bidi:
                        self.assertTrue(any(f["rule_id"] == "BIDI_REVIEW_REQUIRED" and
                                            f["scope"] == case["text"] for f in report["findings"]))
                    for finding in report["findings"]:
                        pointer = finding["proof_ref"].split("#", 1)[1]
                        obj = report
                        for segment in pointer.strip("/").split("/"):
                            key = segment.replace("~1","/").replace("~0","~")
                            obj = obj[int(key) if isinstance(obj, list) else key]
