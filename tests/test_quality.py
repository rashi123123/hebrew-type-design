"""Compiled original synthetic controls exercise real OpenType behavior."""
import io
import json
import unittest
from unittest.mock import patch

from fontTools.ttLib import TTFont
from fontTools.ttLib.reorderGlyphs import reorderGlyphs

from fontstudio import bidi, quality
from fontstudio.build import compile_family
from fontstudio.drawing import contract
from fontstudio.font_binary import binary
from fontstudio.qa_rubric import validate_rubric
from tests.studio_fixture import brief, drawing_set


class OpticalChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = brief(["niqqud", "biblical", "english-basic", "numbers-punctuation"])
        cls.c.update(tradition="Synthetic anchor exercise", qa_profile="religious",
                     qa_weights={"marks": 9}, words=["סדר", "שָׁלוֹם", "שער (Gate 42) א", "בְּ֑"])
        cls.source = drawing_set(cls.c, full=True)
        cls.files, cls.reports = compile_family({"400": cls.source}, cls.c)

    def test_mark_collision_points_to_exact_ink_and_artifact(self):
        report = self.reports["Font.ttf"][0]
        word = "בְּ֑"
        self.assertEqual(report["layouts"][word]["purpose"], "contract")
        self.assertIn("בְּ֖", report["layouts"])
        self.assertNotIn("בְּ֕", report["layouts"])
        self.assertIn("֕", report["metrics"])
        rows = [f for f in report["findings"] if f["scope"] == word and f["rule_id"] == "MARK_INK_CONTACT"]
        clash = next(f for f in rows if f["evidence"]["kind"] == "mark-mark")
        self.assertEqual(clash["evidence_class"], "heuristic")
        self.assertTrue(clash["proof_ref"].startswith("sha256:" + report["hash"] + "#/layouts/" + word))
        idx = int(clash["proof_ref"].rsplit("/", 1)[1])
        self.assertEqual(clash["evidence"], report["layouts"][word]["overlaps"][idx])
        self.assertTrue(clash["evidence"]["ink_sample"])
        self.assertEqual(len(clash["glyphs"]), 2)
        self.assertEqual(report["rubric"]["weights"]["marks"], 9)
        self.assertIsNone(report["rubric"]["visual_assessment"])
        self.assertEqual(report["findings"][report["review_queue"][0]]["category"], "marks")
        for r in self.reports.values():
            self.assertFalse([f for f in r[0]["findings"] if f["severity"] == "block"])
        json.dumps(report, allow_nan=False)

    def test_mark_anchor_mutation_and_missing_anchor(self):
        source = drawing_set(self.c, full=True)
        source["glyphs"]["ק"]["anchors"].pop("bottom")
        source["glyphs"]["ב"]["anchors"]["middle"] = [1600, 1500]
        _, reports = compile_family({"400":source}, self.c)
        for rows in reports.values():
            findings = rows[0]["findings"]
            outside = next(f for f in findings if f["rule_id"] == "MARK_POSITION")
            self.assertEqual(outside["scope"], "בּ")
            self.assertEqual(outside["severity"], "warning")
            self.assertEqual(outside["evidence_class"], "heuristic")
            self.assertEqual(outside["proof_ref"].split("#")[-1], "/layouts/בּ")
            self.assertIn("base_bounds", outside["evidence"])
            self.assertTrue(any(f["scope"] == "קָ" and f["rule_id"] == "DIRECT_MARK_ANCHOR" for f in findings))

    def test_review_uses_compiled_scanlines(self):
        report = self.reports["Font.ttf"][0]
        finding = next(f for f in report["findings"] if f["rule_id"] == "SIMILAR_CONTROL_PAIR" and f["scope"] == "דר")
        self.assertEqual(finding["glyphs"], list("דר"))
        self.assertEqual(finding["evidence_class"], "heuristic")
        for axis in ("horizontal","vertical"):
            for line in report["metrics"]["ד"]["sections"][axis]:
                self.assertTrue(line["ink"])
        with self.assertRaises(ValueError):
            validate_rubric(dict(self.c, qa_weights={"marks":float("nan")}))

    def test_glyph_id_reordering_and_changed_advance(self):
        c = brief()
        files, _ = compile_family({"400": drawing_set(c, full=True)}, c)
        font = TTFont(io.BytesIO(files["Font.ttf"]))
        orig = font.getGlyphOrder()
        reorderGlyphs(font, [orig[0], *orig[1:][::-1]])
        files["Font.woff2"] = binary(font, "woff2")
        reports = quality.family_reports(files, c)
        self.assertNotEqual(reports["Font.ttf"][0]["runs"]["סדר"][0][0],
                            reports["Font.woff2"][0]["runs"]["סדר"][0][0])
        self.assertFalse([f for f in reports["Font.woff2"][0]["findings"] if f["rule_id"] == "FLAVOR_SHAPING"])
        font["hmtx"].metrics[font.getBestCmap()[ord("ס")]] = (819, 0)
        files["Font.woff2"] = binary(font, "woff2")
        worse = quality.family_reports(files, c)["Font.woff2"][0]["findings"]
        f = next(f for f in worse if f["rule_id"] == "FLAVOR_SHAPING")
        self.assertEqual(f["scope"], "סדר")
        self.assertNotEqual(f["evidence"]["expected"], f["evidence"]["actual"])

    def test_variable_sampling_each_master_interval_and_named_instance(self):
        c = brief(weights=(200,400,800))
        c["instances"] = [450]
        files, reports = compile_family({str(w):drawing_set(c, full=True, w=w) for w in c["weights"]}, c)
        locs = [r["weight"] for r in reports["Font-Variable.woff2"]]
        self.assertEqual(locs, [None, 200,250,300,350,400,450,500,600,700,800])
        self.assertFalse([f for rr in reports.values() for r in rr for f in r["findings"] if f["severity"] == "block"])


class BidiChecks(unittest.TestCase):
    @unittest.skipUnless(bidi._icu(), "System ICU unavailable")
    def test_parentheses_numbers_isolates_and_supplementary_offsets(self):
        word = "שער (Gate 42) א"
        engine, runs = bidi.visual_runs(word)
        self.assertTrue(engine.startswith("icu-"))
        self.assertEqual([(word[a:b],d) for a,b,d in runs],
                         [(") א","rtl"), ("Gate 42","ltr"), ("שער (","rtl")])
        isolated = "א\u2066A2\u2069ב"
        _, runs = bidi.visual_runs(isolated)
        self.assertIn((2,4,"ltr"), runs)
        _, runs = bidi.visual_runs("A𐤀ב")
        self.assertEqual(runs, [(0,1,"ltr"),(1,3,"rtl")])

    def test_mixed_layout_without_icu_is_explicit(self):
        with patch.object(bidi, "_icu", return_value=None):
            self.assertEqual(bidi.visual_runs("A אב"), ("browser-required", []))
            self.assertEqual(bidi.visual_runs("אַב")[1], [(0,3,"rtl")])
