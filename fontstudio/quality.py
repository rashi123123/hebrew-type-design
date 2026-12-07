"""Validate coverage, shaping, mark placement and metrics on compiled font bytes."""

import io
import unicodedata

import uharfbuzz as hb
from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

from .checks import sha
from .drawing import coverage
from .font_binary import normal_font, static_basename
from .geometry import observe, sampled_ink


def shape(font, text, direction="rtl"):
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    buf.direction = direction
    buf.language = "he" if direction == "rtl" else "en"
    hb.shape(font, buf)
    return [
        [i.codepoint, i.cluster, p.x_advance, p.y_advance, p.x_offset, p.y_offset]
        for i, p in zip(buf.glyph_infos, buf.glyph_positions)
    ]


def glyph_metrics(font, required, finding):
    cmap, glyphs = font.getBestCmap(), font.getGlyphSet()
    metrics = {}
    missing = [
        char
        for char in sorted(required)
        if not cmap.get(ord(char)) or not font.getGlyphID(cmap[ord(char)])
    ]
    if missing:
        finding(
            "MISSING_COVERAGE",
            "block",
            "".join(missing),
            "Draw the missing characters and rebuild.",
            "scope",
        )
    for char in sorted(required | {".notdef"}):
        name = ".notdef" if char == ".notdef" else cmap.get(ord(char))
        if not name:
            continue
        g = glyphs[name]
        pen = BoundsPen(glyphs)
        g.draw(pen)
        if char == " ":
            if pen.bounds:
                finding("SPACE_INK", "block", char, "Clear ink from the word-space glyph.")
            if g.width <= 0:
                finding("SPACE_ADVANCE", "block", char, "Set a positive advance.")
            continue
        if not pen.bounds or pen.bounds[0] >= pen.bounds[2] or pen.bounds[1] >= pen.bounds[3]:
            finding("EMPTY_INK", "block", char, "Draw and compile visible contours.")
            continue
        x0, _y0, x1, _y1 = pen.bounds
        measures = observe(g, glyphs, pen.bounds)
        metrics[char] = dict(bounds=list(pen.bounds), left=x0, right=g.width - x1, **measures)
        if measures["observations"]:
            finding(
                "INSPECT_CONTOUR",
                "recommendation",
                char,
                "Inspect the located curve in the proof.",
                "optical",
            )
        if abs(measures["area"]) < 1:
            if sampled_ink(g, glyphs, pen.bounds):
                finding(
                    "CHECK_AREA",
                    "warning",
                    char,
                    "Inspect fill direction and overlapping contours.",
                    "optical",
                )
            else:
                finding(
                    "EMPTY_FILL",
                    "block",
                    char,
                    "Inspect cancelled contours and prove visible ink at the target size.",
                )
        if x0 < 0 or x1 > g.width:
            finding(
                "OVERHANG",
                "recommendation",
                char,
                "Check the overhang in a word at intended size.",
                "optical",
            )
    return metrics


def shaping_runs(hbfont, c, words, chars, finding):
    runs = {}
    tests = list(words if words is not None else c["words"])
    if chars is None and "niqqud" in c["modules"]:
        tests += ["שָׁ", "שִׂ", "בְּ", "ךָ", "שָׁלוֹם", "רוּחַ"]
    if chars is None and "biblical" in c["modules"]:
        tests += ["בְּ" + chr(i) for i in range(0x591, 0x5B0)]
    for word in dict.fromkeys(tests):
        run = runs[word] = shape(hbfont, word)
        if not run or any(not row[0] for row in run):
            finding("MISSING_SHAPED_GLYPH", "block", word, "Inspect codepoints and shaping.")
        # Input cluster indexes can differ between equivalent Unicode spellings.
        normalized_runs = []
        for form in ("NFC", "NFD"):
            normalized_word = unicodedata.normalize(form, word)
            normalized_run = run if normalized_word == word else shape(hbfont, normalized_word)
            normalized_runs.append([row[:1] + row[2:] for row in normalized_run])
        if normalized_runs[0] != normalized_runs[1]:
            finding("CANONICAL_POSITION", "block", word, "Check mark order and normalized forms.")
    return runs


def check_mark_pairs(font, hbfont, metrics, finding):
    cmap = font.getBestCmap()
    for base, mark in (("ב", "ּ"), ("ש", "ׁ"), ("ש", "ׂ"), ("ך", "ָ"), ("ו", "ֹ")):
        word = base + mark
        run = shape(hbfont, word)
        if base not in metrics or mark not in metrics:
            continue
        left, bottom, right, top = metrics[base]["bounds"]
        bmid = (left + right) / 2
        positions, cursor = {}, 0
        for gid, _, adv, _, dx, dy in run:
            extent = hbfont.get_glyph_extents(gid)
            if extent:
                positions[gid] = (
                    cursor + dx + extent.x_bearing + extent.width / 2,
                    dy + extent.y_bearing + extent.height / 2,
                    adv,
                )
            cursor += adv
        bid, mid = (font.getGlyphID(cmap[ord(ch)]) for ch in word)
        if bid not in positions or mid not in positions:
            finding("MARK_PAIR", "block", word, "Inspect the shaped mark substitution.")
            continue
        x, y, advance = positions[mid]
        origin = positions[bid][0] - bmid
        x -= origin
        if mark == "ּ":
            valid = left < x < right and bottom < y < top
        elif mark in "ׁׂ":
            valid = top - 80 < y < top + 350 and (
                bmid <= x <= right + 100 if mark == "ׁ" else left - 100 <= x <= bmid
            )
        elif mark == "ֹ":
            valid = top - 80 < y < top + 350 and left - 150 < x < right + 150
        else:
            valid = bottom - 350 < y < top / 2 and left - 180 < x < right + 180
        if not valid or advance:
            finding(
                "MARK_POSITION", "block", word, "Move the attachment and inspect the exact pair."
            )


def check_contract_marks(font, hbfont, cases, finding):
    cmap = font.getBestCmap()
    for case in cases:
        word = case["word"]
        run = shape(hbfont, word)
        cursor = 0
        locations = []
        gid = font.getGlyphID(cmap[ord(case["mark"])]) if ord(case["mark"]) in cmap else -1
        for ident, _, advance, _, dx, dy in run:
            if ident == gid:
                locations.append((cursor + dx, dy))
            cursor += advance
        x0, y0, x1, y1 = case["bounds"]
        if not locations or not all(x0 <= x <= x1 and y0 <= y <= y1 for x, y in locations):
            finding(
                "CONTRACT_MARK_POSITION",
                "block",
                word,
                "Compare the mark origin with the approved proof window.",
            )


def qa(raw, c, chars=None, words=None, location=None):
    font = TTFont(io.BytesIO(raw))
    hbfont = hb.Font(hb.Face(normal_font(raw)))
    if location is not None:
        hbfont.set_variations({"wght": location})
        font = instantiateVariableFont(font, {"wght": location})
    required = coverage(c) if chars is None else set(chars)
    findings = []
    artifact_hash = sha(raw)

    def finding(rule, level, item, action, kind="technical"):
        findings.append(
            {
                "rule_id": rule,
                "rule_version": 1,
                "severity": level,
                "kind": kind,
                "scope": item,
                "observation": item,
                "remediation": action,
                "artifact_hash": artifact_hash,
                "proof_ref": c["words"][0],
            }
        )

    metrics = glyph_metrics(font, required, finding)
    runs = shaping_runs(hbfont, c, words, chars, finding)
    if chars is None:
        if "niqqud" in c["modules"]:
            check_mark_pairs(font, hbfont, metrics, finding)
        check_contract_marks(font, hbfont, c.get("mark_cases", []), finding)
    finding(
        "PROOF_REQUIRED",
        "info",
        c["use"],
        "Inspect shapes, spacing and readability at target sizes.",
        "optical",
    )
    return {
        "hash": artifact_hash,
        "findings": findings,
        "metrics": metrics,
        "runs": runs,
        "weight": location,
    }


def family_reports(files, c):
    reports = {}
    weights = c["weights"]
    for name, raw in files.items():
        reports[name] = [qa(raw, c)]
        if "Variable" in name:
            lo, hi = min(weights), max(weights)
            reports[name] += [
                qa(raw, c, location=w)
                for w in sorted(
                    {*weights, lo + (hi - lo) * 0.25, (lo + hi) / 2, lo + (hi - lo) * 0.75}
                )
            ]
    for weight in [*weights, *c.get("instances", [])]:
        base = static_basename(weight, weights)
        reference = reports[base + ".ttf"][0]
        for suffix in (".woff2", ".otf"):
            candidate = reports[base + suffix][0]
            for word, expected in reference["runs"].items():
                actual = candidate["runs"][word]
                if len(actual) != len(expected) or any(
                    a[:2] != b[:2] or any(abs(x - y) > 1 for x, y in zip(a[2:], b[2:]))
                    for a, b in zip(actual, expected)
                ):
                    candidate["findings"].append(
                        {
                            "rule_id": "FLAVOR_SHAPING",
                            "rule_version": 1,
                            "severity": "block",
                            "kind": "technical",
                            "scope": word,
                            "observation": word,
                            "artifact_hash": candidate["hash"],
                            "proof_ref": word,
                            "remediation": "Compare glyph order and positioning across formats.",
                        }
                    )
    return reports
