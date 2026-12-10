"""Rebuild the committed kit twice, install it in a clean local host and use it offline."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from host import install
from rebuild import archive_bytes, committed_files


def check(wheels):
    commit = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
    files = committed_files(ROOT, commit)
    raw = archive_bytes(files)
    assert raw == archive_bytes(committed_files(ROOT, commit))
    digest = hashlib.sha256(raw).hexdigest()
    with TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        package = folder / "studio.zip"
        package.write_bytes(raw)
        with ZipFile(package) as archive:
            assert set(archive.namelist()) == set(files)
        kit = install("codex", folder, package, digest, True)
        for name, data in files.items():
            assert (kit / name).read_bytes() == data
        env_dir = folder / "clean-runtime"
        env = dict(os.environ, PIP_NO_INDEX="1", PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
        env.pop("PYTHONPATH", None)
        def run(*cmd):
            return subprocess.check_output(cmd, cwd=kit, env=env, text=True, stderr=subprocess.STDOUT)
        run(sys.executable, "install.py", str(env_dir), "--wheelhouse", str(wheels.resolve()), "--confirm")
        runtime = env_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        assert json.loads(run(runtime, "studio.py", "doctor", "--check"))["ok"]
        project = folder / "shelf"
        run(runtime, "-m", "examples.compare_directions", str(project))
        guide = json.loads(run(runtime, "studio.py", "design-guide", str(project), "--glyphs", "ה"))
        assert guide["cases"] and guide["glyphs"]
        for case in guide["cases"]:
            if "study" in case:
                file, anchor = case["study"]["proof"].split("#")
                assert f'id="{anchor}"' in (kit / file).read_text(encoding="utf-8")
                assert (kit / case["study"]["editable_source"]).is_file()
        run(runtime, "-S", "studio.py", "intake", "אותיות פתוחות לשלט")
        original_head = json.loads(run(runtime, "studio.py", "status", str(project)))["head"]
        diagnostic = json.loads(run(runtime, "studio.py", "diagnostic", str(project)))
        assert Path(diagnostic["path"]).is_file()
        study = json.loads(run(runtime, "studio.py", "reader-study", str(project), "--seed", "97"))
        assert Path(study["reader"]).is_file() and Path(study["administrator_key"]).is_file()
        assert json.loads(run(runtime, "studio.py", "status", str(project)))["head"] == original_head
        assert (kit / "THIRD-PARTY-NOTICES.md").stat().st_size and (kit / "ui-fonts/OFL.txt").stat().st_size
    print(json.dumps(dict(commit=commit, members=len(files), zip_sha256=digest, install="pass",
                          offline_commands=["doctor", "examples.compare_directions", "design-guide", "diagnostic", "reader-study"])))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheelhouse", type=Path)
    check(parser.parse_args().wheelhouse)
