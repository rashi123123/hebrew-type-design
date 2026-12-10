import importlib.util
import sqlite3
import subprocess
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fontTools.ttLib import TTFont
from fontstudio.build import compile_family
from fontstudio.checks import encode, sha
from fontstudio.state import SCHEMA, object_put
from fontstudio.toolcheck import REPORT_VERSION, TOOLS, check_file, family_styles, validator_bytes, verify_professional
from tests.studio_fixture import brief, drawing_set


class CompatibilityGateTests(unittest.TestCase):
    def test_all_tools_all_artifacts_and_no_blanket_override(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript(SCHEMA)
        files = {n: object_put(db, n.encode()) for n in ("Font.ttf", "Font.woff2")}
        build = object_put(db, encode({"files": files}))
        project = dict(contract={"route": "Professional"}, build=build)
        with self.assertRaisesRegex(ValueError, "RUN_COMPATIBILITY"):
            verify_professional(db, project)
        report = dict(version=REPORT_VERSION, build=build, family_styles=dict(status="pass", files=files), tools={tool: {
            n: dict(status="not_applicable" if tool == "webfont" and n.endswith(".ttf") else "pass",
                    artifact_hash=h) for n, h in files.items()} for tool in TOOLS})
        def check():
            project["compatibility"] = object_put(db, encode(report))
            verify_professional(db, project, {"assessment": "free text"})
        check()
        row = report["tools"]["fontbakery"]["Font.woff2"]
        for status in ["unavailable", "not_run", "not_applicable", "fail"]:
            row["status"] = status
            with self.assertRaisesRegex(ValueError, "COMPATIBILITY_REQUIRED"):
                check()
        row.update(status="pass", artifact_hash=files["Font.ttf"])
        with self.assertRaisesRegex(ValueError, "COMPATIBILITY_REQUIRED"):
            check()
        report["version"] = 1
        with self.assertRaisesRegex(ValueError, "RERUN_LEGACY"):
            check()

    @unittest.skipUnless(importlib.util.find_spec("fontbakery"), "external FontBakery not installed")
    def test_style_checks_run_for_opaque_filenames_and_sibling_duplicates_fail(self):
        c = brief()
        files, _ = compile_family({"400":drawing_set(c, full=True)}, c)
        original = files["Font.ttf"]
        survey = family_styles({"Font.ttf":original})
        self.assertEqual(survey["status"], "pass", survey)
        rows = survey["groups"][".ttf"]["checks"]
        self.assertTrue(any(r["check_id"] == "opentype/fsselection" and r["level"] == "PASS" for r in rows))
        duplicate = family_styles({"Font-400.ttf":original, "Font-550.ttf":original})
        self.assertEqual(duplicate["status"], "fail")
        self.assertTrue(any(r["check_id"] == "opentype/family/bold_italic_unique_for_nameid1"
                            and r["level"] == "FAIL" for r in duplicate["groups"][".ttf"]["checks"]))

    def test_heavy_delivery_elbows_and_variable_family_length(self):
        from benchmarks.release import family
        from fontstudio.build import style_name
        c, masters = family("book-delivery")
        files, reports = compile_family(masters, c)
        self.assertFalse([f for rows in reports.values() for sample in rows
                          for f in sample["findings"] if f["severity"] == "block"])
        with TTFont(BytesIO(files["Font-Variable.ttf"])) as variable:
            family_name = variable["name"].getBestFamilyName()
            self.assertEqual(family_name, "Courtyard Reading VF")
            self.assertLessEqual(len(family_name + " " + style_name(650)), 31)
        with TTFont(BytesIO(files["Font-650.ttf"])) as heavy:
            for ch in "יסת":
                glyph = heavy["glyf"][heavy.getBestCmap()[ord(ch)]]
                coordinates = list(glyph.coordinates)
                start = 0
                edges = []
                for end in glyph.endPtsOfContours:
                    points = coordinates[start:end+1]
                    edges.extend(tuple(sorted((point, points[i-1]))) for i, point in enumerate(points))
                    start = end + 1
                self.assertEqual(len(edges), len(set(edges)), ch)

    def test_browser_timeout_fails_for_the_original_artifact(self):
        c = brief()
        files, _ = compile_family({"400": drawing_set(c, full=True)}, c)
        raw = files["Font.woff2"]
        with TemporaryDirectory() as directory:
            path = Path(directory) / "Font.woff2"
            path.write_bytes(raw)
            with patch("fontstudio.toolcheck.run_cli", side_effect=subprocess.TimeoutExpired("browser", 120)):
                row = check_file("webfont", raw, path, c["sizes"], "סדר", words=["סדר"], companion=files["Font.ttf"])
        self.assertEqual(row["status"], "fail")
        self.assertEqual(row["artifact_hash"], sha(raw))

    def test_delivery_whitespace_pitch_and_deterministic_web_decode(self):
        c = brief(["english-basic"])
        files, _ = compile_family({"400": drawing_set(c, full=True)}, c)
        web = files["Font.woff2"]
        decoded = validator_bytes(web, True)
        self.assertEqual(decoded, validator_bytes(web, True))
        for raw in [decoded, files["Font.ttf"], files["Font.otf"]]:
            with TTFont(BytesIO(raw)) as f:
                self.assertIn(0xA0, f.getBestCmap())
                self.assertEqual(f["hmtx"][f.getBestCmap()[32]], f["hmtx"][f.getBestCmap()[160]])
                self.assertTrue(f["post"].isFixedPitch)
                if "glyf" in f:
                    self.assertIn("SCANTYPE[ ]", str(f["prep"].program.getAssembly()))
        with TemporaryDirectory() as directory:
            path = Path(directory) / "Font.woff2"
            path.write_bytes(web)
            with patch("fontstudio.toolcheck.bakery", return_value={"status":"pass"}):
                row = check_file("fontbakery", web, path, [18], "א")
            self.assertEqual((row["validator_input_hash"], row["artifact_hash"]), (sha(decoded), sha(web)))
            self.assertEqual(check_file("webfont", web, path, [18], "א", words=["אב"])["status"], "not_run")
            path.write_bytes(b"invalid")
            self.assertEqual(check_file("webfont", web, path, [18], "א")["status"], "fail")
