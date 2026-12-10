"""Render the fictional shelf brief through the normal studio CLI and stop at human selection."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from .shelf_controls import brief, drawing

STUDIO = Path(__file__).resolve().parents[1] / "studio.py"


def present(folder):
    def run(op, *args, data=None):
        command = [sys.executable, str(STUDIO), op, str(folder), *args]
        output = subprocess.run(command, input=json.dumps(data or {}, ensure_ascii=True),
                                capture_output=True, text=True, encoding="utf-8")
        if output.returncode:
            raise ValueError(f"{op}: {output.stderr.strip()}")
        return json.loads(output.stdout)

    ctx = run("new", data=brief())

    def edit(op, request, payload):
        nonlocal ctx
        ctx = run(op, "--project", ctx["project"], "--head", ctx["head"],
                  "--request", request, data=payload)

    for key in "ABC":
        for index, refined in enumerate((False, True), 1):
            edit("sketch", key+str(index), dict(direction=key, drawing=drawing(refined, key)))
    edit("present", "compare", {})
    return {"comparison": ctx["primary_review"], "stage": ctx["stage"], "before_after": {
        key: run("view", "--direction", key, "--round", "2", "--before-after")["path"]
        for key in "ABC"}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="New private folder outside a Git tree")
    print(json.dumps(present(parser.parse_args().folder.absolute()), ensure_ascii=False, indent=2))
