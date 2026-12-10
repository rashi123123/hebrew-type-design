"""Deterministic OpenType serialization and inspection of recipient-visible metadata."""

import io

from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables.ttProgram import Program
from ufo2ft import compileOTF, compileTTF
from ufo2ft.featureWriters import (
    GdefFeatureWriter,
    KernFeatureWriter,
    MarkFeatureWriter,
)

from .checks import require
from .drawing import ps_family

OPTIONS = {
    "filters": [],
    "featureWriters": [KernFeatureWriter, MarkFeatureWriter, GdefFeatureWriter],
    "useProductionNames": False,
}


def binary(font, flavor=None):
    if "CFF " in font:
        top = font["CFF "].cff.topDictIndex[0]
        if not top.FamilyName.isascii():
            top.FamilyName = ps_family(top.FamilyName)
    font.recalcTimestamp = False
    font["head"].created = font["head"].modified = 2082844800
    font.flavor = flavor
    stream = io.BytesIO()
    font.save(stream)
    return stream.getvalue()


def normal_font(raw):
    with TTFont(io.BytesIO(raw), recalcTimestamp=False) as font:
        return binary(font)


def static_basename(weight, weights):
    return "Font" if len(weights) == 1 else f"Font-{weight}"


def configure_scan_conversion(font):
    """Set monochrome scan conversion for our unhinted TrueType exports."""
    if "glyf" in font and "prep" not in font and "fpgm" not in font:
        program = Program()
        program.fromAssembly(["PUSHW[ ] 511", "SCANCTRL[ ]", "PUSHB[ ] 4", "SCANTYPE[ ]"])
        font["prep"] = newTable("prep")
        font["prep"].program = program
        font["maxp"].maxStackElements = max(font["maxp"].maxStackElements, 1)


def static_formats(ufo, basename):
    """Generate the same three output formats for drawn and interpolated weights."""
    ttf = compileTTF(ufo, **OPTIONS)
    configure_scan_conversion(ttf)
    return {
        basename + ".ttf": binary(ttf),
        basename + ".woff2": binary(ttf, "woff2"),
        basename + ".otf": binary(compileOTF(ufo, optimizeCFF=0, **OPTIONS)),
    }


NAME_FIELDS = {
    0: "Copyright",
    1: "Family",
    2: "Subfamily",
    3: "Unique identifier",
    4: "Full name",
    5: "Version",
    6: "PostScript name",
    7: "Trademark",
    8: "Manufacturer",
    9: "Designer",
    10: "Description",
    11: "Vendor URL",
    12: "Designer URL",
    13: "License",
    14: "License URL",
    16: "Typographic family",
    17: "Typographic subfamily",
    18: "Compatible full name",
    19: "Sample text",
    20: "PostScript CID name",
    21: "WWS family",
    22: "WWS subfamily",
    23: "Light palette name",
    24: "Dark palette name",
    25: "Variations PostScript prefix",
}


def _recipient_fields(font):
    records = []
    for row in font["name"].names:
        records.append(
            {
                "name_id": row.nameID,
                "field": NAME_FIELDS.get(row.nameID, "Additional name"),
                "platform": row.platformID,
                "encoding": row.platEncID,
                "language_id": row.langID,
                "text": row.toUnicode(),
            }
        )
    metrics, post = font["OS/2"], font["post"]
    return {
        "vendor_id": metrics.achVendID,
        "fs_type": metrics.fsType,
        "tables": sorted(font.reader.keys()),
        "post_format": post.formatType,
        "custom_postscript_names": list(getattr(post, "extraNames", [])),
        "name_records": records,
    }


def inspect(raw):
    with TTFont(io.BytesIO(raw)) as f:
        report = _recipient_fields(f)
        if "CFF " in f:
            cff = f["CFF "].cff
            top = cff.topDictIndex[0]
            report["cff"] = {
                "font_names": cff.fontNames,
                "glyph_names": f.getGlyphOrder(),
                "strings": list(cff.strings.strings),
                "fields": {k: str(v) for k, v in top.rawDict.items() if isinstance(v, str)},
            }
        if "fvar" in f:
            report["axes"] = [
                [a.axisTag, a.minValue, a.defaultValue, a.maxValue, a.axisNameID]
                for a in f["fvar"].axes
            ]
            report["instances"] = [[i.subfamilyNameID, i.coordinates] for i in f["fvar"].instances]
        if "STAT" in f:
            report["stat"] = [a.AxisNameID for a in f["STAT"].table.DesignAxisRecord.Axis]
        if f.flavor == "woff2":
            require(not f.flavorData.metaData and not f.flavorData.privData, "WOFF2_PRIVATE_DATA")
    return report
