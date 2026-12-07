"""Show installation scope, then optionally install the exact wheels into a fresh venv."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.dont_write_bytecode = True

from fontstudio.runtime import (
    SKILL_DIRECTORY,
    dependencies,
    download_bytes,
    supported_python,
    target,
)
from fontstudio.ui_font import interface_directory, resource_dir, verified_files


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("venv", type=Path)
    p.add_argument("--confirm", action="store_true")
    p.add_argument("--wheelhouse", type=Path)
    p.add_argument(
        "--ui-fonts",
        type=Path,
        help="Local directory with the two verified IBM interface fonts and OFL.txt",
    )
    a = p.parse_args()
    try:
        ui = verified_files(a.ui_fonts or interface_directory())
    except (OSError, ValueError):
        p.exit(
            2, "Use the complete studio installation or pass the verified --ui-fonts DIRECTORY.\n"
        )
    platform_lock = target()
    if not platform_lock or not supported_python():
        p.exit(2, "Requires CPython 3.12 and a listed platform.\n")
    lock = SKILL_DIRECTORY / f"lock-{platform_lock}.txt"
    print(
        json.dumps(
            {
                "destination": str(a.venv),
                "wheels": lock.read_text().splitlines(),
                "bytes": download_bytes(dependencies(), platform_lock),
                "local_interface_files": list(ui),
                "source": "local wheels" if a.wheelhouse else "Python Package Index",
                "writes": "new private venv only; allow space for decompression",
            },
            indent=2,
        )
    )
    if not a.confirm:
        return
    if a.venv.exists() or a.venv.is_symlink():
        p.exit(2, "Choose a fresh environment directory.\n")
    import os

    os.umask(0o077)
    interpreter = Path(sys.executable).resolve()
    subprocess.run([str(interpreter), "-m", "venv", str(a.venv)], check=True)
    python = a.venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    index = (
        ["--no-index", "--find-links", str(a.wheelhouse)]
        if a.wheelhouse
        else ["--index-url", "https://pypi.org/simple"]
    )
    subprocess.run(
        [
            str(python),
            "-m",
            "pip",
            "--isolated",
            "--disable-pip-version-check",
            "install",
            "--no-cache-dir",
            "--only-binary=:all:",
            "--require-hashes",
            *index,
            "-r",
            str(lock),
        ],
        check=True,
    )
    subprocess.run([str(python), "-m", "pip", "check"], check=True)
    destination = resource_dir(a.venv)
    destination.mkdir(parents=True)
    for name, data in ui.items():
        (destination / name).write_bytes(data)
    subprocess.run([str(python), "-B", str(SKILL_DIRECTORY / "studio.py"), "doctor", "--check"], check=True)


if __name__ == "__main__":
    main()
