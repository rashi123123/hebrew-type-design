# Drawing with shared landmarks

All coordinates, advances, anchors, kerning and offsets use the existing 1,000-unit em. Keep each drawn master explicit. Author a stroke, its inner wall and the junction it reaches as related landmarks. Draw its light and heavy transitions independently, with compatible contour order and corresponding points. The production compiler interpolates the authored masters.

A scalar token keeps its existing fields. A derived token takes `derive` in place of `value`. Both the drawing and a derived token may use the same bounded expression, an offset plus a sum of named token values multiplied by their coefficients. Each expression has at most 32 terms. Derived dependencies must be acyclic. The implementation interprets numbers and token names locally.

```json
{
  "stem": {"value":73,"min":58,"max":90,"unit":"fu","source":"Measured inside the main right stem","overridable":true},
  "spine": {"value":437,"min":420,"max":450,"unit":"fu","source":"Outer right wall","overridable":false},
  "inside": {"derive":{"offset":0,"terms":{"spine":1,"stem":-1}},"min":325,"max":405,"unit":"fu","source":"Inner edge of right stem","overridable":false}
}
```

Use `"$inside"` as an x coordinate on ד and ה. Moving the shared outside wall moves the inside edge by the same amount. Changing stem width moves only the inside edge. `"overrides":{"stem":68}` on a particular glyph applies its optical correction locally, including any derived coordinates. Set the glyph's reason for that correction in its origin or the revision's reason. Use the normal proposal and impact workflow when changing shared values.

| Decision | Landmarks to link | Check in the proof |
|---|---|---|
| Stroke and contrast | Independent stem and bar tokens control their respective inner edges. | Compare vertical and horizontal sections away from junctions. |
| Counter width and height | Derive opposing inner walls and roof underside from separate coordinates. | Smallest enclosed white opening in ס at the heaviest weight. |
| Corner and terminal roundness | Author cubic tangents using a radius offset along each connecting edge. Give the outside and inside turns different radii. | Smooth tangent alignment, clear difference between ד and ר. |
| Serif size | Draw the tip from the edge plus a serif length. Keep bracket entry, bracket depth and tip thickness independent. | A visible terminal at reading size and clearance against the next glyph. |
| Diagonal and junction compensation | Move the inside control points toward or away from the junction while the outer edge remains fixed. | A continuous diagonal without a dark spot in א or wobbly knees in צ. |
| Overshoot and optical balance | Extend only the relevant curve extremum beyond the flat roof or baseline. Adjust the inner contour separately. | A round form sitting at the same apparent height as a flat form. |
| Bearings and pair spacing | Express advance as outer right edge plus right bearing. Place the left ink edge with its own token. Pair values also accept an expression. | Both directions in a word and the actual HarfBuzz kern delta. |

The optional contract field `vertical_metrics` sets integer `ascender`, `descender` and `line_gap` values. Without it, the compiler derives a common line box from the family, with an em-sized floor. Static fonts, UFOs and variable masters share that box. Windows clipping bounds include glyph ink and attachment chains across anchor classes. Repeated attachments are sampled to at least the longest mark sequence in the declared proof words and mark cases, with a minimum of three. Inspect actual stacked text and successive lines with the contract's target leading.

## Reproduce the calibration study

From the repository root with the dependencies installed, run the following commands. The study programs write examples for the six control letters of a fictional shelf label. They supply continuous outlines with independent landmarks for the roof, stem, bar, bowl and bearings. The initial and revised states are kept in source control.

```sh
python -m examples.shelf_controls brief
python -m examples.shelf_controls initial
python -m examples.shelf_controls refined --direction A
python -m examples.shelf_controls refined --direction B
python -m examples.shelf_controls refined --direction C
python -m examples.shelf_proof ../shelf-proof
```

Open `A-initial.svg` and `A-refined.svg` at their natural dimensions. Each page uses the same shaping engine, baseline and scale. The first three lines show ברכה דבר הדר רוב at 76, 32 and 18 px, the last line shows ד ר, ב כ and ה ו at 56 px. Each SVG preserves paths from its actual compiled TTF and records the TTF digest. In the revision the right projection on ד grows from 12 to 54 units with 18 extra units of advance. The highest point of the detached ה leg drops from 466 to 401. The local ו stem changes from 68 to 75.

**Direction B** uses broad folded planes. Straight diagonal corners connect the roof, stem and foot. The edit gives ו a flat cap and lifts the lower terminal of כ. **Direction C** uses rising roofs, returning pen curves and oblique exits. The edit extends the outside exit on ד and gives the narrow ו more ink near its foot. Use the same file pairs prefixed with B or C to compare these forms.
