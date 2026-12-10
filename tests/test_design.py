"""Regression tests for optical relationships, family metrics, coverage and proof geometry."""

from copy import deepcopy
from io import BytesIO
from hashlib import sha256
import unittest
import unicodedata

from fontTools.ttLib import TTFont

from examples import shelf_controls, shelf_proof
from fontstudio.build import compile_family
from fontstudio.drawing import MODULES, contract, coverage, materialize, resolved
from fontstudio.knowledge import guide
from fontstudio.metrics import apply_family_metrics
from fontstudio.parameters import token_values
from fontstudio.revisions import differences, partial
from tests.studio_fixture import brief, drawing_set


class ParametricTests(unittest.TestCase):
    def test_edit_shared_landmarks_and_freeze_unselected_glyphs(self):
        before = shelf_controls.drawing()
        after = deepcopy(before)
        after["tokens"]["spine"]["value"] += 8
        self.assertEqual(set(differences(before, after)), set("בדהכר"))
        isolated = partial(before, after, ["ד"])
        self.assertEqual(differences(before, isolated), ["ד"])
        projected = materialize(isolated, "Study")
        self.assertEqual(projected["uni05D3"].width, 505)
        self.assertEqual(resolved(isolated, "ר"), resolved(before, "ר"))

    def test_derived_token_obeys_local_override_bounds_and_locks(self):
        draw = shelf_controls.drawing()
        self.assertEqual(token_values(draw["tokens"], {"stem": 60})["inside"], 377)
        with self.assertRaisesRegex(ValueError, "TOKEN_LOCKED"):
            token_values(draw["tokens"], {"spine": 444})
        draw["tokens"]["inside"]["max"] = 370
        with self.assertRaisesRegex(ValueError, "INVALID_COORDINATE"):
            token_values(draw["tokens"], {"stem": 60})
        draw["tokens"]["inside"]["derive"]["terms"]["inside"] = 1
        with self.assertRaisesRegex(ValueError, "CYCLIC"):
            token_values(draw["tokens"])

    def test_parameterized_kerning_is_visible_in_proposal_impact(self):
        old = shelf_controls.drawing()
        old["tokens"]["pairValue"] = shelf_controls.parameter(-10, -30, 0, "Test pair")
        old["kerning"] = [["ד", "ר", "$pairValue"]]
        new = deepcopy(old)
        new["tokens"]["pairValue"]["value"] = -18
        self.assertEqual(set(differences(old, new)), set("דר"))
        self.assertEqual(materialize(new, "Study").kerning["uni05D3", "uni05E8"], -18)

    def test_golden_shaped_paths_and_advances_for_all_six_reviewed_sheets(self):
        # Pin vector ink and placement, excluding binary metadata and platform rasterization.
        golden = {
            "A": ("cf73417152197084c0ed385732d63b2ce0441678ce6bb67c99e588dc9f43481b",
                  "791f9d29dc5bc5f7c986e43b5adfd8079333f72d760866da4daa27e5d9d0e3a1"),
            "B": ("672e07811e0b46aae20a5822cdffa227c1b4837beb07aee72dc8e4c11573d171",
                  "aee8818d5eff8fe1a23482608fa77399b476fac606acea6c47f0dbcfbe438d32"),
            "C": ("4ddd2909092cadcd8f8e514a3cca8a536ebbd55a624432178a5dd64e58a31f6e",
                  "75cdfc3c55fb1e4cc46aec1d98528d2bcb092a13605a53b6663e90fde7b4693f"),
        }
        edited = {"A": "דהו", "B": "כו", "C": "דו"}
        for key, hashes in golden.items():
            a, b = (shelf_controls.drawing(revised, key) for revised in (False, True))
            self.assertEqual(set(differences(a, b)), set(edited[key]))
            for revision, expected in enumerate(hashes):
                with self.subTest(key=key, revision=revision):
                    sheet = shelf_proof.sheet(bool(revision), key)
                    rows = [line for line in sheet.splitlines() if line.startswith(("<g ", "<path "))]
                    self.assertEqual(sha256("\n".join(rows).encode()).hexdigest(), expected)
                    self.assertEqual(sheet.count("<title>"), 4)
                    self.assertNotIn("<text", sheet)
                    self.assertNotIn("href", sheet)


class ScopeTests(unittest.TestCase):
    def test_all_assigned_block_points_are_available_through_opt_in_modules(self):
        old = contract(brief())
        self.assertEqual(coverage(old), set(" " + "".join(map(chr, range(0x5d0, 0x5eb)))))
        extended = contract(dict(old, modules=list(MODULES), tradition="Test scope"))
        assigned = {chr(n) for n in range(0x590, 0x600) if unicodedata.category(chr(n)) != "Cn"}
        self.assertTrue(assigned <= coverage(extended))
        self.assertNotIn("₪", coverage(old))
        self.assertIn("₪", coverage(extended))

    def test_bidi_controls_are_layout_and_cannot_be_the_only_proof_word(self):
        example = shelf_controls.brief()
        c = contract(dict(example, words=["\u2067דבר\u2069"]))
        self.assertFalse({"\u2067", "\u2069"} & coverage(c))
        with self.assertRaisesRegex(ValueError, "NEED_CONTROL_WORD"):
            contract(dict(example, words=["\u2067\u2069"]))

    def test_anatomy_entry_for_each_of_the_27_forms(self):
        all_letters = sorted(set(MODULES["core-he"].strip()))
        for ch in all_letters:
            c = brief()
            c["controls"] = ch + "".join(x for x in "אבדהוס" if x != ch)
            entry = guide(c)["glyphs"][ch]
            self.assertIn(ch, entry["later_word"])
            self.assertTrue(entry["anatomy"] and entry["correction"])


class MetricsTests(unittest.TestCase):
    def test_every_static_and_variable_binary_inherits_family_extents(self):
        c = contract(dict(brief(weights=[400, 700]), vertical_metrics=dict(ascender=780, descender=-220, line_gap=35)))
        masters = {str(w): drawing_set(c, full=True, w=w) for w in c["weights"]}
        masters["700"]["glyphs"]["ל"]["contours"][0]["segments"][2][2] = 1050
        files, _ = compile_family(masters, c)
        for name, raw in files.items():
            with self.subTest(name=name), TTFont(BytesIO(raw)) as f:
                self.assertEqual((f["hhea"].ascent, f["hhea"].descent, f["hhea"].lineGap), (780, -220, 35))
                self.assertEqual(f["OS/2"].sTypoLineGap, 35)
                self.assertTrue(f["OS/2"].fsSelection & (1 << 7))
                self.assertEqual(f["OS/2"].usWinAscent, 1050)

    def test_anchored_mark_is_inside_default_family_extents(self):
        d = shelf_controls.drawing()
        d["glyphs"]["ד"]["anchors"] = {"high": [140, 1000]}
        d["glyphs"]["ׁ"] = deepcopy(d["glyphs"]["ו"])
        d["glyphs"]["ׁ"]["anchors"] = {"_high": [0, 100]}
        ufo = materialize(d, "Marks")
        self.assertEqual(ufo.info.openTypeOS2WinAscent, 1550)
        apply_family_metrics([ufo], {"vertical_metrics": {"ascender": 800, "descender": -200, "line_gap": 10}})
        self.assertEqual(ufo.info.openTypeOS2WinAscent, 1550)

    def test_stacked_marks_and_prebuild_editables_share_metrics(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from ufoLib2 import Font
        from fontstudio.project_files import write_editable_sources

        c = contract(brief(weights=[400, 700]))
        d = shelf_controls.drawing()
        d["glyphs"]["ד"]["anchors"] = {"top": [200, 690]}
        mark = dict(width=0, origin="Synthetic dot", contours=[dict(id="dot", segments=[
            ["M", -10, 0], ["L", 10, 0], ["L", 0, 60], ["Z"]])])
        d["glyphs"]["ֹ"] = dict(mark, anchors={"_top": [0, 0], "stack": [0, 200]})
        d["glyphs"]["ׄ"] = dict(mark, anchors={"_stack": [0, 0]})
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            write_editable_sources({"contract": c, "masters": {"400": shelf_controls.drawing(), "700": d}}, folder)
            for w in (400, 700):
                font = Font.open(folder / f"Weight{w}.ufo", lazy=False)
                self.assertEqual(font.info.openTypeOS2WinAscent, 950)
                self.assertEqual(font.info.ascender, 950)

    def test_invalid_metric_cannot_enter_contract(self):
        for bad in ({"ascender": 0, "descender": -100, "line_gap": 0},
                    {"ascender": 800, "descender": 200, "line_gap": 0},
                    {"ascender": 800, "descender": -200, "line_gap": True}):
            with self.assertRaisesRegex(ValueError, "INVALID_VERTICAL_METRICS"):
                contract(dict(brief(), vertical_metrics=bad))


class VariableFontMetadata(unittest.TestCase):
    def test_source_and_binary_share_named_weights_and_hebrew_family_identity(self):
        from fontTools.designspaceLib import DesignSpaceDocument
        from fontstudio.build import style_name

        c = brief(weights=(400, 700))
        c.update(instances=[550], family="כיול")
        sources = {}
        files, _ = compile_family({str(w): drawing_set(c, full=True, w=w) for w in c["weights"]},
                                  c, source_files=sources)
        designspace = DesignSpaceDocument.fromstring(sources["Family.designspace"])
        expected = [400, 550, 700]
        self.assertEqual([i.location["Weight"] for i in designspace.instances], expected)
        self.assertEqual([label.userValue for label in designspace.axes[0].axisLabels], expected)
        for extension in ("ttf", "woff2"):
            font = TTFont(BytesIO(files["Font-Variable." + extension]))
            names = font["name"]
            self.assertEqual(names.getBestFamilyName(), c["family"] + " Variable")
            self.assertEqual(names.getDebugName(4), c["family"] + " Variable Regular")
            self.assertEqual(names.getDebugName(13), c["license"])
            self.assertEqual([i.coordinates["wght"] for i in font["fvar"].instances], expected)
            values = font["STAT"].table.AxisValueArray.AxisValue
            self.assertEqual([(v.Value, names.getDebugName(v.ValueNameID)) for v in values],
                             [(w, style_name(w)) for w in expected])
            self.assertTrue(values[0].Flags & 2)
            self.assertEqual(values[0].LinkedValue, 700)
        instance = TTFont(BytesIO(files["Font-550.otf"]))
        self.assertEqual(instance["name"].getBestFamilyName(), c["family"])
        self.assertTrue(instance["CFF "].cff.fontNames[0].isascii())
        self.assertNotEqual(instance["name"].getDebugName(6), names.getDebugName(6))
