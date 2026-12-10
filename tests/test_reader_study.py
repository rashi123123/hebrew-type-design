"""Procedural checks only. Synthetic responses are never counted as human observations."""
import json
import unittest

from fontstudio import reader_study
from tests.studio_fixture import brief, drawing_set


class ReaderStudyTests(unittest.TestCase):
    def setUp(self):
        self.ctx = {"project":"p", "branch":"main", "head":"b"*64}
        self.contract = brief()
        self.drawings = {name:drawing_set(self.contract, key) for key,name in
                         (("A","SecretOne"), ("B","SecretTwo"))}

    def run_study(self, seed):
        return reader_study.create(self.ctx, self.contract, self.drawings, seed)

    def test_blind_replay_balanced_coverage_and_key_separation(self):
        ident, page, key_raw = self.run_study(77)
        self.assertEqual((ident,page,key_raw), self.run_study(77))
        other_id, _, other_key = self.run_study(78)
        self.assertNotEqual(ident, other_id)
        key = json.loads(key_raw)
        self.assertNotEqual(key["trials"], json.loads(other_key)["trials"])
        for secret in [*self.contract["words"], *self.drawings, self.contract["family"], "b"*64]:
            self.assertNotIn(secret.encode(),page)
        self.assertNotIn(b'@font-face',page)
        self.assertIn(b"connect-src 'none'",page)
        self.assertEqual(page.count(b'data-trial="'), len(key["trials"]))
        for word in self.contract["words"]:
            for size in self.contract["sizes"]:
                cases = [t for t in key["trials"] if t["text"] == word and t["size_px"] == size]
                self.assertEqual(sorted(t["task"] for t in cases), ["compare","transcribe","transcribe"])
                self.assertEqual({t["labels"][0] for t in cases if t["task"] == "transcribe"}, set(key["faces"]))

    def test_score_partial_binding_and_duplicate_rejection(self):
        ident, _, raw = self.run_study(77)
        key = json.loads(raw)
        trial = next(t for t in key["trials"] if t["task"] == "transcribe")
        response = {"version":1, "study_id":ident, "responses":[{"id":trial["id"], "answer":trial["text"]}]}
        report = reader_study.score(key,response)
        self.assertEqual(report["exact_nfc_transcriptions"], 1)
        self.assertEqual(report["unanswered"], len(key["trials"])-1)
        with self.assertRaisesRegex(ValueError, "STUDY_ID_MISMATCH"):
            reader_study.score(dict(key,seed=2),response)
        with self.assertRaisesRegex(ValueError, "INVALID_STUDY_TRIAL"):
            reader_study.score(key,dict(response,responses=response["responses"]*2))

    def test_single_drawing_transcription_and_duplicate_direction(self):
        self.drawings.pop("SecretTwo")
        _, _, raw = self.run_study(2)
        self.assertEqual({t["task"] for t in json.loads(raw)["trials"]},{"transcribe"})
        self.drawings["FakeSecond"] = self.drawings["SecretOne"]
        with self.assertRaisesRegex(ValueError,"DUPLICATE_STUDY_DRAWING"): self.run_study(2)
