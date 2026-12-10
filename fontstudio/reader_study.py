"""Local reader trials from first-party drawings. Keep the administrator key separate."""
from dataclasses import dataclass
from hashlib import sha256
from html import escape
from io import BytesIO
from itertools import combinations
import random
import secrets
import unicodedata

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
from ufo2ft import compileTTF

from .checks import encode, require, sha
from .drawing import materialize
from .font_binary import OPTIONS, binary
from .proof import b64
from .qa_layout import word_layout
from .runtime import ASSET_DIRECTORY


@dataclass
class Face:
    font: TTFont
    hbfont: hb.Font
    digest: str
    name: str


def _stimulus(face, text, size):
    layout = word_layout(face.font, face.hbfont, text)
    glyphs = layout["glyphs"]
    if not glyphs or any(g["gid"] == 0 for g in glyphs):
        return None
    boxes = [g["box"] for g in glyphs if g["box"]]
    if not boxes:
        return None
    # No horizontal fitting or decorations. The same font unit spans the same
    # number of CSS pixels in every trial. Keep enough room for marks/overhangs.
    upm = face.font["head"].unitsPerEm
    left = min(0, *(b[0] for b in boxes))
    right = max(layout["advance"], *(b[2] for b in boxes))
    top = max(face.font["hhea"].ascent, *(b[3] for b in boxes))
    bottom = min(face.font["hhea"].descent, *(b[1] for b in boxes))
    width, height = right - left, top - bottom
    paths = []
    outlines = face.font.getGlyphSet()
    for glyph in glyphs:
        pen = SVGPathPen(outlines)
        outlines[glyph["name"]].draw(pen)
        if pen.getCommands():
            x, y = glyph["origin"]
            paths.append(f'<path transform="translate({x} {y})" d="{escape(pen.getCommands())}"/>')
    return (f'<svg width="{width*size/upm:.4f}" height="{height*size/upm:.4f}" '
            f'viewBox="{left} {-top} {width} {height}" role="img" aria-label="דגימת אותיות">'
            '<g transform="scale(1,-1)">' + ''.join(paths) + '</g></svg>')


def create(context, contract, drawings, seed=None):
    """Return (study_id, blinded participant HTML bytes, private scoring-key bytes)."""
    require(1 <= len(drawings) <= 6, "NEED_STUDY_DRAWINGS")
    seed = secrets.randbits(128) if seed is None else seed
    require(type(seed) is int and 0 <= seed < 2**128, "INVALID_STUDY_SEED")
    rng = random.Random(seed)
    labels = [f"S-{code:03}" for code in rng.sample(range(100, 1000), len(drawings))]
    faces = {}
    for label, (name, drawing) in zip(labels, sorted(drawings.items())):
        raw = binary(compileTTF(materialize(drawing, contract["family"], meta=contract), **OPTIONS))
        faces[label] = Face(TTFont(BytesIO(raw)), hb.Font(hb.Face(raw)), sha(raw), name)
    unique = {face.digest for face in faces.values()}
    require(len(unique) == len(faces), "DUPLICATE_STUDY_DRAWING")
    words = list(dict.fromkeys(contract["words"]))[:8]
    sizes = sorted({min(contract["sizes"]), max(contract["sizes"])})
    cases = []
    for word in words:
        for size in sizes:
            stimuli = {code: _stimulus(face, word, size) for code, face in faces.items()}
            if not all(stimuli.values()):
                continue
            for code in faces:
                cases.append(("transcribe", word, size, [code], [stimuli[code]]))
            for a, b in combinations(faces, 2):
                pair = [a, b]
                rng.shuffle(pair)
                cases.append(("compare", word, size, pair, [stimuli[label] for label in pair]))
    require(cases, "NO_COMMON_SHAPED_STUDY_TEXT")
    rng.shuffle(cases)
    trials, stimuli = [], []
    for index, (task, text, size, codes, images) in enumerate(cases, 1):
        trial_id = f"T{index:03}"
        trials.append(dict(id=trial_id, task=task, text=text, size_px=size, labels=codes))
        stimuli.append(f'<section hidden data-trial="{trial_id}" data-task="{task}" data-size="{size}">'
                       + ''.join(f'<figure><figcaption>{code}</figcaption>{image}</figure>'
                                 for code, image in zip(codes, images)) + '</section>')
    key = dict(version=1, seed=seed, project=context["project"], revision=context["head"],
               branch=context["branch"], outlines="compiled TTF shaped by HarfBuzz", weight=400,
               kerning=True, faces={n: dict(direction=f.name, sha256=f.digest) for n,f in faces.items()},
               trials=trials)
    ident = sha(encode(key))
    key["study_id"] = ident
    template = (ASSET_DIRECTORY / "reader-study.html").read_text(encoding="utf-8")
    javascript = (ASSET_DIRECTORY / "reader-study.js").read_bytes()
    page = (template.replace("@@ID@@", ident).replace("@@TRIALS@@", ''.join(stimuli))
            .replace("@@HASH@@", b64(sha256(javascript).digest()))
            .replace("@@JS@@", javascript.decode()))
    return ident, page.encode("utf-8"), encode(key)


def score(key, responses):
    """Describe submitted observations; absent trials remain unanswered."""
    require(key.get("version") == 1 and responses.get("version") == 1
            and responses.get("study_id") == key.get("study_id")
            and sha(encode({k:v for k,v in key.items() if k != "study_id"})) == key["study_id"],
            "STUDY_ID_MISMATCH")
    expected = {r["id"]: r for r in key["trials"]}
    results = []
    seen = set()
    rows = responses.get("responses")
    require(isinstance(rows, list) and len(rows) <= len(expected), "INVALID_STUDY_RESPONSES")
    for row in rows:
        require(isinstance(row, dict) and isinstance(row.get("id"), str)
                and row["id"] in expected and row["id"] not in seen, "INVALID_STUDY_TRIAL")
        ident = row["id"]
        seen.add(ident)
        trial = expected[ident]
        answer = row.get("answer")
        require(isinstance(answer, str) and len(answer) <= 256, "INVALID_STUDY_ANSWER")
        if trial["task"] == "transcribe":
            observation = dict(match=unicodedata.normalize("NFC", answer) ==
                                     unicodedata.normalize("NFC", trial["text"]), response=answer)
        else:
            require(answer in [*trial["labels"], "tie"], "INVALID_STUDY_ANSWER")
            observation = dict(preferred=answer, direction=key["faces"][answer]["direction"] if answer != "tie" else None)
        results.append(dict(id=ident, task=trial["task"], text=trial["text"], size_px=trial["size_px"],
                            directions=[key["faces"][x]["direction"] for x in trial["labels"]], **observation))
    transcriptions = [r for r in results if r["task"] == "transcribe"]
    return dict(study_id=key["study_id"], provenance="local responses, participant identity unverified",
                answered=len(results), unanswered=len(expected)-len(results),
                exact_nfc_transcriptions=sum(r["match"] for r in transcriptions),
                transcriptions=len(transcriptions), observations=results)
