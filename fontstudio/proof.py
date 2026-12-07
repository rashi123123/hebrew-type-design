"""Offline specimen from compiled fonts. Untrusted text is HTML-escaped or data encoded."""

import base64
import io
import json
import re
from hashlib import sha256
from html import escape

from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from ufo2ft import compileTTF

from .checks import encode, require, sha
from .drawing import materialize
from .font_binary import OPTIONS, binary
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
    old_css = css not in archived and re.search(rb"(:root \{.*?)(?=@font-face\{font-family:f)", archived, re.S)
    if old_css and sha(old_css[1]) == "2892a85d28493a81417149ca6132f50ddd0242fb78bb4b0358c2a2ddb7a956fe":
        archived = archived.replace(old_css[1], css, 1)
    style_start = b"<style>" + css
    script_start = b"</main>\n<script>" + script
    if (
        script_start not in archived
        or css not in archived
        or b'<details id="studio-mit">' in archived
    ):
        return archived
    if style_start in archived:
        styles, notice = interface_font()
        page = archived.replace(style_start, b"<style>" + styles.encode() + css, 1)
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
            row = glyphs.setdefault(chr(code), {"ends": list(ends), "on": topology, "xy": []})
            require(
                row["ends"] == list(ends) and row["on"] == topology, "INCOMPATIBLE_PROOF_GEOMETRY"
            )
            row["xy"].append([round(v, 3) for pair in coords for v in pair])
    return {"weights": weights, "glyphs": glyphs}


def render(context, c, drawings, production=False, binaries=None, partial=False):
    assets, cards, styles, choices = {}, [], [], []
    chars = c["controls"] + " "
    words = [w for w in c["words"] if set(w) <= set(chars)] if not production else c["words"]
    if partial:
        shared = set.intersection(*(set(d["glyphs"]) for d in drawings.values()))
        words = [w for w in c["words"] if set(w) <= shared]
        require(words, "NEED_CONTROL_WORD")
    for key, drawing in drawings.items():
        raw = (
            binaries[key]
            if binaries
            else binary(compileTTF(materialize(drawing, c["family"], meta=c), **OPTIONS))
        )
        font = TTFont(io.BytesIO(raw))
        check = qa(
            raw,
            c,
            [k for k in drawing["glyphs"] if len(k) == 1]
            if partial
            else (None if production else chars),
            words,
        )
        require(not any(f["severity"] == "block" for f in check["findings"]), "QA_BLOCKED_PROOF")
        assets[key] = {
            "hash": sha(raw),
            "chars": "".join(map(chr, sorted(font.getBestCmap()))),
            "reason": drawing["reason"],
        }
        variable = "fvar" in font
        assets[key]["bezier"] = bezier_geometry(font, sorted(c["weights"]) if variable else [400])
        if variable:
            assets[key]["weights"] = [a.minValue for a in font["fvar"].axes] + [
                a.maxValue for a in font["fvar"].axes
            ]
        styles.append(
            "@font-face{font-family:f"
            + key
            + (";font-weight:1 1000" if variable else "")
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
            '<div class="curve-panel" hidden></div>'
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
        "partial": partial or not production,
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
    }
    page = re.sub(r"@@([A-Z]+)@@", lambda m: values[m[1]], template)
    return proof, page.encode(), model
