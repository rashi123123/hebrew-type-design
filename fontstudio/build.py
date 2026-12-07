"""Compile static and variable font families from private project drawings."""

import platform
import sys
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

import uharfbuzz as hb
from fontTools.designspaceLib import DesignSpaceDocument
from fontTools.varLib.interpolatable import test_gen
from ufo2ft import compileVariableTTF
from ufo2ft.instantiator import Instantiator
from ufoLib2 import Font

from .checks import encode, require, sha
from .drawing import materialize
from .font_binary import OPTIONS, binary, static_basename, static_formats
from .quality import family_reports
from .runtime import SKILL_DIRECTORY, dependencies

STYLE = {
    100: "Thin",
    200: "ExtraLight",
    300: "Light",
    400: "Regular",
    500: "Medium",
    600: "SemiBold",
    700: "Bold",
    800: "ExtraBold",
    900: "Black",
}


def style_name(weight):
    return STYLE.get(weight, f"Weight{weight}")


def versions():
    return {name: version(name) for name in dependencies()}


def compiler_key(masters, contract):
    # Reuse a private build only while both compiler outputs and their validation remain current.
    module_directory = Path(__file__).resolve().parent
    modules = (
        "build.py",
        "checks.py",
        "drawing.py",
        "intake.py",
        "font_binary.py",
        "geometry.py",
        "handoff.py",
        "quality.py",
        "runtime.py",
    )
    identity = {name: sha((module_directory / name).read_bytes()) for name in modules}
    identity["dependencies.json"] = sha((SKILL_DIRECTORY / "dependencies.json").read_bytes())
    return sha(
        encode(
            [
                masters,
                contract,
                identity,
                versions(),
                hb.version_string(),
                sys.version,
                platform.platform(),
            ]
        )
    )


def compile_family(drawings, c, source_files=None):
    masters, files = {}, {}
    weights = c["weights"]
    for w in weights:
        style = style_name(w)
        require(str(w) in drawings, "MISSING_MASTER")
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / (style + ".ufo")
            materialize(drawings[str(w)], c["family"], style, w, c).save(path)
            ufo = masters[w] = Font.open(path, lazy=False)
            if source_files is not None:
                for file in sorted(path.rglob("*")):
                    if file.is_file():
                        source_files[file.relative_to(tmp).as_posix()] = file.read_bytes()
        key = static_basename(w, weights)
        files.update(static_formats(ufo, key))
    if len(weights) > 1:
        ds = DesignSpaceDocument()
        ds.addAxisDescriptor(
            name="Weight", tag="wght", minimum=min(weights), maximum=max(weights), default=400
        )
        for w, ufo in masters.items():
            style = style_name(w)
            ds.addSourceDescriptor(
                name=style,
                font=ufo,
                filename=style + ".ufo",
                familyName=c["family"],
                styleName=style,
                location={"Weight": w},
            )
            ds.addInstanceDescriptor(
                name=style, familyName=c["family"], styleName=style, location={"Weight": w}
            )
        require(
            all(set(u.keys()) == set(masters[400].keys()) for u in masters.values()),
            "INCOMPATIBLE_MASTER",
        )
        issues = list(test_gen(list(masters.values()), names=[str(w) for w in weights]))
        require(not issues, "INTERPOLATION: " + str([(g, p["type"]) for g, p in issues[:3]]))
        if c.get("instances"):
            generator = Instantiator.from_designspace(ds)
            for weight in c["instances"]:
                style = style_name(weight)
                instance = ds.addInstanceDescriptor(
                    name=style, familyName=c["family"], styleName=style, location={"Weight": weight}
                )
                ufo = generator.generate_instance(instance)
                ufo.info.openTypeOS2WeightClass = weight
                base = static_basename(weight, weights)
                files.update(static_formats(ufo, base))
        if source_files is not None:
            source_files["Family.designspace"] = ds.tostring(encoding="utf-8")
        var = compileVariableTTF(ds, **OPTIONS)
        require(any(var["gvar"].variations.values()), "IDENTICAL_MASTERS")
        # A distinct family name prevents static/variable installation collisions.
        for row in var["name"].names:
            if row.nameID in (1, 3, 4, 6, 16):
                row.string = (
                    row.toUnicode() + ("Variable" if row.nameID in (3, 6) else " Variable")
                ).encode(row.getEncoding())
        files["Font-Variable.ttf"] = binary(var)
        files["Font-Variable.woff2"] = binary(var, "woff2")
    return files, family_reports(files, c)
