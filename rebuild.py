"""Rebuild a reviewed installation ZIP using only blobs from its Git commit."""

import argparse
from io import BytesIO
from pathlib import Path
import subprocess
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from fontstudio.checks import require, sha
from fontstudio.private_io import save_output


def archive_bytes(files):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, data in sorted(files.items()):
            entry = ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data, compress_type=ZIP_STORED)
    return stream.getvalue()


def committed_files(repository, commit):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(repository), *args])

    require(Path(git("rev-parse", "--show-toplevel").decode().strip()).resolve() == repository.resolve(),
            "USE_STANDALONE_REPOSITORY_ROOT")
    require(git("rev-parse", "HEAD").decode().strip() == commit, "COMMIT_MISMATCH")
    root_names = set(git("ls-tree", "--name-only", "-z", commit).split(b"\0"))
    require({b"SKILL.md", b"studio.py", b"ui-fonts"} <= root_names, "USE_STANDALONE_REPOSITORY_ROOT")
    entries = git("ls-tree", "-r", "-z", commit).split(b"\0")[:-1]
    files = {}
    for entry in entries:
        header, path = entry.split(b"\t", 1)
        mode, kind, oid = header.split()
        require(mode == b"100644" and kind == b"blob", "UNEXPECTED_TREE_ENTRY")
        files[path.decode("utf-8")] = git("cat-file", "blob", oid.decode("ascii"))
    require({"SKILL.md", "studio.py", "ui-fonts/OFL.txt"} <= files.keys(), "USE_STANDALONE_REPOSITORY_ROOT")
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("commit")
    parser.add_argument("sha256", help="expected SHA-256 of the full installation ZIP")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    raw = archive_bytes(committed_files(Path(__file__).resolve().parent, args.commit))
    require(sha(raw) == args.sha256, "ARCHIVE_HASH_MISMATCH")
    save_output(args.output.parent, args.output.name, raw)
    print(sha(raw))


if __name__ == "__main__":
    main()

