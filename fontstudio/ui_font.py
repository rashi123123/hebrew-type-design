"""Offline display-only resources, separate from drawing inputs and font deliveries."""

import sys
from hashlib import sha256
from pathlib import Path

from .runtime import SKILL_DIRECTORY

FILENAMES = {
    "IBMPlexSansHebrew-Regular.woff2": "9e56b8035b123978d479e50c6fcccaebc462888dc49902d8572f7869210a077e",
    "IBMPlexSansHebrew-Medium.woff2": "91911819babe8f811aea1c531401443c7886fd473bef02282880693600dd58f5",
    "OFL.txt": "91c25c350d3cac39da2736d74f7ba37ef648f5237a4e330a240615bc8d8c4360"
}


def resource_dir(prefix=None):
    return Path(prefix or sys.prefix) / "share" / "hebrew-type-design" / "ui-fonts"


def interface_directory():
    bundled = SKILL_DIRECTORY / "ui-fonts"
    if bundled.is_dir():
        return bundled
    return resource_dir()


def verified_files(directory):
    files = {}
    for name, digest in FILENAMES.items():
        path = directory / name
        if not path.is_file():
            raise ValueError("UI_FONT_PACK_REQUIRED")
        data = path.read_bytes()
        if sha256(data).hexdigest() != digest:
            raise ValueError("UI_FONT_HASH_MISMATCH")
        files[name] = data
    return files
