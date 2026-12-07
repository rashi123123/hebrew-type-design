"""Platform locks and dependency data used by installation, diagnostics and builds."""

import json
import platform
import sys
from pathlib import Path

SKILL_DIRECTORY = Path(__file__).resolve().parents[1]
ASSET_DIRECTORY = SKILL_DIRECTORY / "assets"
PYTHON_VERSION = (3, 12)
HOST_DIRECTORIES = {
    "codex": ".agents",
    "claude": ".claude",
    "gemini": ".gemini",
    "cursor": ".cursor",
}
PLATFORM_LOCKS = {
    ("darwin", "arm64"): "macos-arm64",
    ("linux", "x86_64"): "linux-x86_64",
    ("win32", "amd64"): "windows-x86_64",
}


def target():
    return PLATFORM_LOCKS.get((sys.platform, platform.machine().lower()))


def supported_python():
    return sys.implementation.name == "cpython" and sys.version_info[:2] == PYTHON_VERSION


def dependencies():
    return json.loads((SKILL_DIRECTORY / "dependencies.json").read_text(encoding="utf-8"))


def download_bytes(packages, platform_lock):
    return sum(spec["wheels"][platform_lock]["bytes"] for spec in packages.values())
