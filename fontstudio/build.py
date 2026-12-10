"""Compile static and variable font families from private project drawings."""

import platform
import sys
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

import uharfbuzz as hb
from fontTools.designspaceLib import AxisLabelDescriptor, DesignSpaceDocument, RangeAxisSubsetDescriptor
from fontTools.varLib.interpolatable import test_gen
from ufo2ft import compileVariableTTF
from ufo2ft.instantiator import Instantiator
from ufoLib2 import Font

from .bidi import engine_identity
from .checks import encode, require, sha
from .drawing import materialize, ps_family
from .metrics import apply_family_metrics
from .font_binary import OPTIONS, binary, configure_scan_conversion, static_basename, static_formats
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
        "parameters.py",
        "metrics.py",
        "qa_rubric.py",
        "qa_layout.py",
        "qa_identity.py",
        "qa_marks.py",
        "bidi.py",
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
                engine_identity(),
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
        masters[w] = materialize(drawings[str(w)], c["family"], style, w, c)
    # Preserve non-breaking whitespace and pitch information in editable UFO exports.
    fixed = all(len({g.width for g in ufo if g.width and g.name != ".notdef"}) == 1
                for ufo in masters.values())
    for ufo in masters.values():
        if "space" in ufo and not any(0xA0 in g.unicodes for g in ufo):
            ufo["space"].unicodes = [*ufo["space"].unicodes, 0xA0]
        ufo.info.postscriptIsFixedPitch = fixed
        if fixed and "english-basic" in c["modules"]:
            ufo.info.openTypeOS2Panose = [2, 0, 0, 9, 0, 0, 0, 0, 0, 0]
    apply_family_metrics(masters.values(), c)
    for w in weights:
        style = style_name(w)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / (style + ".ufo")
            masters[w].save(path)
            ufo = masters[w] = Font.open(path, lazy=False)
            if source_files is not None:
                for file in sorted(path.rglob("*")):
                    if file.is_file():
                        source_files[file.relative_to(tmp).as_posix()] = file.read_bytes()
        key = static_basename(w, weights)
        files.update(static_formats(ufo, key))
    if len(weights) > 1:
        ds = DesignSpaceDocument()
        named_weights = sorted([*weights, *c.get("instances", [])])
        ds.addAxisDescriptor(
            name="Weight", tag="wght", minimum=min(weights), maximum=max(weights), default=400,
            axisLabels=[AxisLabelDescriptor(
                name=style_name(w), userValue=w, elidable=w == 400,
                linkedUserValue=700 if w == 400 and 700 in named_weights else None,
            ) for w in named_weights],
        )
        # Keep the installable variable family distinct from static exports.
        # Store its names in the editable designspace so a rebuild retains them.
        family = c["family"] + " Variable"
        longest_style = max((len(style_name(w)) for w in named_weights if w != 400), default=0)
        if longest_style and len(family) + 1 + longest_style > 31:
            family = c["family"] + " VF"
        family = c.get("variable_family", family)
        ps_name = ps_family(c["family"])[:47] + "Variable-Regular"
        ds.addVariableFontDescriptor(
            name="Family-Variable", filename="Font-Variable.ttf",
            axisSubsets=[RangeAxisSubsetDescriptor(name="Weight")],
            lib={"public.fontInfo": {"familyName": family, "styleName": "Regular",
                                     "postscriptFontName": ps_name, "postscriptFullName": family + " Regular"}},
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
        require(
            all(set(u.keys()) == set(masters[400].keys()) for u in masters.values()),
            "INCOMPATIBLE_MASTER",
        )
        issues = list(test_gen(list(masters.values()), names=[str(w) for w in weights]))
        require(not issues, "INTERPOLATION: " + str([(g, p["type"]) for g, p in issues[:3]]))
        for w in named_weights:
            style = style_name(w)
            ps_base = ps_family(c["family"])
            ds.addInstanceDescriptor(
                name=style, familyName=c["family"], styleName=style, location={"Weight": w},
                lib={"public.fontInfo": {"postscriptFontName": ps_base + "-" + style,
                                         "postscriptFullName": ps_base + " " + style}},
            )
        if c.get("instances"):
            generator = Instantiator.from_designspace(ds)
            for instance in ds.instances:
                w = instance.location["Weight"]
                if w not in masters:
                    ufo = generator.generate_instance(instance)
                    ufo.info.openTypeOS2WeightClass = w
                    files.update(static_formats(ufo, static_basename(w, weights)))
        if source_files is not None:
            source_files["Family.designspace"] = ds.tostring(encoding="utf-8")
        var = compileVariableTTF(ds, **OPTIONS)
        require(any(var["gvar"].variations.values()), "IDENTICAL_MASTERS")
        configure_scan_conversion(var)
        files["Font-Variable.ttf"] = binary(var)
        files["Font-Variable.woff2"] = binary(var, "woff2")
    return files, family_reports(files, c)
