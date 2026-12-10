"""Emit six outline-only SVG sheets at identical sizes from the compiled study fonts."""

import argparse
from hashlib import sha256
from html import escape
from io import BytesIO
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
from ufo2ft import compileTTF

from examples.shelf_controls import WORDS, drawing
from fontstudio.drawing import materialize
from fontstudio.font_binary import OPTIONS, binary


def sheet(refined, direction='A'):
    source = materialize(drawing(refined, direction), "Shelf Control Study")
    raw = binary(compileTTF(source, **OPTIONS))
    with TTFont(BytesIO(raw)) as font:
        glyphs = font.getGlyphSet()
        hbfont = hb.Font(hb.Face(raw))
        upm = font["head"].unitsPerEm
        marks = ['<svg xmlns="http://www.w3.org/2000/svg" width="850" height="350" viewBox="0 0 850 350">',
                 f'<desc>Compiled font SHA-256 {sha256(raw).hexdigest()}</desc>',
                 '<rect width="850" height="350" fill="white"/>']
        for size, baseline, phrase in (
            (76, 94, " ".join(WORDS)), (32, 157, " ".join(WORDS)),
            (18, 209, " ".join(WORDS)), (56, 315, "ד ר    ב כ    ה ו"),
        ):
            buffer = hb.Buffer()
            buffer.add_str(phrase)
            buffer.guess_segment_properties()
            buffer.language = "he"
            hb.shape(hbfont, buffer)
            scale = size / upm
            width = sum(p.x_advance for p in buffer.glyph_positions) * scale
            marks.append(f'<g transform="translate({824 - width:.4f} {baseline}) scale({scale} {-scale})">')
            marks.append(f"<title>{size} px — {escape(phrase)}</title>")
            x, y = 0, 0
            for info, pos in zip(buffer.glyph_infos, buffer.glyph_positions):
                pen = SVGPathPen(glyphs)
                glyphs[font.getGlyphName(info.codepoint)].draw(pen)
                if pen.getCommands():
                    marks.append(f'<path transform="translate({x + pos.x_offset} {y + pos.y_offset})" d="{pen.getCommands()}"/>')
                x += pos.x_advance
                y += pos.y_advance
            marks.append("</g>")
    return "\n".join([*marks, "</svg>"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new local output directory")
    dest = parser.parse_args().directory
    dest.mkdir(mode=0o700)
    for direction in "ABC":
        for stage in ("initial", "refined"):
            (dest / f"{direction}-{stage}.svg").write_text(sheet(stage == "refined", direction), encoding="utf-8")
