"""Controlled compiled designs with predeclared pass/fail expectations."""

from unittest import TestCase, skipUnless
from unittest.mock import patch


from benchmarks.diagnostics_fixture import sources
from fontstudio import bidi
from fontstudio.drawing import contract, coverage, materialize, PROOF_CONTROLS
from fontstudio.metrics import apply_family_metrics
from fontstudio.quality import qa
from fontstudio.qa_rubric import validate_rubric
from tests.studio_fixture import brief, drawing_set


class LayoutControls(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contract, cls.files = sources()

    def test_controlled_feature_and_substitution_evidence(self):
        q = qa(self.files["contextual.ttf"], self.contract)
        self.assertEqual(q["layouts"]["קָ"]["attachments"][0]["features"], ["mark"])
        item = qa(self.files["integrated.ttf"], self.contract)["layouts"]["בּ"]
        self.assertEqual(item["attachments"][0]["strategy"], "integrated-substitution")
        self.assertEqual(item["glyph_to_chars"], [[0, 1]])
        self.assertEqual(item["char_to_glyphs"], [[0], [0]])
        c = dict(self.contract, words=["סדר","בָ֑"])
        m = qa(self.files["mkmk.ttf"], c)["layouts"]["בָ֑"]
        self.assertTrue(any("mkmk" in a["features"] for a in m["attachments"]))

    def test_meteg_controls_preserve_order_and_holam_scope(self):
        import unicodedata
        c = contract(self.contract)
        q = qa(self.files["ordinary.ttf"], c)
        for w in ["הֽ\u034fֲ", "הֲ\u200cֽ", "הֲ\u200dֽ", "וֺ", "ךָ", "ץ֜"]:
            self.assertIn(w, q["layouts"])
            self.assertIn("source", q["layouts"][w]["probe"])
            self.assertFalse({f["rule_id"] for f in q["findings"] if f["scope"] == w}
                             & {"MISSING_COVERAGE", "MISSING_SHAPED_GLYPH", "CANONICAL_POSITION"})
        self.assertNotIn("בֺ", q["layouts"])
        right = "הֽ\u034fֲ"
        self.assertEqual(unicodedata.normalize("NFD",right), right)
        self.assertNotEqual(unicodedata.normalize("NFD",right.replace("\u034f","")), right.replace("\u034f",""))
        self.assertEqual(len(q["mark_distinctions"]), 3)
        self.assertFalse(PROOF_CONTROLS & coverage(c))
        self.assertIn("בְּ֖", q["layouts"])
        self.assertIn("בְּ֖", q["layouts"])

    @skipUnless(bidi._icu(), "System ICU needed to resolve nested isolates")
    def test_nested_isolates_mirrored_base_and_embedded_scripts(self):
        word = "א\u2066A\u2067ב2\u2069Z\u2069ג"
        layout = qa(self.files["ordinary.ttf"], self.contract)["layouts"][word]
        # The plain visible order, written here in logical character indices.
        self.assertEqual(layout["glyph_to_chars"], [[9],[2],[5],[4],[7],[0]])
        self.assertEqual([r["level"] for r in layout["runs"]], [1,2,4,3,2,1])
        for i, char in enumerate(word):
            glyphs = layout["char_to_glyphs"][i]
            if char in PROOF_CONTROLS:
                self.assertEqual(glyphs, [])
            else:
                self.assertEqual(layout["glyph_to_chars"][glyphs[0]], [i])
        _, runs = bidi.itemize("ב\u202dאA\u202cג")
        self.assertEqual([(r["script"],r["direction"]) for r in runs],
                         [("Hebr","rtl"),("Hebr","ltr"),("Latn","ltr"),("Hebr","rtl")])
        mirrored = "(סדר)"
        q = qa(self.files["ordinary.ttf"], dict(self.contract, words=["סדר",mirrored]))
        self.assertEqual(q["layouts"][mirrored]["glyphs"][0]["name"], "uni0028")
        with patch.object(bidi, "_icu", return_value=None):
            self.assertEqual(bidi.itemize(word), ("browser-required", []))

    def test_exemption_is_exact_auditable_and_cannot_waive_a_block(self):
        c = dict(self.contract, qa_exemptions=[dict(rule="SIMILAR_CONTROL_PAIR", scope="דר",
                                                   reason="Control exercise with deliberately parallel roofs")])
        report = qa(self.files["clipped.ttf"], contract(c))
        rows = [f for f in report["findings"] if "design_intent" in f["evidence"]]
        self.assertEqual([(f["rule_id"],f["scope"]) for f in rows], [("SIMILAR_CONTROL_PAIR","דר")])
        self.assertTrue(any(f["rule_id"] == "POSITIONED_INK_OUTSIDE_WIN" and f["severity"] == "block"
                            for f in report["findings"]))
        with self.assertRaisesRegex(ValueError,"INVALID_QA_EXEMPTION"):
            validate_rubric(dict(c, qa_exemptions=[dict(rule="MARK_POSITION",scope="בּ",reason="Ignore")]))

    def test_chain_beyond_three_and_user_requested_repetition(self):
        c = brief(["niqqud","biblical"])
        c.update(tradition="Calibration", words=["סדר","בָ֑֖֣֜"])
        d = drawing_set(c, full=True)
        for g in d["glyphs"].values():
            g["anchors"] = {}
        d["glyphs"]["ב"]["anchors"] = {"a": [100, 800]}
        for i, ch in enumerate("ָ֑֖֣֜"):
            anchors = {"_" + chr(97+i):[0,0], chr(98+i):[0,100]}
            d["glyphs"][ch]["anchors"] = anchors
        ufo = materialize(d, c["family"])
        apply_family_metrics([ufo], c)
        self.assertGreaterEqual(ufo.info.openTypeOS2WinAscent, 1214)
        # A reusable top-to-top class is bounded by the explicitly requested stack.
        for ch in "ָ֑֖֣֜":
            d["glyphs"][ch]["anchors"] = {"_a":[0,0], "a":[0,100]}
        ufo = materialize(d, c["family"])
        apply_family_metrics([ufo], dict(c, vertical_metrics={"ascender":800,"descender":-300,"line_gap":90}))
        self.assertEqual(ufo.info.openTypeHheaLineGap, 90)
        self.assertGreaterEqual(ufo.info.openTypeOS2WinAscent, 1214)
        self.assertLess(ufo.info.openTypeOS2WinDescent, 300)

    def test_unencoded_geometry_and_lossless_tolerance(self):
        from fontstudio.quality import compare_runs
        base = qa(self.files["ref.ttf"], self.contract)
        for key, expected in [("renamed.otf",False),("near.otf",False),("wrong.otf",True),("lossy.woff2",True)]:
            with self.subTest(key=key):
                rep = qa(self.files[key], self.contract)
                exact = key.endswith("woff2")
                compare_runs(base, rep, "FLAVOR_SHAPING", 0 if exact else 1, 0 if exact else 2)
                self.assertEqual(any(f["rule_id"] == "FLAVOR_SHAPING" and f["scope"] == "סדר"
                                     for f in rep["findings"]), expected)

    def test_off_curve_handles_outside_line_box_do_not_clip_visible_ink(self):
        from examples.shelf_controls import brief as shelf_brief, drawing
        from fontstudio.font_binary import OPTIONS, binary
        from ufo2ft import compileTTF

        c = shelf_brief()
        ufo = materialize(drawing(False, "C"), c["family"], meta=c)
        font = compileTTF(ufo, **OPTIONS)
        r = qa(binary(font), c, c["controls"]+" ", words=["ברכה"])
        glyph = next(g for g in r["layouts"]["ברכה"]["glyphs"] if g["name"] == "uni05DB")
        self.assertGreater(font["glyf"]["uni05DB"].yMax, r["line_metrics"]["windows_clip"][1])
        self.assertAlmostEqual(glyph["box"][3], r["metrics"]["כ"]["bounds"][3])
        self.assertFalse(any(f["rule_id"] == "POSITIONED_INK_OUTSIDE_WIN" for f in r["findings"]))

    def test_missing_icu_is_a_professional_production_block_only_for_required_mixed_lines(self):
        word = "א A"
        with patch.object(bidi, "_icu", return_value=None):
            c = dict(self.contract, route="Professional", words=["סדר",word])
            rep = qa(self.files["ordinary.ttf"], c)
            self.assertEqual(rep["layouts"]["סדר"]["verification_status"], "limited-single-direction")
            self.assertEqual(rep["layouts"][word]["verification_status"], "unverified")
            result = next(f for f in rep["findings"] if f["rule_id"] == "BIDI_REVIEW_REQUIRED" and f["scope"] == word)
            self.assertEqual(result["severity"], "block")
            c["route"] = "Balanced"
            result = qa(self.files["ordinary.ttf"], c)["findings"]
            self.assertEqual(next(f["severity"] for f in result if f["scope"] == word and f["rule_id"] == "BIDI_REVIEW_REQUIRED"), "warning")

    def test_optical_window_warns_but_explicit_contract_window_blocks(self):
        c = dict(self.contract, mark_cases=[{"word":"קָ", "mark":"ָ", "bounds":[1000,1000,1100,1100]}])
        result = qa(self.files["contextual.ttf"], c)["findings"]
        self.assertTrue(any(f["rule_id"] == "CONTRACT_MARK_POSITION" and f["severity"] == "block" for f in result))
        outside = [f for f in result if f["rule_id"] == "MARK_POSITION"]
        self.assertTrue(outside)
        self.assertTrue(all(f["severity"] == "warning" for f in outside))
