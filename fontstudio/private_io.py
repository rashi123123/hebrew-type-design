"""Read and create owner-only local files without following links."""

import os
import plistlib
import stat
from pathlib import Path
from tempfile import TemporaryDirectory

from .checks import require, sha

UFO_FILES = {
    "metainfo.plist",
    "fontinfo.plist",
    "lib.plist",
    "layercontents.plist",
    "features.fea",
    "kerning.plist",
    "groups.plist",
    "glyphs/contents.plist",
}


def unlinked(path):
    for part in (path.absolute(), *path.absolute().parents):
        require(
            part.name != ".."
            and not part.is_symlink()
            and not getattr(part, "is_junction", lambda: False)(),
            "Use a path without a symbolic link or junction",
        )


def windows_private(path, initialize=False):
    if os.name != "nt":
        return
    import subprocess

    # Path is data in the environment. Never interpolate it into PowerShell source.
    script = """
$ErrorActionPreference='Stop'
$user=[System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$sid=[System.Security.Principal.SecurityIdentifier]
if ($env:TYPE_STUDIO_ACL_NEW -eq "yes") {
 $identity=[System.Security.Principal.WindowsIdentity]::GetCurrent().User
 $new=New-Object System.Security.AccessControl.DirectorySecurity
 $new.SetOwner($identity)
 $new.SetAccessRuleProtection($true,$false)
 $rule=New-Object System.Security.AccessControl.FileSystemAccessRule($identity,"FullControl","ContainerInherit,ObjectInherit","None","Allow")
 $new.AddAccessRule($rule)
 Set-Acl -LiteralPath $env:TYPE_STUDIO_ACL_PATH -AclObject $new
}
$acl=Get-Acl -LiteralPath $env:TYPE_STUDIO_ACL_PATH
if ($acl.GetOwner($sid).Value -ne $user) {exit 1}
$rules=$acl.GetAccessRules($true,$true,$sid)
if (!$rules.Count) {exit 1}
foreach ($r in $rules) {
 if ($r.AccessControlType -eq 'Allow' -and $r.IdentityReference.Value -notin @($user,'S-1-5-18','S-1-5-32-544')) {exit 1}
}
"""
    exe = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run(
        [str(exe), "-NoProfile", "-NonInteractive", "-Command", script],
        check=False,
        timeout=10,
        capture_output=True,
        env={
            **os.environ,
            "TYPE_STUDIO_ACL_PATH": str(path.absolute()),
            "TYPE_STUDIO_ACL_NEW": "yes" if initialize else "no",
        },
    )
    require(result.returncode == 0, "PRIVATE_ACL_REQUIRED")


def private_directory(folder):
    unlinked(folder)
    windows_private(folder)
    info = folder.lstat()
    require(stat.S_ISDIR(info.st_mode), "Use a private project directory, without a symbolic link")
    if os.name == "posix":
        require(
            info.st_uid == os.geteuid() and not (info.st_mode & 0o077),
            "Use a project directory you own with no group or other access (chmod 700)",
        )


def read_private(path):
    def open_owner_file(filename, flags):
        fd = os.open(filename, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
        info = os.fstat(fd)
        owner_only = os.name != "posix" or (
            info.st_uid == os.geteuid() and not (info.st_mode & 0o077)
        )
        if not (stat.S_ISREG(info.st_mode) and owner_only):
            os.close(fd)
            raise ValueError("Use an owner-only regular input file (chmod 600)")
        return fd

    unlinked(path)
    windows_private(path)
    with open(path, encoding="utf-8", opener=open_owner_file) as source:
        require(os.fstat(source.fileno()).st_size <= 8_000_000, "Input exceeds size limit")
        value = source.read(8_000_001)
        require(len(value) <= 8_000_000, "Input exceeds size limit")
        return value


def snapshot_ufo(folder, dest):
    # Only the local editable master is accepted. Archive inputs and auxiliary layers are excluded.
    source = folder / "Family.ufo"
    require(source.is_dir() and not source.is_symlink(), "Draw the local editable Family.ufo first")
    dest.mkdir()
    hashes = {}
    total = 0
    paths = list(source.iterdir())
    layer = source / "glyphs"
    unlinked(layer)
    if layer.is_dir():
        for child in layer.iterdir():
            require(len(paths) < 4096, "UFO exceeds file limit")
            paths.append(child)
    for path in sorted(paths):
        key = path.relative_to(source).as_posix()
        require(not path.is_symlink(), "Linked input: " + key)
        if path.is_dir():
            require(key == "glyphs", "Unreviewed layer or attachment: " + key)
            (dest / key).mkdir()
            continue
        require(
            path.is_file()
            and (key in UFO_FILES or (path.parent == source / "glyphs" and path.suffix == ".glif")),
            "Unexpected UFO file: " + key,
        )
        require(path.stat().st_size <= 2_000_000 and len(hashes) < 4096, "UFO exceeds size limit")
        unlinked(path)
        fd = os.open(
            path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        )
        with os.fdopen(fd, "rb") as stream:
            st = os.fstat(stream.fileno())
            require(
                stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_size <= 2_000_000,
                "Invalid UFO source",
            )
            data = stream.read(2_000_001)
        total += len(data)
        require(total <= 32_000_000 and len(data) <= 2_000_000, "UFO exceeds size limit")
        (dest / key).write_bytes(data)
        hashes[key] = sha(data)
    contents = plistlib.loads((dest / "glyphs/contents.plist").read_bytes())
    expected = {key[7:] for key in hashes if key.endswith(".glif")}
    require(
        all(isinstance(v, str) and "/" not in v and v in expected for v in contents.values())
        and set(contents.values()) == expected,
        "Unmapped glyph source",
    )
    require(
        plistlib.loads((dest / "layercontents.plist").read_bytes())
        == [["public.default", "glyphs"]],
        "Only the local default drawing layer is supported",
    )
    return hashes


def save_output(root, name, raw):
    require(Path(name).name == name and name not in (".", ".."), "INVALID_OUTPUT")
    dest = root / name
    try:
        with TemporaryDirectory(dir=root) as tmp:
            staged = Path(tmp) / "artifact"
            with os.fdopen(
                os.open(staged, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb"
            ) as out:
                out.write(raw)
                out.flush()
                os.fsync(out.fileno())
            os.link(staged, dest)
    except FileExistsError:
        require(
            dest.is_file()
            and not dest.is_symlink()
            and dest.stat().st_size == len(raw)
            and sha(dest.read_bytes()) == sha(raw),
            "OUTPUT_EXISTS",
        )
    return str(dest)
