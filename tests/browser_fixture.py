"""Generate offline review pages from original calibration coordinates for Playwright."""
import argparse
from pathlib import Path
import re
import unicodedata

from fontstudio.build import compile_family
from fontstudio.proof import diagnostic_proof, render
from fontstudio.reader_study import create
from tests.studio_fixture import brief, drawing_set


def browser_drawing(contract, key="A", full=False, w=400):
    """Draw distinct flat and chamfered terminals for the cross-platform pixel controls."""
    drawing = drawing_set(contract, key, full=full, w=w)
    for char, glyph in drawing["glyphs"].items():
        if not glyph["contours"] or key == "C":
            continue
        outline = glyph["contours"][0]["segments"]
        if len(char) == 1 and unicodedata.category(char).startswith("M"):
            outline[:] = [["M", -12, 0], ["L", -3, 14], ["L", 5, 14], ["L", 14, -5], ["Z"]]
        elif key == "A":
            _, right_tip, roof = outline[-2]
            outline.insert(-1, ["L", right_tip - 40, roof])
        else:
            right = outline[1][1]
            outline.insert(-2, ["L", right - 65, 610])
    return drawing


def generate(folder):
    folder.mkdir(parents=True, exist_ok=True)
    ctx = {"project": "browser-fixture", "branch": "main", "head": "1" * 64}
    contract = brief()
    drawings = {key: browser_drawing(contract, key) for key in "ABC"}
    token = dict(value=430, min=380, max=460, unit="fu", source="Calibration triangle edge",
                 overridable=False)
    drawings["A"]["tokens"] = {"edge": token}
    for ch in contract["controls"]:
        drawings["A"]["glyphs"][ch]["contours"][0]["segments"][1][1] = "$edge"
    (_, comparison, _) = render(ctx, contract, drawings)
    (folder / "comparison.html").write_bytes(comparison)
    faces = re.findall(rb"application/octet-stream;base64,[a-zA-Z0-9+/=]+", comparison)
    swapped = comparison.replace(faces[0], faces[1], 1)
    (folder / "mismatched.html").write_bytes(swapped)
    _, reader, key = create(ctx, contract, drawings, seed=310)
    (folder / "reader.html").write_bytes(reader)
    (folder / "reader-key.json").write_bytes(key)
    incomplete = browser_drawing(contract)
    incomplete["glyphs"] = {k:v for k,v in incomplete["glyphs"].items() if k in (".notdef"," ","ב")}
    _, page, _ = diagnostic_proof(ctx, {"contract":contract}, incomplete)
    (folder / "diagnostic.html").write_bytes(page)

    family = brief(["niqqud", "numbers-punctuation", "english-basic"], (400, 700))
    # Two same-side vowel points intentionally share an anchor in this collision test.
    family["words"] = ["סדר", "שער B12 (3)", "בְֱ"]
    masters = {str(w): browser_drawing(family, "A", full=True, w=w) for w in family["weights"]}
    for master in masters.values():
        master["kerning"] = [["ס", "ד", -48], ["ד", "ס", -48]]
    files, _ = compile_family(masters, family)
    _, page, _ = render(ctx, family, {"Regular": masters["400"]}, production=True,
                        binaries={"Regular": files["Font-Variable.ttf"]})
    (folder / "family.html").write_bytes(page)
    _, woff, _ = render(ctx, family, {"Regular": masters["400"]}, production=True,
                        binaries={"Regular":files["Font-Variable.woff2"]})
    (folder / "woff.html").write_bytes(woff)
    # Break only the project face (not UI fonts), leaving the proof's CSP intact.
    broken = re.sub(rb"application/octet-stream;base64,[a-zA-Z0-9+/=]+",b"application/octet-stream;base64,AA==",woff)
    (folder / "broken.html").write_bytes(broken)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    generate(parser.parse_args().folder)
