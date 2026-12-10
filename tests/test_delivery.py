import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from examples.compare_directions import present
from fontstudio.build import compile_family
from fontstudio.checks import sha
from fontstudio.ui_font import FILENAMES
from rebuild import archive_bytes, committed_files
from tests.studio_fixture import brief, drawing_set

ROOT = Path(__file__).resolve().parents[1]


class DeliveryTests(unittest.TestCase):
    def test_compiled_family_is_byte_reproducible(self):
        c = brief(weights=(400, 700))
        c["instances"] = [550]
        masters = {str(w): drawing_set(c, full=True, w=w) for w in c["weights"]}
        sources1, sources2 = {}, {}
        one, _ = compile_family(masters, c, sources1)
        two, _ = compile_family(masters, c, sources2)
        self.assertEqual({k:sha(raw) for k,raw in one.items()}, {k:sha(raw) for k,raw in two.items()})
        self.assertEqual(sources1, sources2)
        self.assertEqual(len(one), 11)

    def test_shelf_demo_stops_at_first_human_decision(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp).resolve() / "shelf"
            evidence = present(project)
            self.assertEqual(evidence["stage"], "AWAITING_DIRECTION_APPROVAL")
            self.assertTrue(Path(evidence["comparison"]).is_file())
            for page in evidence["before_after"].values():
                self.assertTrue(Path(page).is_file())
            command = [sys.executable, str(ROOT/"studio.py"), "resume", str(project), "--include-private"]
            self.assertEqual(json.loads(subprocess.check_output(command))["decisions"], [])

    def test_committed_kit_rebuild_and_host_install(self):
        commit = subprocess.check_output(["git","-C",str(ROOT),"rev-parse","HEAD"],text=True).strip()
        files = committed_files(ROOT, commit)
        self.assertIn("kit-files.txt", files)
        self.assertFalse(any(n.startswith(("tests/",".github/workflows/")) for n in files))
        self.assertEqual({k:sha(files["ui-fonts/"+k]) for k in FILENAMES}, FILENAMES)
        self.assertFalse(any(n.endswith((".sqlite3", ".ttf", ".otf", ".zip")) for n in files))
        self.assertEqual({n for n in files if n.endswith(".woff2")},
                         {"ui-fonts/"+n for n in FILENAMES if n.endswith(".woff2")})
        raw = archive_bytes(files)
        self.assertEqual(raw, archive_bytes(dict(reversed(list(files.items())))))
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            archive=root/"kit.zip"
            subprocess.run([sys.executable,str(ROOT/"rebuild.py"),commit,sha(raw),str(archive)],check=True,
                           stdout=subprocess.PIPE)
            self.assertEqual(raw,archive.read_bytes())
            subprocess.run([sys.executable,str(ROOT/"host.py"),"codex",str(root),str(archive),
                            "--sha256",sha(raw),"--confirm"],check=True,stdout=subprocess.PIPE)
            installed=root/".agents"/"skills"/"hebrew-type-design"
            self.assertEqual(json.loads(subprocess.check_output([sys.executable,str(installed/"studio.py"),
                                                                 "doctor","--check"]))["ok"], True)
