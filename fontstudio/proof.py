"""Offline specimen from compiled fonts. Untrusted text is HTML-escaped or data encoded."""

import base64
import io
import json
import re
from hashlib import sha256
from html import escape

import uharfbuzz as hb
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from ufo2ft import compileTTF

from .checks import encode, require, sha
from .drawing import PROOF_CONTROLS, glyph_name, materialize
from .font_binary import OPTIONS, binary, normal_font
from .qa_layout import word_layout
from .quality import qa
from .runtime import ASSET_DIRECTORY, SKILL_DIRECTORY
from .ui_font import interface_directory, verified_files


def b64(data):
    return base64.b64encode(data).decode("ascii")


def segments(name, caption, options, selected):
    items = []
    for value, label in options:
        checked = " checked" if value == selected else ""
        items.append(
            f'<label><input type="radio" name="{name}" value="{escape(value, quote=True)}"{checked}>'
            f"<span>{escape(label)}</span></label>"
        )
    return f'<fieldset id="{name}" class="segments"><legend>{caption}</legend><div>{"".join(items)}</div></fieldset>'


def software_notice():
    license_text = (SKILL_DIRECTORY / "LICENSE").read_text(encoding="utf-8")
    return (
        '<details id="studio-mit"><summary>רישיון קוד ממשק ההגהה</summary>'
        '<pre lang="en" dir="ltr">' + escape(license_text) + "</pre></details>"
    )


def interface_font():
    directory = interface_directory()
    resources = verified_files(directory)
    styles = []
    for weight, variant in ((400, "Regular"), (500, "Medium")):
        raw = resources[f"IBMPlexSansHebrew-{variant}.woff2"]
        styles.append(
            "@font-face{font-family:'Studio Hebrew UI';font-weight:"
            + str(weight)
            + ";src:url(data:"
            + "font/woff2;"
            + "base64,"
            + b64(raw)
            + ") format('woff2');"
            + "unicode-range:U+0590-05FF,U+20AA,U+FB1D-FB4F}"
        )
    notice = escape(resources["OFL.txt"].decode())
    return "".join(styles), (
        "<footer><details><summary>רישיון פונט הממשק</summary>"
        '<pre lang="en" dir="ltr">' + notice + "</pre></details>" + software_notice() + "</footer>"
    )


def _interface_copy(archived):
    """Add missing display assets or notices to compatible proofs without editing the archive."""
    css = (ASSET_DIRECTORY / "specimen.css").read_bytes()
    script = (ASSET_DIRECTORY / "specimen.js").read_bytes()
    # Older pages keep their original markup, script and CSP digest. Add missing
    # notices only to a known studio template, without installing new controls.
    css_match = re.search(rb"(:root \{.*?)(?=@font-face\{font-family:f)", archived, re.S)
    js_match = re.search(rb"</main>\n<script>(.*?)</script>", archived, re.S)
    known_css = {sha(css), "65efa4dc3f36820b3bfbf23810b1885d49cc37e2bf3add2d33678d5bef58dfc8", "b94e6ed4e07b6cbcf5ba573cd1e53a21581e0008f7c18a3077a8e1930d46677d",
                 "2892a85d28493a81417149ca6132f50ddd0242fb78bb4b0358c2a2ddb7a956fe"}
    known_js = {sha(script), "ee23864fe8165a09e5d5dc94443c75db9f7bab3dab68f489dd8cd479c92a4aa0", "9047320862f88f73c58b2671560f18cb71e61c9ede9f84e298e4d1590022e9d8"}
    if not css_match or not js_match or sha(css_match[1]) not in known_css or sha(js_match[1]) not in known_js:
        return archived
    archived_css = css_match[1]
    if sha(archived_css) == "2892a85d28493a81417149ca6132f50ddd0242fb78bb4b0358c2a2ddb7a956fe":
        archived = archived.replace(archived_css, css, 1)
        archived_css = css
    style_start = b"<style>" + archived_css
    script_start = b"</main>\n<script>" + js_match[1]
    if b'<details id="studio-mit">' in archived:
        return archived
    if style_start in archived:
        styles, notice = interface_font()
        page = archived.replace(style_start, b"<style>" + styles.encode() + archived_css, 1)
        page = page.replace(script_start, notice.encode() + b"\n" + script_start, 1)
    else:
        footer_end = b"</footer>\n" + script_start
        if footer_end not in archived:
            return archived
        page = archived.replace(footer_end, software_notice().encode() + footer_end, 1)
    return page


def _proof_rights(raw, contract):
    """Update only the rights fields of an archived project TTF for display."""
    with TTFont(io.BytesIO(raw), recalcTimestamp=False) as font:
        changed = False
        if "embedding" in contract and font["OS/2"].fsType != contract["embedding"]:
            font["OS/2"].fsType = contract["embedding"]
            changed = True
        names = font["name"]
        for field, ident in (("notices", 0), ("license", 13), ("license_url", 14)):
            if field not in contract:
                continue
            wanted = contract[field]
            current = {r.toUnicode() for r in names.names if r.nameID == ident}
            if current != ({wanted} if wanted else set()):
                names.removeNames(nameID=ident)
                if wanted:
                    names.setName(wanted, ident, 3, 1, 0x409)
                changed = True
        return binary(font) if changed else raw


def display_copy(archived, contract=None):
    """Keep the archived proof and feedback identity while correcting its display copy."""
    page = _interface_copy(archived)
    if contract and b'<meta name="studio-proof-rights" content="1">' not in page:
        model_tag = re.search(rb'<body data-model="([^"]+)">', page)
        require(model_tag, "UNRECOGNIZED_ARCHIVED_PROOF")
        model = json.loads(base64.b64decode(model_tag[1], validate=True))
        replacements = {}
        font_data = rb"application/octet-stream;" + rb"base64,([A-Za-z0-9+/=]+)"
        for match in re.finditer(font_data, page):
            raw = base64.b64decode(match[1], validate=True)
            old_hash = sha(raw)
            updated = _proof_rights(raw, contract)
            replacements[old_hash] = sha(updated)
            if updated != raw:
                page = page.replace(match[0], match[0].replace(match[1], base64.b64encode(updated)))
        require(set(replacements) == {a["hash"] for a in model["assets"].values()},
                "ARCHIVED_FONT_MISMATCH")
        if any(old != new for old, new in replacements.items()):
            for asset in model["assets"].values():
                asset["hash"] = replacements[asset["hash"]]
            page = page.replace(model_tag[0], b'<body data-model="' + base64.b64encode(encode(model)) + b'">', 1)
            page = page.replace(b"<main>", "<main><p>עותק הגהה עם פרטי הרישוי של הגרסה השמורה.</p>".encode(), 1)
    if page != archived and b'<meta name="studio-source-sha256"' not in page:
        provenance = f'<meta name="studio-source-sha256" content="{sha(archived)}">'.encode()
        page = page.replace(b"<style>", provenance + b"<style>", 1)
    return page


def bezier_geometry(font, weights):
    """Keep the compiled on/off-curve topology once and coordinates at each master."""
    glyphs = {}
    for weight in weights:
        instance = instantiateVariableFont(font, {"wght": weight}) if "fvar" in font else font
        table = instance["glyf"]
        for code, name in instance.getBestCmap().items():
            coords, ends, flags = table[name].getCoordinates(table)
            if not coords:
                continue
            topology = [int(flag & 1) for flag in flags]
            row = glyphs.setdefault(chr(code), {"ends": list(ends), "on": topology, "xy": [], "advance": []})
            require(
                row["ends"] == list(ends) and row["on"] == topology, "INCOMPATIBLE_PROOF_GEOMETRY"
            )
            row["advance"].append(instance["hmtx"][name][0])
            row["xy"].append([round(v, 3) for pair in coords for v in pair])
    return {"weights": weights, "glyphs": glyphs, "ascent": font["hhea"].ascent,
            "descent": font["hhea"].descent, "upm": font["head"].unitsPerEm}


def _glyph_path(glyphs, name):
    pen = SVGPathPen(glyphs)
    glyphs[name].draw(pen)
    return pen.getCommands()


def parameter_studies(drawing, contract):
    """Re-evaluate bounded design coordinates on copies of the actual control drawings."""
    tokens = drawing.get("tokens", {})
    controls = [ch for ch in contract["controls"] if ch in drawing["glyphs"]]
    studies = {}
    sources = [(k, s) for k, s in sorted(tokens.items()) if "value" in s and s["min"] != s["max"]]
    for key, spec in sources[:8]:
        variants = []
        for value in sorted({spec["min"], spec["value"], spec["max"]}):
            variant = {**drawing, "tokens": {**tokens, key: {**spec, "value": value}}}
            try:
                ufo = materialize(variant, contract["family"])
            except ValueError:
                # Derived coordinates and dependent advances must stay in their own bounds.
                continue
            glyphs = {}
            for ch in controls:
                name = glyph_name(ch)
                bounds = BoundsPen(ufo)
                ufo[name].draw(bounds)
                glyphs[ch] = [_glyph_path(ufo, name), ufo[name].width, bounds.bounds]
            variants.append({"value": value, "glyphs": glyphs})
        if len({encode(v["glyphs"]) for v in variants}) > 1:
            studies[key] = {"default": spec["value"], "variants": variants}
        if len(studies) == 4:
            break
    return studies


def layout_studies(font, raw, report, proof_words, locations):
    """Keep a bounded selection of actual shaped outlines at the report's location."""
    layouts = report.get("layouts", {})
    marked = [w for w in layouts if any(g["mark"] for g in layouts[w]["glyphs"])]
    # Lead with actual conflicts, including explicit mark cases beyond the first proof words.
    conflicts = [w for w in marked if layouts[w]["overlaps"]]
    cases = list(dict.fromkeys([*conflicts[:4], *marked[:4], *proof_words[:4]]))
    supported = {chr(cp) for cp in font.getBestCmap()} | PROOF_CONTROLS
    cases = [w for w in cases if w in layouts and layouts[w].get("glyphs") and set(w) <= supported]
    hbfont = hb.Font(hb.Face(normal_font(raw)))
    states = {}
    for weight in locations:
        instance = font
        if "fvar" in font:
            hbfont.set_variations({"wght": weight})
            instance = instantiateVariableFont(font, {"wght": weight})
        rows = {}
        for word in cases:
            on = word_layout(instance, hbfont, word)
            off = word_layout(instance, hbfont, word, features={"kern":False})
            for state in (on, off):
                state.pop("rows", None)
                state["kerning_delta_fu"] = on["advance"] - off["advance"]
                neighbors = [(i,g["box"]) for i,g in enumerate(state["glyphs"]) if not g["mark"]]
                state["visual_gaps"] = [{"indices":[i,j], "gap_fu":b[0]-a[2]}
                                        for (i,a),(j,b) in zip(neighbors,neighbors[1:]) if a and b]
            rows[word] = {"on":on, "off":off}
        glyphs = instance.getGlyphSet()
        names = {g["name"] for row in rows.values() for run in row.values() for g in run["glyphs"]}
        states[str(weight)] = {"cases":rows, "paths":{n:_glyph_path(glyphs,n) for n in sorted(names)}}
    return {"cases":dict.fromkeys(cases, True), "states":states, "weight":font["OS/2"].usWeightClass,
            "local_bidi_available":any(r["engine"].startswith("icu-") for r in layouts.values()),
            "characters": {name: chr(cp) for cp, name in font.getBestCmap().items()},
            "unmeasured":{w:r["engine"] for w,r in layouts.items() if r["engine"] == "browser-required"}}


def diagnostic_proof(context, project, drawing=None):
    """Read-only view, including unfinished or blocked input. Never records a review target."""
    drawings = {"Diagnostic": drawing} if drawing is not None else (
        {"Regular": project["masters"]["400"]} if "400" in project.get("masters",{}) else project.get("directions",{}))
    require(drawings, "NEED_DIAGNOSTIC_DRAWING")
    return render(context, project["contract"], drawings, diagnostic=True)


def render(context, c, drawings, production=False, binaries=None, partial=False, diagnostic=False):
    assets, cards, styles, choices = {}, [], [], []
    require(drawings and all(re.fullmatch(r"[A-Za-z][A-Za-z0-9]{0,30}", k) for k in drawings),
            "INVALID_PROOF_ID")
    chars = c["controls"] + " "
    words = [w for w in c["words"] if set(w) <= set(chars) | PROOF_CONTROLS] if not production else c["words"]
    if partial or diagnostic:
        shared = set.intersection(*(set(d["glyphs"]) for d in drawings.values()))
        words = [w for w in c["words"] if set(w) <= shared | PROOF_CONTROLS]
        if diagnostic and not words:
            words = ["".join(ch for ch in c["controls"] if ch in shared)]
        require(words, "NEED_CONTROL_WORD")
    for key, drawing in drawings.items():
        raw = (
            binaries[key]
            if binaries
            else binary(compileTTF(materialize(drawing, c["family"], meta=c), **OPTIONS))
        )
        font = TTFont(io.BytesIO(raw))
        scope = ([k for k in drawing["glyphs"] if len(k) == 1] if partial else
                 (None if production or diagnostic else chars))
        check = qa(raw, c, scope, words)
        require(diagnostic or not any(f["severity"] == "block" for f in check["findings"]), "QA_BLOCKED_PROOF")
        assets[key] = {
            "hash": sha(raw),
            "chars": "".join(map(chr, sorted(font.getBestCmap()))),
            "reason": drawing["reason"], "format":font.flavor or ("otf" if "CFF " in font else "ttf"),
            "blocks":[f for f in check["findings"] if f["severity"] == "block"] if diagnostic else [],
            "weight":font["OS/2"].usWeightClass,
        }
        variable = "fvar" in font
        locations = sorted(set(c["weights"] + c.get("instances", []) +
                           [(a+b)//2 for a,b in zip(c["weights"], c["weights"][1:])])) if variable else [assets[key]["weight"]]
        assets[key]["bezier"] = bezier_geometry(font, locations) if "glyf" in font else {
            "weights":locations, "glyphs":{}, "upm":font["head"].unitsPerEm}
        # Bound serialized proof size. Other positions remain available in the live font.
        measured = locations if len(locations) <= 9 else sorted(
            {400, *(locations[round(i*(len(locations)-1)/7)] for i in range(8))})
        assets[key]["layout"] = layout_studies(font, raw, check, words, measured)
        if not production and not partial:
            assets[key]["parameters"] = parameter_studies(drawing, c)
        if variable:
            assets[key]["weights"] = [a.minValue for a in font["fvar"].axes] + [
                a.maxValue for a in font["fvar"].axes
            ]
        styles.append(
            "@font-face{font-family:f"
            + key
            + (";font-weight:1 1000" if variable else ";font-weight:" + str(assets[key]["weight"]))
            + ";src:url(data:application/octet-stream;"
            + "base64,"
            + b64(raw)
            + ")} .f"
            + key
            + "{font-family:f"
            + key
            + "}"
        )
        label = {"Before": "לפני", "After": "אחרי", "Regular": "רגיל"}.get(key, key)
        title = "כיוון " + label if key in ("A", "B", "C") else label
        notes = "".join(
            "<p><strong>" + caption + "</strong> " + escape(drawing[field]) + "</p>"
            for field, caption in (("strength", "יתרון"), ("weakness", "לבדיקה"))
            if field in drawing
        )
        cards.append(
            f"<article><h3>{escape(title)}</h3>"
            f'<div class="sample f{key}" data-dir="{key}"></div>'
            '<p class="font-status" role="status"></p>'
            '<div class="curve-panel" hidden></div><div class="layout-panel" hidden></div>'
            '<div class="parameter-panel" hidden></div>'
            f'<div class="target f{key}" aria-label="מילות ההגהה בגדלי היעד"></div>'
            f'<div class="notes"><p>{escape(drawing["reason"])}</p>{notes}</div>'
            f'<details><summary>גיליון אותיות וסימנים</summary><div class="atlas f{key}"></div></details></article>'
        )
        choices.append((key, title))
    script = (ASSET_DIRECTORY / "specimen.js").read_bytes()
    css = (ASSET_DIRECTORY / "specimen.css").read_text(encoding="utf-8")
    model = {
        **context,
        "assets": assets,
        "words": words,
        "sizes": c["sizes"],
        "partial": partial or not production, "purpose":"diagnostic" if diagnostic else "review",
        "v": 1,
    }
    template = (ASSET_DIRECTORY / "specimen.html").read_text(encoding="utf-8")
    ui_styles, notice = interface_font()
    controls = {
        "PAGE": segments("page", "תצוגה", [("", "הכול יחד"), *choices], "")
        if len(choices) > 1
        else "",
        "CHOICE": segments("choice", "כיוון למשוב", choices, choices[0][0]),
        "TRAIT": segments(
            "trait",
            "שינוי מבוקש",
            [
                ("", "חופשי"),
                ("spacing", "ריווח"),
                ("width", "רוחב"),
                ("terminal_roundness", "עיגול קצה"),
                ("stroke", "עובי קו"), ("contrast", "ניגוד עוביים"), ("counter", "חלל פנימי"),
                ("overshoot", "חריגה אופטית"), ("kerning", "קרנינג"),
                ("mark_clearance", "מרווח בין סימנים"), ("distinction", "הבדלה בין אותיות"),
            ],
            "",
        ),
        "INTENT": segments(
            "intent", "כיוון השינוי", [("increase", "להגדיל"), ("decrease", "להקטין")], "increase"
        ),
        "THEME": segments("theme", "משטח הגהה", [("dark", "כהה"), ("light", "בהיר")], "dark"),
    }
    proof = sha(
        encode(
            [
                model,
                sha(script),
                css,
                template,
                controls,
                cards,
                sha(ui_styles.encode()),
                sha(notice.encode()),
            ]
        )
    )
    model["proof"] = proof
    values = {
        **controls,
        "NOTICE": notice,
        "CSS": ui_styles + css + "".join(styles),
        "SCRIPT": script.decode(),
        "HASH": b64(sha256(script).digest()),
        "MODEL": b64(encode(model)),
        "CARDS": "".join(cards),
        "PROOF": proof[:12],
        "WORD": escape(words[0], quote=True),
        "PURPOSE": '<p id="diagnosticNotice">טיוטה לאבחון · ההגהה נועדה לבדיקה מקומית בלבד.</p>' if diagnostic else "",
    }
    page = re.sub(r"@@([A-Z]+)@@", lambda m: values[m[1]], template)
    return proof, page.encode(), model
