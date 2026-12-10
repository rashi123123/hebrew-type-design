"""Compare filled outlines of shaped, unencoded alternates across output formats."""

from math import dist
import pyclipper
from fontTools.misc.bezierTools import splitCubicAtT, splitQuadraticAtT

from .geometry import Segments

# Fixed-point clipping coordinates. Flattening and rounding errors stay below
# the cross-outline tolerance; identical TT/WOFF2 paths compare on the same grid.
GRID = 16


def _chord_error(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx*dx + dy*dy
    if not length2:
        return dist(p, a)
    t = max(0, min(1, ((p[0]-a[0])*dx + (p[1]-a[1])*dy) / length2))
    return dist(p, (a[0]+t*dx, a[1]+t*dy))


def _flatten(points, vertices):
    error = max((_chord_error(p, points[0], points[-1]) for p in points[1:-1]), default=0)
    if error <= 0.125:
        vertices.append(tuple(round(n*GRID) for n in points[-1]))
        return
    split = splitQuadraticAtT if len(points) == 3 else splitCubicAtT
    a, b = split(*points, 0.5)
    _flatten(a, vertices)
    _flatten(b, vertices)


def outline(font, gid):
    glyphs = font.getGlyphSet()
    pen = Segments(glyphs)
    glyphs[font.getGlyphName(gid)].draw(pen)
    paths = []
    for contour in pen.contours:
        if not contour:
            continue
        vertices = [tuple(round(n*GRID) for n in contour[0][0])]
        for segment in contour:
            _flatten(segment, vertices)
        if len(set(vertices)) >= 3:
            paths.append(vertices)
    # Non-zero fill preserves counters and overlap semantics across contour reorderings.
    if not paths:
        return []
    return pyclipper.SimplifyPolygons(paths, pyclipper.PFT_NONZERO)


def _dilate(paths, radius):
    if not radius or not paths:
        return paths
    offset = pyclipper.PyclipperOffset()
    offset.AddPaths(paths, pyclipper.JT_ROUND, pyclipper.ET_CLOSEDPOLYGON)
    return offset.Execute(radius * GRID)


def _outside(subject, clip):
    if not subject:
        return 0.0
    pc = pyclipper.Pyclipper()
    pc.AddPaths(subject, pyclipper.PT_SUBJECT, True)
    if clip:
        pc.AddPaths(clip, pyclipper.PT_CLIP, True)
    paths = pc.Execute(pyclipper.CT_DIFFERENCE, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO)
    return abs(sum(pyclipper.Area(path) for path in paths)) / GRID**2


def mismatch(a, b, tolerance):
    """Bidirectional filled-area containment outside the allowed edge envelope."""
    if a == b:
        return False
    return bool(_outside(a, _dilate(b, tolerance)) or _outside(b, _dilate(a, tolerance)))
