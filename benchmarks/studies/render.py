"""Render proof lines with actual HarfBuzz positions and compiled font outlines."""

from html import escape
from io import BytesIO

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

from fontstudio.bidi import visual_runs
from fontstudio.qa_layout import shape_line


def plate(raw, rows, width=1100):
    height = sum(size*2+12 for size, _ in rows) + 28
    with TTFont(BytesIO(raw)) as font:
        upm = font["head"].unitsPerEm
        glyphs = font.getGlyphSet()
        shaper = hb.Font(hb.Face(raw))
        svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">',
               '<rect width="100%" height="100%" fill="white"/>']
        baseline = 20
        for size, text in rows:
            baseline += size
            engine, runs = visual_runs(text)
            if engine == "browser-required":
                raise ValueError("LOCAL_BIDI_ENGINE_REQUIRED")
            positions = shape_line(shaper, text, runs)
            if any(row[0] == 0 for row in positions):
                raise ValueError("PROOF_LINE_OUTSIDE_REPERTOIRE")
            scale = size / upm
            left = width - 25 - scale * sum(row[2] for row in positions)
            if left < 0:
                raise ValueError("PROOF_LINE_TOO_WIDE")
            svg.append(f'<g transform="translate({left:.3f} {baseline}) scale({scale} {-scale})"><title>{size}px {escape(text)}</title>')
            x = y = 0
            for gid, _, advance, dy, dx, offset in positions:
                pen = SVGPathPen(glyphs)
                glyphs[font.getGlyphName(gid)].draw(pen)
                if pen.getCommands():
                    svg.append(f'<path transform="translate({x+dx} {y+offset})" d="{pen.getCommands()}"/>')
                x += advance
                y += dy
            svg.append("</g>")
            baseline += size + 12
        return "\n".join([*svg, "</svg>"])
