"""Compare only the current project's control silhouettes at a common normalized size."""
from itertools import combinations

from .checks import require
from .drawing import glyph_name, materialize


def masks(drawing, contract, grid=18):
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.pens.pointInsidePen import PointInsidePen

    ufo = materialize(drawing, contract["family"])
    result = {}
    for ch in contract["controls"]:
        glyph = ufo[glyph_name(ch)]
        pen = BoundsPen(ufo)
        glyph.draw(pen)
        require(pen.bounds, "EMPTY_CONTROL")
        left, bottom, right, top = pen.bounds
        mask = 0
        for y in range(grid):
            for x in range(grid):
                probe = PointInsidePen(ufo, (left + (x + .5) * (right-left) / grid,
                                             bottom + (y + .5) * (top-bottom) / grid))
                glyph.draw(probe)
                mask = (mask << 1) | int(probe.getResult())
        result[ch] = mask
    return result


def compare_controls(drawings, contract):
    shapes = {k: masks(d, contract) for k, d in drawings.items()}
    comparisons = {}
    for a, b in combinations(sorted(shapes), 2):
        changed = {ch: (shapes[a][ch] ^ shapes[b][ch]).bit_count() for ch in contract["controls"]}
        # Ignore translations, independent x/y scaling, path ordering and imperceptible point edits.
        # At least two controls must carry visible construction differences on this proof grid.
        require(sum(n >= 4 for n in changed.values()) >= 2, "INDISTINCT_DIRECTIONS")
        comparisons[a + "/" + b] = dict(grid=18, differing_samples=changed, evidence_class="heuristic")
    return comparisons
