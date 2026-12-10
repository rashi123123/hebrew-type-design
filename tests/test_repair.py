"""A bounded proposal uses the current drawing, actual compiled evidence and exact proof consent."""

from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

import studio
from benchmarks.studies.drawings import contract_for, design
from benchmarks.studies.evaluate import bearing_study, request_for
from fontstudio import repair, state
from fontstudio.checks import encode, sha
from fontstudio.knowledge import select_cases
from tests.studio_fixture import Session


class RepairTests(unittest.TestCase):
    def setUp(self):
        self.scratch = TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.folder = Path(self.scratch.name).resolve() / "study"

    def completed_controls(self):
        c = contract_for("book")
        c.update(route="Quick", controls="בדוכרמ", words=["רוב","ברכה"], weights=[400])
        s = Session(self.folder,c)
        s.approvals()
        with closing(state.connect(s.root)) as db:
            old = state.snapshot(db, s.ctx["head"])["masters"]["400"]
        new = deepcopy(old)
        study = design("book")
        new["tokens"] = study["tokens"]
        new["glyphs"]["ה"] = study["glyphs"]["ה"]
        p = s.send("propose",dict(weight=400,drawing=new,reason="Add he for a synthetic proof"))
        s.send("apply",dict(proposal=p["proposal"],accept=p["affected"],actor="Fixture",evidence="Test input"))
        return s, new

    def command(self, *args, payload=None):
        command = [sys.executable, studio.__file__, *map(str,args)]
        result = subprocess.run(command, input=json.dumps(payload or {}), capture_output=True, text=True, check=True)
        return json.loads(result.stdout)

    def test_cli_exact_proof_then_apply_without_rewriting_other_glyphs(self):
        s, new = self.completed_controls()
        info = self.command("repair-plan",s.root)
        target = next(t for t in info["targets"] if t["case"] == "he-detached-leg")
        req = dict(source=info["source"],font_hash=info["font_hash"],target=target["target_id"],
                   handle={"token":"leg_lift"},limit_fu=128,budget=8)
        flags = ["--project",s.ctx["project"],"--head",s.ctx["head"],"--request",uuid4().hex]
        result = self.command("repair",s.root,*flags,payload=dict(weight=400,search=req))
        s.ctx.update(head=result["head"])
        impact = self.command("impact",s.root,"--include-private")
        html = Path(impact["before_after"]).read_bytes()
        self.assertEqual(sha(html),impact["reviewed_proof"])
        import base64
        import re
        model = json.loads(base64.b64decode(re.search(rb'data-model="([^"]+)"', html)[1]))
        self.assertEqual(model["assets"]["After"]["hash"], impact["repair"]["chosen"]["font_hash"])
        self.assertEqual(model["assets"]["Before"]["hash"], impact["repair"]["before_hash"])
        self.assertEqual(impact["affected"],["ה"])
        data = dict(proposal=result["proposal"],actor="Fixture",evidence="Synthetic decision to apply the displayed candidate",accept=["ה"])
        with self.assertRaisesRegex(ValueError,"PROOF_APPROVAL"):
            s.send("apply",dict(data,reviewed_proof="other"))
        with self.assertRaises(ValueError):
            s.send("apply",dict(data,reviewed_proof=impact["reviewed_proof"],evidence="not approved"))
        s.send("apply",dict(data,reviewed_proof=impact["reviewed_proof"]))
        with closing(state.connect(s.root)) as db:
            project = state.snapshot(db,s.ctx["head"])
        current = project["masters"]["400"]
        self.assertEqual(sha(encode(current)),impact["candidate_source"])
        self.assertEqual(project["locked"],list(s.c["controls"]))
        self.assertEqual(current["glyphs"]["ב"],new["glyphs"]["ב"])

    def test_advance_invalidates_repair_and_rejection_retains_baseline(self):
        s,d = self.completed_controls()
        req = request_for(d,s.c,400,"he-detached-leg",{"token":"leg_lift"},128)
        p = s.send("repair",dict(weight=400,search=req))
        proof = self.command("impact",s.root)["reviewed_proof"]
        s.send("advance",dict(next="SPACING_AND_SUPPORT",evidence="Synthetic next stage"))
        with self.assertRaisesRegex(ValueError,"STALE_REPAIR"):
            s.send("apply",dict(proposal=p["proposal"],reviewed_proof=proof,actor="Fixture", evidence="Synthetic approval",accept=["ה"]))
        s.send("reject-repair",dict(proposal=p["proposal"],reviewed_proof=proof,actor="Fixture",reason="Discard stale proposal"))
        p = s.send("repair",dict(weight=400,search=req))
        q = self.command("impact",s.root)
        s.send("reject-repair",dict(proposal=p["proposal"],reviewed_proof=q["reviewed_proof"],actor="Fixture",reason="Retain this drawing"))
        with closing(state.connect(s.root)) as db:
            state_after = state.snapshot(db,s.ctx["head"])
        self.assertIsNone(state_after["proposal"])
        self.assertEqual(state_after["masters"]["400"],d)

    def test_preapproval_lock_stale_hash_budget_and_inconclusive(self):
        s = Session(self.folder)
        with self.assertRaisesRegex(ValueError,"INVALID_STAGE"):
            s.send("repair",{})
        d,c = design("book"),contract_for("book")
        req = request_for(d,c,400,"he-detached-leg",{"token":"leg_lift"},128)
        for invalid, expected in [(dict(req,source="bad"), "STALE_REPAIR"),(dict(req,font_hash="bad"), "STALE_REPAIR"),
                                  (dict(req,limit_fu=129),"BUDGET"),(dict(req,budget=9),"BUDGET")]:
            with self.assertRaisesRegex(ValueError,expected):
                repair.search(d,c,400,invalid)
        with self.assertRaisesRegex(ValueError,"GLYPH_LOCKED"):
            repair.search(d,c,400,req,["ה"])
        candidate, record, fonts = repair.search(d,c,400,dict(req,budget=1))
        self.assertIsNone(candidate)
        self.assertIsNone(fonts)
        self.assertEqual(record["status"],"inconclusive")
        self.assertEqual(len(record["trials"]),1)

    def test_manual_case_exception_and_filtered_knowledge(self):
        d,c = design("book"),contract_for("book")
        req = request_for(d,c,400,"counter-opening",{},32)
        self.assertEqual(repair.search(d,c,400,req)[1]["status"],"manual_review")
        retained = repair.search(d,c,400,dict(req,exception="Taper joins the stem deliberately."))[1]
        self.assertEqual(retained["status"],"retained_exception")
        self.assertFalse(retained["trials"])
        self.assertEqual([case["id"] for case in select_cases(c,"ה",["HE_LEG_CLEARANCE"],"humanist")],["he-detached-leg"])
        self.assertEqual(select_cases(c,"א",["HE_LEG_CLEARANCE"]),[])
        self.assertEqual(select_cases(c,"ה",["HE_LEG_CLEARANCE"],"unmatched"),[])

    def test_bearing_precedes_pair_and_preserves_unaffected_spacing(self):
        data = bearing_study()
        chosen = data["result"]["chosen"]
        self.assertGreater(data["proposed_advance_fu"],300)
        self.assertEqual(len({c["neighbor"] for c in chosen["evidence"]["contexts"]}),3)
        self.assertTrue(any(trial["collateral"] for trial in data["collateral_case"]["trials"]))
        self.assertFalse(data["collateral_case"]["chosen"]["collateral"])
        self.assertEqual(data["result"]["target"]["glyphs"],["ר"])
        for summary,doc in ((data["result"]["target"],data["result"]["before_document"]),
                            (chosen,data["result"]["candidate_document"])):
            digest, path = summary["proof_ref"].removeprefix("sha256:").split("#")
            self.assertEqual(digest,sha(encode(doc)))
            value=doc
            for key in path.strip("/").split("/"):
                value=value[key]
            self.assertEqual(value,summary["evidence"])

    def test_pair_adjustment_is_suppressed_until_repeated_bearing_is_fixed(self):
        d,c=design("sign"),contract_for("sign")
        c["words"]=["הדר","ברכה","דבר"]
        d["glyphs"]["ר"]["width"]=300
        info=repair.plan(d,c,400)
        self.assertTrue(any(t["rule"]=="REPEATED_TIGHT_BEARING" for t in info["targets"]))
        self.assertFalse(any(t["rule"]=="TIGHT_PAIR" and t["glyphs"]==["ב","ר"] for t in info["targets"]))

    def test_failed_search_cannot_displace_pending_unrelated_proposal(self):
        s,d = self.completed_controls()
        manual = deepcopy(d)
        manual["glyphs"]["ה"]["width"] += 2
        prior = s.send("propose",dict(weight=400,drawing=manual,reason="Pending independent spacing edit"))
        with self.assertRaisesRegex(ValueError,"PENDING_PROPOSAL"):
            s.send("repair",dict(weight=400,search={}))
        with closing(state.connect(s.root)) as db:
            self.assertEqual(state.pointer(db,"main")["head"],prior["head"])
            self.assertEqual(state.snapshot(db,prior["head"])["proposal"],prior["proposal"])

    def test_equal_counts_at_different_locations_or_different_words_detect_regression(self):
        f=dict(severity="block",rule_id="CONTACT",scope="ש",glyphs=["ש"],proof_ref="sha256:X#/layouts/ש/0",evidence={"x":2})
        def signature(row):
            return repair.family_blockers({"Font.ttf":[{"weight":400,"findings":[row]}]})
        before=signature(f)
        self.assertEqual(before,signature(dict(f,proof_ref="sha256:Y#/layouts/ש/0")))
        for moved in [dict(f,scope="שש"),dict(f,evidence={"x":3}),dict(f,proof_ref="sha256:X#/layouts/ש/1")]:
            self.assertTrue(signature(moved)-before)

    def test_family_compiler_failure_retains_sources_for_manual_review(self):
        from unittest.mock import patch
        from tests.studio_fixture import drawing_set
        s,d = self.completed_controls()
        full = drawing_set(s.c,full=True)
        full.update(d, glyphs={**full["glyphs"],**d["glyphs"]})
        p=s.send("propose",dict(weight=400,drawing=full,reason="Complete declared coverage in test"))
        s.send("apply",dict(proposal=p["proposal"],accept=p["affected"],actor="Fixture",evidence="Test edit"))
        req=request_for(full,s.c,400,"he-detached-leg",{"token":"leg_lift"},128)
        with patch("fontstudio.build.compile_family",side_effect=ValueError("fixture-only compiler failure")):
            result=s.send("repair",dict(weight=400,search=req))
        self.assertEqual(result["status"],"manual_review")
        self.assertIsNone(result["proposal"])
        with closing(state.connect(s.root)) as db:
            snap=state.snapshot(db,s.ctx["head"])
            self.assertEqual(snap["masters"]["400"],full)
            self.assertEqual(json.loads(state.object_get(db,result["repair"]))["family_validation"],"compiler_failed")
