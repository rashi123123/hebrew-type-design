import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fontstudio.drawing import contract
from fontstudio.stages import SELECT, review_interaction
from tests.studio_fixture import Session, brief, drawing_set


class QuickScope(unittest.TestCase):
    def test_short_path_requires_human_selection_and_a_new_refined_proof(self):
        for count in [1, 2]:
            with self.subTest(count=count), TemporaryDirectory() as tmp:
                c = dict(brief(), quick_directions=count)
                s = Session(Path(tmp).resolve() / "quick", c)
                for key in "AB"[:count]:
                    s.send("sketch", dict(direction=key, drawing=drawing_set(c, key)))
                first = s.send("present")
                self.assertEqual(review_interaction(SELECT, first["direction_options"])["options"], list("AB"[:count]))
                decision = dict(actor="Test operator", decision="Selected this test proof", evidence="Fixture event")
                with self.assertRaisesRegex(ValueError, "WRONG_DIRECTION"):
                    s.send("choose", dict(decision, direction="C", proof=first["proof"]))
                s.send("choose", dict(decision, direction="A", proof=first["proof"]))
                with self.assertRaisesRegex(ValueError, "REFINEMENT_REQUIRED"):
                    s.send("present")
                s.send("sketch", dict(direction="A", drawing=drawing_set(c, rev=2)))
                refined = s.send("present")["proof"]
                with self.assertRaisesRegex(ValueError, "STALE_PROOF"):
                    s.send("approve", dict(decision, proof=first["proof"]))
                s.send("approve", dict(decision, proof=refined))

    def test_opt_in_and_legacy_default(self):
        for route in ["Balanced", "Professional"]:
            with self.assertRaisesRegex(ValueError, "INVALID_QUICK_DIRECTIONS"):
                contract(dict(brief(), route=route, quick_directions=1))
        with TemporaryDirectory() as tmp:
            s = Session(Path(tmp).resolve() / "legacy")
            s.send("sketch", dict(direction="A", drawing=drawing_set(s.c)))
            with self.assertRaisesRegex(ValueError, "THREE_REVISED_DIRECTIONS_REQUIRED"):
                s.send("present")
