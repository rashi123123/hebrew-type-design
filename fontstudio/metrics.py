"""Project line spacing and clipping extents shared by every family master."""

from math import ceil, floor
import unicodedata

from .checks import require


def check_metrics(record):
    require(isinstance(record, dict) and record.keys() == {"ascender", "descender", "line_gap"}, "INVALID_VERTICAL_METRICS")
    for name, lo, hi in (("ascender", 1, 8192), ("descender", -8192, 0), ("line_gap", 0, 8192)):
        require(type(record[name]) is int and lo <= record[name] <= hi, "INVALID_VERTICAL_METRICS")


def extend(envelopes, key, lo, hi):
    previous_lo, previous_hi = envelopes.get(key, (lo, hi))
    envelopes[key] = min(previous_lo, lo), max(previous_hi, hi)


def requested_stack_depth(meta):
    """Worst cluster requested in this project, with room for the built-in probes."""
    words = (meta or {}).get("words", []) + [c["word"] for c in (meta or {}).get("mark_cases", [])]
    maximum = 3
    for text in words:
        depth = 0
        for ch in unicodedata.normalize("NFD", text):
            if ch in "\u034f\u200c\u200d":
                continue
            if unicodedata.category(ch).startswith("M"):
                depth += 1
                maximum = max(maximum, depth)
            else:
                depth = 0
    return maximum


def vertical_extent(ufo, stack_depth=3):
    """Cover every acyclic class path and repeated attachments to the tested depth."""
    top, bottom = 0, 0
    bases, ink, next_anchors = {}, {}, {}
    for glyph in ufo:
        bounds = glyph.getBounds(ufo.layers.defaultLayer)
        if bounds is None:
            continue
        top, bottom = max(top, bounds[3]), min(bottom, bounds[1])
        incoming = [a for a in glyph.anchors if a.name.startswith("_")]
        outgoing = [a for a in glyph.anchors if not a.name.startswith("_")]
        if not incoming:
            for a in outgoing:
                extend(bases, a.name, a.y, a.y)
        for origin in incoming:
            name = origin.name[1:]
            extend(ink, name, bounds[1] - origin.y, bounds[3] - origin.y)
            for a in outgoing:
                delta = a.y - origin.y
                extend(next_anchors.setdefault(name, {}), a.name, delta, delta)
    for _ in range(max(len(ink), stack_depth)):
        stacked = {}
        for name in bases.keys() & ink.keys():
            lo, hi = bases[name]
            top = max(top, hi + ink[name][1])
            bottom = min(bottom, lo + ink[name][0])
            for target, (shift_lo, shift_hi) in next_anchors.get(name, {}).items():
                extend(stacked, target, lo + shift_lo, hi + shift_hi)
        bases = stacked
        if not bases:
            break
    return ceil(top), floor(bottom)


def apply_family_metrics(ufos, meta=None):
    ufos = list(ufos)
    depth = requested_stack_depth(meta)
    extents = [vertical_extent(ufo, depth) for ufo in ufos]
    top, bottom = max(t for t, _ in extents), min(b for _, b in extents)
    requested = (meta or {}).get("vertical_metrics")
    if requested is not None:
        check_metrics(requested)
        ascent, descent, gap = requested["ascender"], requested["descender"], requested["line_gap"]
    else:
        em = ufos[0].info.unitsPerEm
        ascent = max(top, ceil(0.75 * em))
        descent = min(bottom, ascent - em, 0)
        gap = 0
    for ufo in ufos:
        info = ufo.info
        info.ascender = info.openTypeHheaAscender = info.openTypeOS2TypoAscender = ascent
        info.descender = info.openTypeHheaDescender = info.openTypeOS2TypoDescender = descent
        info.openTypeHheaLineGap = info.openTypeOS2TypoLineGap = gap
        # hhea/typo metrics prescribe the baseline distance. Windows clipping
        # needs the aggregate outline/attachment envelope, independent of leading.
        info.openTypeOS2Selection = sorted(set(info.openTypeOS2Selection or []) | {7})
        info.openTypeOS2WinAscent = max(0, top)
        info.openTypeOS2WinDescent = max(0, -bottom)

def inspect_lines(font, layouts, words, sizes, finding):
    """Measure rendered runs against binary metrics. Simulate two right-aligned lines."""
    os2, hhea = font["OS/2"], font["hhea"]
    line_step = os2.sTypoAscender - os2.sTypoDescender + os2.sTypoLineGap
    win = [-os2.usWinDescent, os2.usWinAscent]
    report = {"windows_clip": win, "typo_line_step": line_step,
              "hhea_line_step": hhea.ascent-hhea.descent+hhea.lineGap,
              "use_typo_metrics": bool(os2.fsSelection & 128), "pairs": []}
    for word, layout in layouts.items():
        for index, glyph in enumerate(layout["glyphs"]):
            box = glyph["box"]
            if box and (box[1] < win[0] - 1 or box[3] > win[1] + 1):
                finding("POSITIONED_INK_OUTSIDE_WIN", "block", word,
                        "Expand the family clipping envelope or correct this anchor. Rebuild every weight.",
                        category="marks" if glyph["mark"] else "balance",
                        path=["layouts",word,"glyphs",index], glyphs=[glyph["name"]],
                        evidence={"box":box,"win_range":win,"cluster":glyph["cluster"],"tolerance_fu":1})
    usable = [word for word in words if word in layouts and layouts[word]["glyphs"]]
    for a, b in zip(usable, [*usable[1:], *usable[:1]]):
        upper, lower = layouts[a], layouts[b]
        touches = []
        for i, first in enumerate(upper["glyphs"]):
            if not first["box"]:
                continue
            ax, ay, ar, _ = first["box"]
            for j, second in enumerate(lower["glyphs"]):
                if not second["box"]:
                    continue
                bx, _, br, bt = second["box"]
                if (ay < bt - line_step and
                    max(ax-upper["advance"], bx-lower["advance"]) <
                        min(ar-upper["advance"], br-lower["advance"])):
                    touches.append([i, j])
        pair = {"upper":a, "lower":b, "alignment":"right", "line_step_fu":line_step,
                "intersecting_boxes": touches, "line_steps_px":{
                    str(size):round(line_step*size/font["head"].unitsPerEm,3) for size in sizes}}
        report["pairs"].append(pair)
        if touches:
            finding("MULTILINE_BOX_CONTACT", "warning", a, "Inspect these neighboring lines at native size, then adjust leading or the implicated forms.",
                    "optical", category="readability", path=["line_metrics","pairs",len(report["pairs"])-1],
                    evidence={"lower":b, "baseline_distance_fu":line_step, "glyph_indices": touches})
    return report
