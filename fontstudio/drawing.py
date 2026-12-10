"""Typed original drawing records and their editable UFO projection, in design units."""

import re
import string
import unicodedata
from copy import deepcopy

from .checks import require
from .intake import original_brief
from .metrics import apply_family_metrics, check_metrics
from .parameters import IDENT, finite, resolve_coordinate, token_values

MODULES = {
    "core-he": " " + "".join(map(chr, range(0x5D0, 0x5EB))),
    "numbers-punctuation": string.digits + ".,:()?!-׳״",
    "niqqud": "".join(map(chr, [*range(0x5B0, 0x5BA), 0x5BB, 0x5BC, 0x5C1, 0x5C2, 0x5C7])),
    "biblical": "".join(map(chr, [*range(0x591, 0x5B0), 0x5BA, 0x5BD, 0x5BF])),
    # Completes assigned Hebrew block characters when combined with legacy scope.
    "hebrew-extended": "־׀׃ׅׄ׆ׯװױײ׳״",
    "editorial-punctuation": "‘’“”–—…/[]{}+%=;₪",
    "english-basic": string.ascii_letters + string.digits + ".,:()?!-",
}
ROUTES = ("Quick", "Balanced", "Professional")
BIDI_CONTROLS = frozenset(map(chr, [0x061C, 0x200E, 0x200F, *range(0x202A, 0x202F), *range(0x2066, 0x206A)]))
# Hebrew mark-order and ligation controls remain in shaping input without needing ink.
PROOF_CONTROLS = BIDI_CONTROLS | frozenset("\u034f\u200c\u200d")

DIRECTIONS = ("A", "B", "C")


def exact(row, required, optional=()):
    require(
        isinstance(row, dict) and set(required) <= row.keys() <= set(required) | set(optional),
        "INVALID_FIELDS",
    )


def short(value, maximum=600):
    require(isinstance(value, str) and 0 < len(value.strip()) <= maximum, "INVALID_TEXT")
    return value


def contract(row):
    exact(
        row,
        (
            "prompt",
            "brief",
            "use",
            "family",
            "sizes",
            "modules",
            "words",
            "controls",
            "route",
            "weights",
        ),
        (
            "formats",
            "instances",
            "tradition",
            "extra",
            "mark_cases",
            "vertical_metrics",
            "qa_profile",
            "quick_directions",
            "variable_family",
            "qa_weights",
            "qa_exemptions",
            "embedding",
            "license",
            "license_url",
            "notices",
        ),
    )
    original_brief(short(row["brief"], 4000), short(row["prompt"], 4000))
    short(row["use"])
    short(row["family"], 60)
    require(re.fullmatch(r"[\w -]{1,60}", row["family"]), "INVALID_FAMILY")
    require(
        row["route"] in ROUTES
        and isinstance(row["modules"], list)
        and "core-he" in row["modules"]
        and set(row["modules"]) <= MODULES.keys(),
        "INVALID_SCOPE",
    )
    if "variable_family" in row:
        require(isinstance(row["variable_family"], str) and
                re.fullmatch(r"[\w -]{1,60}", row["variable_family"])
                and row["variable_family"].casefold() != row["family"].casefold(), "INVALID_VARIABLE_FAMILY")
    if "quick_directions" in row:
        require(row["route"] == "Quick" and type(row["quick_directions"]) is int
                and 1 <= row["quick_directions"] <= 3, "INVALID_QUICK_DIRECTIONS")
    if "biblical" in row["modules"]:
        short(row.get("tradition"))
        require("niqqud" in row["modules"], "BIBLICAL_NEEDS_NIQQUD")
    if "vertical_metrics" in row:
        check_metrics(row["vertical_metrics"])
    if {"qa_profile", "qa_weights", "qa_exemptions"}.intersection(row):
        from .qa_rubric import validate_rubric
        validate_rubric(row)
    chars = row["controls"]
    require(
        isinstance(chars, str)
        and 6 <= len(chars) == len(set(chars)) <= 8
        and set(chars) <= set(MODULES["core-he"].strip()),
        "INVALID_CONTROLS",
    )
    require(isinstance(row["words"], list) and 0 < len(row["words"]) <= 100, "INVALID_WORDS")
    for word in row["words"]:
        short(word, 128)
    require(any(set(w) & set(chars) and set(w) - PROOF_CONTROLS <= set(chars + " ") for w in row["words"]), "NEED_CONTROL_WORD")
    require(
        isinstance(row["sizes"], list)
        and 0 < len(row["sizes"]) <= 10
        and all(type(x) is int and 8 <= x <= 256 for x in row["sizes"]),
        "INVALID_SIZES",
    )
    ws = row["weights"]
    require(
        isinstance(ws, list)
        and len(ws) <= 16
        and all(type(w) is int and 1 <= w <= 1000 for w in ws)
        and sorted(set(ws)) == ws
        and 400 in ws,
        "INVALID_WEIGHTS",
    )
    instances = row.get("instances", [])
    require(
        isinstance(instances, list)
        and len(instances) <= 24
        and all(type(w) is int and min(ws) < w < max(ws) and w not in ws for w in instances)
        and sorted(set(instances)) == instances,
        "INVALID_INSTANCES",
    )
    require(len(set(row["modules"])) == len(row["modules"]), "DUPLICATE_MODULE")
    require(
        isinstance(row.get("extra", ""), str) and len(row.get("extra", "")) <= 256, "INVALID_EXTRA"
    )
    require(all(set(w) - PROOF_CONTROLS <= coverage(row) for w in row["words"]), "WORDS_OUTSIDE_SCOPE")
    require(
        type(row.get("embedding", 0)) is int
        and row.get("embedding", 0)
        in {mode + flags for mode in (0, 2, 4, 8) for flags in (0, 256, 512, 768)},
        "INVALID_EMBEDDING",
    )
    for k in ("license", "license_url", "notices"):
        require(
            isinstance(row.get(k, ""), str) and len(row.get(k, "")) <= 16000, "INVALID_METADATA"
        )
    cases = row.get("mark_cases", [])
    require(isinstance(cases, list) and len(cases) <= 100, "INVALID_MARK_CASE")
    for case in cases:
        exact(case, ("word", "mark", "bounds"))
        short(case["word"], 32)
        require(
            isinstance(case["mark"], str) and len(case["mark"]) == 1
            and unicodedata.category(case["mark"]).startswith("M")
            and case["mark"] in case["word"]
            and set(case["word"]) - PROOF_CONTROLS <= coverage(row),
            "INVALID_MARK_CASE",
        )
        require(
            isinstance(case["bounds"], list) and len(case["bounds"]) == 4
            and all(finite(n) == n for n in case["bounds"])
            and case["bounds"][0] <= case["bounds"][2] and case["bounds"][1] <= case["bounds"][3],
            "INVALID_MARK_CASE",
        )
    require(
        set(row.get("formats", ["ttf", "otf", "woff2"])) == {"ttf", "otf", "woff2"},
        "INVALID_FORMATS",
    )
    return dict(row, formats=["ttf", "otf", "woff2"])


def coverage(c):
    return set("".join(MODULES[k] for k in c["modules"]) + c.get("extra", "")) - PROOF_CONTROLS


def glyph_name(key):
    if key == ".notdef" or (key.startswith("_") and IDENT.fullmatch(key)):
        return key
    require(len(key) == 1 and (key.isprintable() or 0x591 <= ord(key) < 0x600), "INVALID_GLYPH")
    return "space" if key == " " else f"uni{ord(key):04X}"


def ps_family(name):
    he = dict(
        zip(
            "אבגדהוזחטיךכלםמןנסעףפץצקרשת",
            (
                "A",
                "B",
                "G",
                "D",
                "H",
                "V",
                "Z",
                "H",
                "T",
                "Y",
                "Kh",
                "K",
                "L",
                "M",
                "M",
                "N",
                "N",
                "S",
                "A",
                "F",
                "P",
                "Ts",
                "Ts",
                "Q",
                "R",
                "Sh",
                "T",
            ),
        )
    )
    normalized = unicodedata.normalize("NFKD", name)
    value = "".join(he.get(ch, ch) for ch in normalized)
    value = re.sub("[^a-zA-Z0-9-]", "", value)
    if not value:
        from hashlib import sha256

        value = "Family" + sha256(name.encode()).hexdigest()[:12]
    return value[:48]


def _new_ufo(family, style, weight, meta):
    from ufoLib2 import Font

    ufo = Font()
    info = ufo.info
    info.familyName, info.styleName = family, style
    info.postscriptFontName = ps_family(family) + "-" + style
    info.postscriptFullName = ps_family(family) + " " + style
    info.unitsPerEm = 1000
    info.openTypeOS2WeightClass = weight
    info.openTypeOS2VendorID = "NONE"
    info.openTypeHeadCreated = "1970/01/01 00:00:00"
    info.openTypeOS2Type = [i for i in range(16) if (meta or {}).get("embedding", 0) & (1 << i)]
    if meta:
        info.openTypeNameLicense = meta.get("license") or None
        info.openTypeNameLicenseURL = meta.get("license_url") or None
        info.copyright = meta.get("notices") or None
    ufo.features.text = (
        "languagesystem DFLT dflt;\nlanguagesystem hebr dflt;\nlanguagesystem latn dflt;\n"
    )
    return ufo


def _draw_glyph(ufo, key, row, rows, tokens, defaults):
    from ufoLib2.objects import Anchor

    exact(row, ("width", "contours", "origin"), ("anchors", "components", "overrides"))
    short(row["origin"])
    name = glyph_name(key)
    glyph = ufo.newGlyph(name)
    if len(key) == 1:
        glyph.unicodes = [ord(key)]
    overrides = row.get("overrides", {})
    require(isinstance(overrides, dict), "INVALID_OVERRIDES")
    values = token_values(tokens, overrides) if overrides else defaults

    def coord(value):
        return resolve_coordinate(value, values)

    glyph.width = finite(coord(row["width"]), 0, 8192)
    pen = glyph.getPen()
    ids = set()
    for contour in row["contours"]:
        exact(contour, ("id", "segments"))
        require(IDENT.fullmatch(contour["id"]) and contour["id"] not in ids, "CONTOUR_ID")
        ids.add(contour["id"])
        segments = contour["segments"]
        require(
            3 <= len(segments) <= 2048 and segments[0][0] == "M" and segments[-1] == ["Z"],
            "OPEN_CONTOUR",
        )
        for index, command in enumerate(segments[:-1]):
            op, *args = command
            require(
                (op == "M" and index == 0 or op in ("L", "C") and index > 0)
                and len(args) == (6 if op == "C" else 2),
                "INVALID_SEGMENT",
            )
            coords = list(map(coord, args))
            points = list(zip(coords[::2], coords[1::2]))
            {"M": pen.moveTo, "L": pen.lineTo, "C": pen.curveTo}[op](*points)
        pen.closePath()
    for anchor, xy in row.get("anchors", {}).items():
        require(IDENT.fullmatch(anchor) and len(xy) == 2, "INVALID_ANCHOR")
        glyph.anchors.append(Anchor(coord(xy[0]), coord(xy[1]), name=anchor))
    components = []
    for comp in row.get("components", []):
        exact(comp, ("glyph", "transform"))
        base = comp["glyph"]
        require(base in rows and len(comp["transform"]) == 6, "MISSING_COMPONENT")
        components.append(base)
        pen.addComponent(glyph_name(base), tuple(map(coord, comp["transform"])))
    return components


def _check_components(dependencies):
    visited = set()

    def visit(key, path):
        require(key not in path and len(path) < 32, "CYCLIC_OR_DEEP_COMPONENT")
        if key not in visited:
            for child in dependencies[key]:
                visit(child, path | {key})
            visited.add(key)

    for key in dependencies:
        visit(key, set())


def materialize(drawing, family, style="Regular", weight=400, meta=None):
    exact(
        drawing,
        ("glyphs", "reason"),
        ("tokens", "groups", "kerning", "strength", "weakness", "feedback"),
    )
    short(drawing["reason"])
    for key in ("strength", "weakness", "feedback"):
        if key in drawing:
            short(drawing[key])
    tokens = drawing.get("tokens", {})
    defaults = token_values(tokens)
    rows = drawing["glyphs"]
    require(isinstance(rows, dict) and 1 <= len(rows) <= 1024, "INVALID_GLYPHS")
    ufo = _new_ufo(family, style, weight, meta)
    dependencies = {
        key: _draw_glyph(ufo, key, row, rows, tokens, defaults) for key, row in sorted(rows.items())
    }
    _check_components(dependencies)
    for group, keys in drawing.get("groups", {}).items():
        require(
            re.fullmatch(r"public\.kern[12]\.[A-Za-z0-9_]+", group) and set(keys) <= rows.keys(),
            "INVALID_GROUP",
        )
        ufo.groups[group] = [glyph_name(k) for k in keys]
    for left, right, value in drawing.get("kerning", []):
        pair = tuple(k if k in ufo.groups else glyph_name(k) for k in (left, right))
        require(all(k in ufo or k in ufo.groups for k in pair), "INVALID_KERNING")
        ufo.kerning[pair] = resolve_coordinate(value, defaults)
    apply_family_metrics([ufo], meta)
    return ufo


def resolved(drawing, key):
    """Include component geometry, anchor and spacing dependencies in lock and merge decisions."""
    rows = drawing["glyphs"]
    if key not in rows:
        return None

    def expand(k):
        row = deepcopy(rows[k])
        values = token_values(drawing.get("tokens", {}), row.pop("overrides", {}))

        def coord(value):
            return resolve_coordinate(value, values)

        row["width"] = coord(row["width"])
        for loop in row["contours"]:
            loop["segments"] = [[op, *(coord(arg) for arg in args)] for op, *args in loop["segments"]]
        for anchor, point in row.get("anchors", {}).items():
            row["anchors"][anchor] = list(map(coord, point))
        for component in row.get("components", []):
            component["transform"] = list(map(coord, component["transform"]))
        components = row.get("components", [])
        children = [expand(c["glyph"]) for c in components]
        for comp in components:
            comp["glyph"] = "_local"
        return [row, children]

    groups = drawing.get("groups", {})
    names = {key, *(group for group, members in groups.items() if key in members)}
    defaults = token_values(drawing.get("tokens", {}))
    pairs = [[l, r, resolve_coordinate(v, defaults)] for l, r, v in drawing.get("kerning", []) if names.intersection((l, r))]
    members = {g: groups[g] for g in groups if g in names or any(g in p[:2] for p in pairs)}
    return [expand(key), members, pairs]


def control_ink(drawing, contract, normalize=False):
    """Proof identity from drawn paths, independent of evidence, point IDs and glyph names."""
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.pens.recordingPen import DecomposingRecordingPen

    ufo = materialize(drawing, contract["family"])
    result = {}
    for char in contract["controls"]:
        g = ufo[glyph_name(char)]
        pen = DecomposingRecordingPen(ufo)
        g.draw(pen)
        bounds = BoundsPen(ufo)
        g.draw(bounds)
        require(bounds.bounds, "EMPTY_CONTROL")
        x0, y0, x1, y1 = bounds.bounds
        if normalize:
            result[char] = [
                (
                    op,
                    [
                        (round((x - x0) / max(1, x1 - x0), 4), round((y - y0) / max(1, y1 - y0), 4))
                        for x, y in points
                    ],
                )
                for op, points in pen.value
            ]
        else:
            result[char] = pen.value
    return result
