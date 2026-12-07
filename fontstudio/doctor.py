"""Inspect the local interpreter and dependencies without opening a project."""

import hashlib
import platform
import shutil
import sqlite3
from importlib.metadata import PackageNotFoundError, distribution

from .runtime import (
    HOST_DIRECTORIES,
    dependencies,
    download_bytes,
    supported_python,
    target,
)
from .ui_font import interface_directory, verified_files


def installed_status(name, spec, platform_lock):
    try:
        package = distribution(name)
    except PackageNotFoundError:
        return "missing"
    if package.version != spec["version"]:
        return "version mismatch"
    if platform_lock == "macos-arm64":
        for file, digest in (spec["local_notices"] | spec["native_macos"]).items():
            path = package.locate_file(file)
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                return "notice/native hash mismatch"
    return "ok"


def diagnose():
    packages = dependencies()
    platform_lock = target()
    installed = {
        name: installed_status(name, spec, platform_lock) for name, spec in packages.items()
    }
    try:
        verified_files(interface_directory())
        interface = "verified"
    except (OSError, ValueError):
        interface = "missing or mismatched"

    return {
        "interface_font": interface,
        "python": platform.python_version(),
        "system": platform.system(),
        "machine": platform.machine(),
        "sqlite": sqlite3.sqlite_version,
        "lock": platform_lock,
        "dependencies": installed,
        "local_runtime": bool(
            platform_lock
            and supported_python()
            and all(status == "ok" for status in installed.values())
        ),
        "download_bytes": download_bytes(packages, platform_lock) if platform_lock else None,
        "executables": {name: bool(shutil.which(name)) for name in HOST_DIRECTORIES},
    }
