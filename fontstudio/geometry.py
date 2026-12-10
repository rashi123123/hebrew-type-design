"""Within-project outline observations in font units. Findings are located optical suggestions."""

from math import atan2, degrees, hypot, sqrt

from fontTools.pens.pointInsidePen import PointInsidePen

from fontTools.misc.bezierTools import segmentSegmentIntersections
from fontTools.pens.basePen import BasePen
from fontTools.pens.statisticsPen import StatisticsPen


class Segments(BasePen):
    def __init__(self, glyphs):
        super().__init__(glyphs)
        self.contours = []

    def _moveTo(self, p):
        self.contours.append([])
        self.start = p

    def _lineTo(self, p):
        self.contours[-1].append([self._getCurrentPoint(), p])

    def _qCurveToOne(self, p, q):
        self.contours[-1].append([self._getCurrentPoint(), p, q])

    def _curveToOne(self, p, q, r):
        self.contours[-1].append([self._getCurrentPoint(), p, q, r])

    def _closePath(self):
        if self.start != self._getCurrentPoint():
            self._lineTo(self.start)


def cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def cubic_loop(points):
    if len(points) != 4:
        return None
    p, q, r, s = points
    a, b, c = (
        [s[i] - 3 * r[i] + 3 * q[i] - p[i] for i in (0, 1)],
        [3 * r[i] - 6 * q[i] + 3 * p[i] for i in (0, 1)],
        [3 * (q[i] - p[i]) for i in (0, 1)],
    )
    det = cross(a, b)
    if abs(det) < 1e-8:
        return None
    total = -cross(a, c) / det
    axis = int(abs(a[1]) > abs(a[0]))
    product = total**2 + (b[axis] * total + c[axis]) / a[axis]
    disc = total**2 - 4 * product
    if disc <= 1e-8:
        return None
    t, u = (total - sqrt(disc)) / 2, (total + sqrt(disc)) / 2
    return [t, u] if 0 < t < u < 1 else None


def section_profile(glyph, glyphs, lines, bounds, axis, fraction):
    """Classify actual nonzero-winding fill between intersections of one scan line."""
    x0, y0, x1, y1 = bounds
    if axis == 0:
        fixed = y0 + fraction * (y1 - y0)
        probe = [(x0 - 1, fixed), (x1 + 1, fixed)]
    else:
        fixed = x0 + fraction * (x1 - x0)
        probe = [(fixed, y0 - 1), (fixed, y1 + 1)]
    hits = sorted({round(h.pt[axis], 4) for seg in lines for h in segmentSegmentIntersections(seg, probe)})
    spans = []
    for lo, hi in zip(hits, hits[1:]):
        mid = (hi + lo) * 0.5
        inside = PointInsidePen(glyphs, (mid, fixed) if axis == 0 else (fixed, mid))
        glyph.draw(inside)
        if inside.getResult():
            if spans and spans[-1][1] == lo:
                spans[-1][1] = hi
            else:
                spans.append([lo, hi])
    return {"at": round(fixed, 3), "ink": spans,
            "white": [[a[1], b[0]] for a, b in zip(spans, spans[1:])]}


def tangent_breaks(contours):
    result = []
    for ci, contour in enumerate(contours):
        for si, current in enumerate(contour):
            previous = contour[si - 1]
            if len(previous) == len(current) == 2:
                continue
            start, knot, end = previous[-2], current[0], current[1]
            vec = [knot[i] - start[i] for i in (0, 1)]
            nxt = [end[i] - knot[i] for i in (0, 1)]
            if not any(vec) or not any(nxt):
                continue
            angle = abs(degrees(atan2(cross(vec, nxt), sum(a*b for a,b in zip(vec,nxt)))))
            # Larger discontinuities are often deliberately drawn corners.
            if 5 < angle < 35:
                result.append(["inspect-tangent", ci, si, list(knot), round(angle, 1)])
    return result


def observe(g, glyphs, bounds):
    pen = Segments(glyphs)
    g.draw(pen)
    stats = StatisticsPen(glyphs)
    g.draw(stats)
    lines = [seg for contour in pen.contours for seg in contour]
    issues = tangent_breaks(pen.contours)
    boxes = []
    for i, seg in enumerate(lines):
        xs, ys = zip(*seg)
        box = min(xs), min(ys), max(xs), max(ys)
        if cubic_loop(seg):
            issues.append(["cubic-loop", i])
        if hypot(box[2] - box[0], box[3] - box[1]) < 2:
            issues.append(["tiny-segment", i])
        # Bound the quadratic diagnostic; report a skipped measurement.
        if len(lines) <= 384:
            for j, other in enumerate(boxes):
                if box[0] > other[2] or box[2] < other[0] or box[1] > other[3] or box[3] < other[1]:
                    continue
                for hit in segmentSegmentIntersections(seg, lines[j]):
                    if 0.0001 < hit.t1 < 0.9999 and 0.0001 < hit.t2 < 0.9999:
                        issues.append(["interior-contact", j, i, list(hit.pt)])
        boxes.append(box)
    if len(lines) > 384:
        issues.append(["contact-sampling-limit", len(lines)])
    x0, y0, x1, y1 = bounds
    probes = [
        [(x0 - 1, (y0 + y1) / 2), (x1 + 1, (y0 + y1) / 2)],
        [((x0 + x1) / 2, y0 - 1), ((x0 + x1) / 2, y1 + 1)],
    ]
    cuts = [
        [list(hit.pt) for seg in lines for hit in segmentSegmentIntersections(seg, probe)]
        for probe in probes
    ]
    sections = {name: [section_profile(g, glyphs, lines, bounds, axis, fraction)
                       for fraction in (0.25, 0.5, 0.75)]
                for axis, name in enumerate(("horizontal", "vertical"))} if len(lines) <= 384 else {}
    return {
        "sections": sections,
        "area": round(stats.area, 2),
        "centroid": [stats.meanX, stats.meanY],
        "cross_sections": cuts,
        "observations": issues,
    }


def sampled_ink(glyph, glyphs, bounds):
    """Resolve zero signed area on a fine grid; intended only for ambiguous contours."""
    x0, y0, x1, y1 = bounds
    for i in range(32):
        for j in range(32):
            point = (x0 + (x1 - x0) * (i + 0.5) / 32, y0 + (y1 - y0) * (j + 0.5) / 32)
            pen = PointInsidePen(glyphs, point)
            glyph.draw(pen)
            if pen.getResult():
                return True
    return False
