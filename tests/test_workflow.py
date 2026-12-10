"""Review, evidence and handoff behavior through the public command dispatcher."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from functools import partial
from pathlib import Path
from unittest.mock import patch

import studio
from fontstudio import stages, state, workflow
from fontstudio.review import plan
from tests.studio_fixture import Session, brief, drawing_set


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "design"

    def session(self, route="Quick"):
        return Session(self.root, dict(brief(), route=route))

    def record_review(self, s, direction, role="critic", **change):
        with closing(state.connect(s.root)) as db:
            snapshot = state.snapshot(db, s.ctx["head"])
        target = plan(snapshot, s.ctx)["targets"][direction]
        fields = dict(role=role, execution="single_agent", reviewer="Fixture reviewer",
                      direction=direction, proof=target["proof"], artifact=target["artifact"],
                      word="סדר", size_px=18, glyphs=["ד"], observation="Short roof at 18 px",
                      severity="recommendation", remediation="Enlarge the right roof projection",
                      render_evidence="Synthetic visual-record fixture only")
        return s.send("review", dict(fields, **change))

    def test_balanced_and_professional_review_cycles(self):
        s = self.session("Professional")
        for key in "ABC":
            s.send("sketch", dict(direction=key, drawing=drawing_set(s.c, key)))
            with self.assertRaisesRegex(ValueError, "SAME_REVIEWER_RUN"):
                self.record_review(s, key, execution="separate_agent", designer_run="same", reviewer_run="same")
            with self.assertRaisesRegex(ValueError, "STALE_PROOF"):
                self.record_review(s, key, artifact="0"*64)
            self.record_review(s, key)
            s.send("sketch", dict(direction=key, drawing=drawing_set(s.c, key, 1)))
        with self.assertRaisesRegex(ValueError, "REVIEW_REVISED_PROOF"):
            s.send("present")
        for key in "ABC":
            self.record_review(s, key)
        proof = s.send("present")["proof"]
        with self.assertRaisesRegex(ValueError, "INVALID_STAGE"):
            s.send("route", {"route": "Quick"})
        with self.assertRaisesRegex(ValueError, "INVALID_STAGE"):
            s.send("approve")
        choice = dict(actor="Simulated reader", evidence="Test assertion", decision="Choose these test controls")
        s.send("choose", dict(choice, direction="A", proof=proof))
        s.send("sketch", dict(direction="A", drawing=drawing_set(s.c, "A", 2)))
        with self.assertRaisesRegex(ValueError, "REVIEW_REVISED_PROOF"):
            s.send("present")
        self.record_review(s, "A", severity="block")
        with self.assertRaisesRegex(ValueError, "REVISE_BLOCKED_PROOF"):
            s.send("present")
        s.send("sketch", dict(direction="A", drawing=drawing_set(s.c, "A", 3)))
        self.record_review(s, "A")
        final = s.send("present")["proof"]
        with self.assertRaisesRegex(ValueError, "STALE_PROOF"):
            s.send("approve", dict(choice, proof=proof))
        s.send("approve", dict(choice, proof=final))
        with closing(state.connect(s.root)) as db:
            snapshot = state.snapshot(db, s.ctx["head"])
        self.assertEqual(len(snapshot["decisions"]), 2)
        self.assertTrue(all(r["execution"] == "single_agent" for r in snapshot["reviews"]))
        self.assertNotIn("observation", json.dumps(plan(snapshot, s.ctx)))
        self.assertEqual(snapshot["stage"], stages.PRODUCTION[0])

    def test_balanced_requires_observation_followed_by_outline_change(self):
        s = self.session("Balanced")
        s.sketches()
        with self.assertRaisesRegex(ValueError, "REVIEW_THEN_REVISE"):
            s.send("present")
        for key in "ABC":
            self.record_review(s, key)
            s.send("sketch", dict(direction=key, drawing=drawing_set(s.c, key, 2)))
        self.assertEqual(s.send("present")["stage"], stages.SELECT)

    def test_revise_only_requested_direction_and_keep_earlier_proofs(self):
        s = self.session()
        s.sketches()
        proof = s.send("present")["proof"]
        self.record_review(s, "B", severity="block")
        choice = dict(actor="Fixture", evidence="Synthetic test", decision="Choose this test proof")
        with self.assertRaisesRegex(ValueError, "REVISE_BLOCKED_PROOF"):
            s.send("choose", dict(choice, proof=proof, direction="B"))
        s.send("reopen", dict(mode="revise-directions", proof=proof, directions=["B"], note="Open bet"))
        with self.assertRaisesRegex(ValueError, "REQUESTED_REVISIONS_REQUIRED"):
            s.send("present")
        s.send("sketch", dict(direction="B", drawing=drawing_set(s.c, "B", 2)))
        self.assertNotEqual(s.send("present")["proof"], proof)
        with closing(state.connect(s.root)) as db:
            snap = state.snapshot(db, s.ctx["head"])
            self.assertEqual([len(snap["rounds"][k]) for k in "ABC"], [2,3,2])
            self.assertEqual(snap["reviews"][-1]["proof"], proof)

    def test_one_glyph_change_cannot_disguise_a_duplicate_direction(self):
        s = self.session()
        for key in "ABC":
            for rev in (0, 1):
                d = drawing_set(s.c, key if key != "C" else "A", rev)
                if key == "C":
                    d["glyphs"]["ד"] = drawing_set(s.c, "C", rev)["glyphs"]["ד"]
                    d["reason"] = "Only dalet differs"
                s.send("sketch", dict(direction=key, drawing=d))
        with self.assertRaisesRegex(ValueError, "INDISTINCT_DIRECTIONS"):
            s.send("present")

    def test_private_static_workflow_sources_build_and_separate_handoff(self):
        s = self.session()
        s.approvals()
        full = drawing_set(s.c, rev=2, full=True)
        prop = s.send("propose", dict(weight=400, drawing=full, reason="Finish calibration coverage"))
        s.send("apply", dict(proposal=prop["proposal"], accept=prop["affected"], actor="Fixture", evidence="Test input"))
        for stage in (stages.PRODUCTION[1], stages.PRODUCTION[-1]):
            s.send("advance", dict(next=stage, evidence="Simulated stage evidence"))
        out = s.send("build")
        self.assertEqual(set(out["files"]), {"Font.ttf", "Font.otf", "Font.woff2"})
        self.assertEqual(s.send("build")["build"], out["build"])
        with self.assertRaisesRegex(ValueError, "INVALID_STAGE"):
            s.send("package", dict(build=out["build"], recipient="Test recipient", action="deliver"))
        with patch("fontstudio.toolcheck.check_file", return_value={"status":"unavailable"}):
            checked = s.send("check-tools", dict(build=out["build"], tools=["ots"]))
        self.assertFalse(checked["status"]["ots"])
        with closing(state.connect(s.root)) as db:
            snap = state.snapshot(db, s.ctx["head"])
            from fontstudio.toolcheck import verify_professional
            snap["contract"]["route"] = "Professional"
            with self.assertRaisesRegex(ValueError, "COMPATIBILITY_REQUIRED"):
                verify_professional(db, snap)
        s.send("review-metadata", dict(build=out["build"], actor="Fixture", evidence="Reviewed synthetic metadata"))
        with self.assertRaisesRegex(ValueError, "FONT_FILES_NOT_AUTHORIZED"):
            s.send("attest", {"font_files_authorized": False})
        s.send("attest", dict(build=out["build"], manifest=out["files"], actor="Fixture", role="Test",
               date="2026-01-01", rights_holder="Fixture", rights_basis="Original test shape",
               name_search="Test name", recipient="Test recipient", action="deliver",
               permission="Deliver this synthetic archive to the test recipient", font_files_authorized=True,
               evidence="Simulated authorization", license_hash=studio.sha((s.c["license"]+"\n").encode()),
               embedding=0, open_issues=[]))
        with self.assertRaisesRegex(ValueError, "HANDOFF_SCOPE_MISMATCH"):
            s.send("package", dict(build=out["build"], recipient="Someone else", action="deliver"))
        s.send("package", dict(build=out["build"], recipient="Test recipient", action="deliver"))

    def test_restart_cli_keeps_private_notes_local_and_requests_idempotent(self):
        s = self.session()
        ctx = dict(s.ctx, request="once")
        args = (s.root, ctx, "route", {"route":"Quick"}, partial(workflow.handle, "route"))
        self.assertEqual(state.mutate(*args), state.mutate(*args))
        with self.assertRaisesRegex(ValueError,"REQUEST_CONFLICT"):
            state.mutate(s.root, ctx, "route", {"route":"Balanced"}, partial(workflow.handle,"route"))
        cli = [sys.executable, str(Path(studio.__file__)), "resume", str(self.root)]
        result = subprocess.run(cli, check=True, capture_output=True, encoding="utf-8")
        self.assertNotIn("brief", json.loads(result.stdout))
        self.assertNotIn(s.c["brief"], result.stdout)
        (self.root / "comparison.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "EXTERNAL_DATA"):
            state.connect(self.root)

    @unittest.skipUnless(os.name == "nt", "Windows security descriptors")
    def test_new_output_can_be_read_as_private_owner(self):
        from fontstudio.private_io import read_private, save_output, windows_private
        project = self.session().root
        file = Path(save_output(project, "sample.json", b"{}"))
        self.assertEqual(read_private(file), "{}")
        windows_private(project / state.DB)

    @unittest.skipUnless(os.name == "posix", "POSIX access bits")
    def test_read_only_privacy_regression(self):
        from fontstudio.private_io import read_private
        local = self.root.parent / "input"
        local.write_text("synthetic")
        local.chmod(0o644)
        with self.assertRaises(ValueError):
            read_private(local)
        local.chmod(0o600)
        self.assertEqual(read_private(local), "synthetic")
