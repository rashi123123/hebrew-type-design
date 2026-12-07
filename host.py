"""Preview or install a reviewed standalone archive in one local host discovery directory."""

import argparse
import io
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from fontstudio.checks import require, sha
from fontstudio.private_io import unlinked
from fontstudio.runtime import HOST_DIRECTORIES


def _validated_members(archive):
    members = archive.infolist()
    require(len(members) <= 100 and sum(m.file_size for m in members) <= 2_000_000, "ARCHIVE_SIZE")
    require(
        {"studio.py", "SKILL.md", "LICENSE", "dependencies.json"} <= set(archive.namelist()),
        "NOT_STUDIO_ARCHIVE",
    )
    seen = set()
    for m in members:
        name = m.filename
        require(
            not set(name.split("/")).intersection({"", ".", ".."})
            and not any(c in name for c in "\\:\x00")
            and name.casefold() not in seen
            and (m.external_attr >> 16) & 0o170000 != 0o120000,
            "INVALID_MEMBER",
        )
        seen.add(name.casefold())
    return members


def install(host, workspace, archive, expected, confirm):
    workspace = workspace.absolute()
    unlinked(workspace)
    require(workspace.is_dir(), "LOCAL_WORKSPACE_REQUIRED")
    dest = workspace / HOST_DIRECTORIES[host] / "skills" / "hebrew-type-design"
    unlinked(dest)
    require(not dest.exists(), "SKILL_EXISTS")
    raw = archive.read_bytes()
    require(sha(raw) == expected, "ARCHIVE_HASH_MISMATCH")
    with ZipFile(io.BytesIO(raw)) as z:
        members = _validated_members(z)
        print(dest)
        if confirm:
            dest.parent.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=dest.parent) as tmp:
                stage = Path(tmp) / "skill"
                stage.mkdir()
                for member in members:
                    path = stage / member.filename
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(z.read(member))
                os.rename(stage, dest)
    return dest


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("host", choices=HOST_DIRECTORIES)
    p.add_argument("workspace", type=Path)
    p.add_argument("archive", type=Path)
    p.add_argument("--sha256", required=True)
    p.add_argument("--confirm", action="store_true")
    args = p.parse_args()
    install(args.host, args.workspace, args.archive, args.sha256, args.confirm)
