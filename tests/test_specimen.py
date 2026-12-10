"""Proof data, compatibility and safety checks for the standalone review tools."""
import base64
import hashlib
import re
import unittest
from copy import deepcopy
from unittest.mock import patch

from fontstudio import proof
from tests.studio_fixture import brief, drawing_set


class SpecimenTests(unittest.TestCase):
    def setUp(self):
        self.ctx = dict(project="fixture", head="a" * 64, branch="main")
        self.contract = brief()
        self.drawing = drawing_set(self.contract)

    def test_parameter_variants_resolve_source_and_preserve_drawing(self):
        source = dict(value=430, min=410, max=455, unit="fu", overridable=False, source="drawn edge")
        self.drawing["tokens"] = dict(edge=source)
        self.drawing["glyphs"]["ס"]["contours"][0]["segments"][1][1] = "$edge"
        original = deepcopy(self.drawing)
        variants = proof.parameter_studies(self.drawing, self.contract)["edge"]["variants"]
        self.assertEqual([v["value"] for v in variants], [410, 430, 455])
        self.assertEqual(len({v["glyphs"]["ס"][0] for v in variants}), 3)
        self.assertEqual(len({v["glyphs"]["ד"][0] for v in variants}), 1)
        self.assertEqual(self.drawing, original)

    def test_noop_token_does_not_get_a_dummy_control(self):
        self.drawing["tokens"] = dict(unused=dict(value=1,min=0,max=2,unit="fu",
                                                  overridable=False,source="unconnected"))
        self.assertEqual(proof.parameter_studies(self.drawing,self.contract), {})

    def test_proof_syntax_uses_bidi_isolates_without_glyph_or_fallback(self):
        self.contract["words"] = ["\u2067סדר\u2069"]
        _, page, model = proof.render(self.ctx,self.contract,{"A":self.drawing})
        self.assertEqual(model["words"], self.contract["words"])
        self.assertNotIn("\u2067", model["assets"]["A"]["chars"])
        script = re.search(rb"<script>(.+?)</script>", page, re.S)[1]
        actual = base64.b64encode(hashlib.sha256(script).digest())
        self.assertIn(b"script-src 'sha256-" + actual + b"'", page)
        self.assertIn(b"connect-src 'none'", page)

    def test_absent_icu_keeps_browser_text_and_omits_unmeasured_positions(self):
        word = "\u2067סדר\u2069"
        self.contract["words"] = [word]
        with patch("fontstudio.bidi._icu", return_value=None):
            _, _, model = proof.render(self.ctx, self.contract, {"A": self.drawing})
        self.assertEqual(model["words"], [word])
        self.assertNotIn(word, model["assets"]["A"]["layout"]["cases"])

    def test_diagnostic_drawings_remain_outside_approval_and_cover_missing_scope(self):
        partial = {**self.drawing, "glyphs":{k:self.drawing["glyphs"][k] for k in ("ב"," ",".notdef")}}
        state = {"contract":self.contract, "directions":{}, "masters":{}, "proof":None}
        pid, page, model = proof.diagnostic_proof(self.ctx,state,partial)
        self.assertEqual(model["proof"],pid)
        self.assertEqual(model["purpose"],"diagnostic")
        self.assertIn(b'id="diagnosticNotice"',page)
        self.assertEqual(model["words"],["ב"])
        self.assertTrue(any(f["rule_id"] == "MISSING_COVERAGE" and "ת" in f["scope"]
                            for f in model["assets"]["Diagnostic"]["blocks"]))
        self.assertIsNone(state["proof"])
        with self.assertRaisesRegex(ValueError,"QA_BLOCKED_PROOF"):
            proof.render(self.ctx,self.contract,{"A":partial})

    def test_archived_compatible_proof_keeps_its_feedback_identity(self):
        with patch.object(proof, "interface_font", return_value=("", "")):
            original_id, page, original = proof.render(self.ctx, self.contract, {"A": self.drawing})
        repaired = proof.display_copy(page)
        self.assertNotEqual(page, repaired)
        self.assertEqual(proof.display_copy(repaired), repaired)
        self.assertEqual([re.search(rb'data-model="([^"]+)"', v)[1] for v in (page,repaired)],
                         [base64.b64encode(proof.encode(original))] * 2)
        self.assertEqual(original["proof"], original_id)
