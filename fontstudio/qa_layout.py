"""Positioned glyph extents and same-cluster mark boxes from compiled font bytes."""

from itertools import combinations
from fontTools.pens.pointInsidePen import PointInsidePen
from fontTools.pens.boundsPen import BoundsPen
import unicodedata
import uharfbuzz as hb

from .bidi import itemize
from .drawing import PROOF_CONTROLS


def shape(font, text, direction="rtl", features=None, script=None, character_clusters=False):
    buf = hb.Buffer()
    if character_clusters:
        buf.cluster_level = hb.BufferClusterLevel.CHARACTERS
    buf.add_str(text)
    buf.guess_segment_properties()
    if script is not None:
        buf.script = script
    buf.direction = direction
    buf.language = "he" if buf.script == "Hebr" else "en"
    # Formatting controls contribute to UAX #9 resolution but need no font glyph.
    buf.flags = hb.BufferFlags.REMOVE_DEFAULT_IGNORABLES
    hb.shape(font, buf, features)
    return [[i.codepoint, i.cluster, p.x_advance, p.y_advance, p.x_offset, p.y_offset]
            for i, p in zip(buf.glyph_infos, buf.glyph_positions)]


def shape_line(hbfont, text, runs, features=None, character_clusters=False):
    result = []
    for run in runs:
        if isinstance(run, dict):
            start, end, direction = run["start"], run["end"], run["direction"]
            script = run["script"]
        else:
            start, end, direction = run
            script = None
        for gid, cluster, *position in shape(hbfont, text[start:end], direction, features, script, character_clusters):
            result.append([gid, start + cluster, *position])
    return result


def glyph_boxes(font, rows, bounds_by_name):
    x = y = 0
    result = []
    order = font.getGlyphOrder()
    outlines = font.getGlyphSet()
    cmap = font.getBestCmap()
    mark_names = {name for cp, name in cmap.items() if unicodedata.category(chr(cp)).startswith("M")}
    gdef = font["GDEF"].table.GlyphClassDef if "GDEF" in font else None
    if gdef:
        mark_names.update(name for name, klass in gdef.classDefs.items() if klass == 3)
    for gid, cluster, advance, dy, dx, y_offset in rows:
        name = order[gid]
        origin = [x + dx, y + y_offset]
        # glyf extents returned by HarfBuzz may include off-curve control points.
        # Clipping and optical contact use extrema on the ink path itself.
        if name not in bounds_by_name:
            pen = BoundsPen(outlines)
            outlines[name].draw(pen)
            bounds_by_name[name] = pen.bounds
        bounds = bounds_by_name[name]
        box = ([bounds[0]+origin[0], bounds[1]+origin[1], bounds[2]+origin[0], bounds[3]+origin[1]]
               if bounds and bounds[0] < bounds[2] and bounds[1] < bounds[3] else None)
        result.append(dict(gid=gid, name=name, cluster=cluster, origin=origin,
                           advance=advance, box=box, mark=name in mark_names))
        x += advance
        y += dy
    return result


def word_layout(ttfont, hbfont, word, features=None, bounds_by_name=None):
    engine, runs = itemize(word)
    rows = shape_line(hbfont, word, runs, features)
    glyphs = glyph_boxes(ttfont, rows, bounds_by_name if bounds_by_name is not None else {})
    # Look across cluster boundaries too. A tall neighbor can hit an accent.
    positioned = [(i, g) for i, g in enumerate(glyphs) if g["box"]]
    overlaps = []
    outlines = ttfont.getGlyphSet()
    for (i, first), (j, second) in combinations(positioned, 2):
        if not (first["mark"] or second["mark"]):
            continue
        a, b = first["box"], second["box"]
        box = [max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])]
        if box[0] >= box[2] or box[1] >= box[3]:
            continue
        witness = shared_ink_sample(outlines, first, second, box)
        overlaps.append(dict(indices=[i, j], cluster=first["cluster"], box=box,
                             clusters=[first["cluster"], second["cluster"]],
                             kind="mark-mark" if first["mark"] and second["mark"] else "mark-base",
                             ink_sample=witness))
    char_to_glyphs = [[] for _ in word]
    glyph_to_chars = [[] for _ in glyphs]
    for run in runs:
        clusters = {}
        for i, glyph in enumerate(glyphs):
            if run["start"] <= glyph["cluster"] < run["end"]:
                clusters.setdefault(glyph["cluster"], []).append(i)
        starts = sorted(clusters)
        for start, stop in zip(starts, [*starts[1:], run["end"]]):
            chars = [i for i in range(start, stop) if word[i] not in PROOF_CONTROLS]
            for i in chars:
                char_to_glyphs[i] = clusters[start]
            for i in clusters[start]:
                glyph_to_chars[i] = chars
    verification = {"browser-required": "unverified", "single-direction-only": "limited-single-direction"}.get(engine, "icu-resolved")
    return dict(engine=engine, verification_status=verification, runs=runs, glyphs=glyphs, overlaps=overlaps,
                char_to_glyphs=char_to_glyphs, glyph_to_chars=glyph_to_chars,
                advance=sum(row[2] for row in rows), rows=rows)




def shared_ink_sample(outlines, first, second, box):
    """One witness proves overlap. Failure to sample one is inconclusive."""
    for u in (0.5, 0.2, 0.8):
        for v in (0.5, 0.2, 0.8):
            x = box[0] + (box[2] - box[0]) * u
            y = box[1] + (box[3] - box[1]) * v
            for glyph in (first, second):
                point = (x - glyph["origin"][0], y - glyph["origin"][1])
                pen = PointInsidePen(outlines, point)
                outlines[glyph["name"]].draw(pen)
                if not pen.getResult():
                    break
            else:
                return [x, y]
    return None


def hebrew_attachments(font):
    """Map direct default Hebrew mark-to-base anchors in the actual GPOS tables."""
    if "GPOS" not in font:
        return set()
    gpos = font["GPOS"].table
    scripts = {r.ScriptTag: r.Script for r in gpos.ScriptList.ScriptRecord}
    script = scripts.get("hebr") or scripts.get("DFLT")
    if not script or not script.DefaultLangSys:
        return set()
    lang = script.DefaultLangSys
    features = list(lang.FeatureIndex)
    if lang.ReqFeatureIndex != 0xFFFF:
        features.append(lang.ReqFeatureIndex)
    lookup_ids = {lookup for fid in features for f in [gpos.FeatureList.FeatureRecord[fid]]
                  if f.FeatureTag == "mark" for lookup in f.Feature.LookupListIndex}
    pairs = set()
    for index in lookup_ids:
        lookup = gpos.LookupList.Lookup[index]
        for sub in lookup.SubTable:
            if lookup.LookupType == 9:
                sub = sub.ExtSubTable
            if not hasattr(sub, "BaseCoverage") or not hasattr(sub, "MarkCoverage"):
                continue
            for base, record in zip(sub.BaseCoverage.glyphs, sub.BaseArray.BaseRecord):
                for mark, mr in zip(sub.MarkCoverage.glyphs, sub.MarkArray.MarkRecord):
                    if record.BaseAnchor[mr.Class] is not None:
                        pairs.add((base, mark))
    return pairs
