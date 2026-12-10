"""Diagnose compiled project fonts, with separately labelled measurements and optical review."""

import io
import unicodedata

import uharfbuzz as hb
from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

from .checks import sha
from .drawing import coverage
from .font_binary import normal_font, static_basename
from .geometry import observe, sampled_ink
from .qa_layout import hebrew_attachments, shape, shape_line, word_layout
from .bidi import itemize
from .qa_rubric import note_intent, review_outlines, rubric
from .metrics import inspect_lines
from .qa_identity import outline, mismatch
from .qa_marks import attachment_evidence, context_words, mark_distinctions, MARK_PROBES, HEBREW_REFERENCE


def _pointer(parts):
    return "/" + "/".join(str(part).replace("~", "~0").replace("/", "~1") for part in parts)


def _finding(report, rule, level, item, action, kind="technical", *, category="readability",
             evidence, path, glyphs=None, evidence_class=None):
    location = report["weight"]
    fragment = ("@wght=" + str(location)) if location is not None else ""
    report["findings"].append({
        "rule_id": rule, "rule_version": 2, "severity": level, "kind": kind,
        "scope": item, "observation": rule.lower().replace("_", " "),
        "remediation": action, "artifact_hash": report["hash"],
        "proof_ref": "sha256:" + report["hash"] + fragment + "#" + _pointer(path),
        "glyphs": glyphs if glyphs is not None else list(dict.fromkeys(item)) if item != ".notdef" else [item],
        "category": category, "evidence": evidence,
        "evidence_class": evidence_class or ("heuristic" if kind == "optical" else "measurement"),
    })


def glyph_metrics(font, required, finding):
    cmap, glyphs = font.getBestCmap(), font.getGlyphSet()
    metrics = {}
    missing = [ch for ch in sorted(required) if not cmap.get(ord(ch)) or not font.getGlyphID(cmap[ord(ch)])]
    if missing:
        finding("MISSING_COVERAGE", "block", "".join(missing), "Draw the missing characters and rebuild.",
                "scope", path=["coverage"], evidence={"missing": missing})
    for char in sorted(required | {".notdef"}):
        name = ".notdef" if char == ".notdef" else cmap.get(ord(char))
        if not name:
            continue
        g = glyphs[name]
        pen = BoundsPen(glyphs)
        g.draw(pen)
        bounds = list(pen.bounds) if pen.bounds else None
        metrics[char] = {"advance": g.width, "bounds": bounds}
        if char in (" ", "\u00a0"):
            if bounds:
                finding("SPACE_INK", "block", char, "Clear ink from the word-space glyph.", evidence={"bounds": bounds})
            if g.width <= 0:
                finding("SPACE_ADVANCE", "block", char, "Set a positive advance.", evidence={"advance": g.width})
            continue
        if not bounds or bounds[0] >= bounds[2] or bounds[1] >= bounds[3]:
            finding("EMPTY_INK", "block", char, "Draw and compile visible contours.", evidence={"bounds": bounds})
            continue
        x0, _, x1, _ = bounds
        measures = observe(g, glyphs, bounds)
        metrics[char].update(left=x0, right=g.width-x1, **measures)
        if measures["observations"]:
            finding("INSPECT_CONTOUR", "recommendation", char, "Inspect the located segments in the Bézier proof.",
                    "optical", category="stroke", evidence={"segments": measures["observations"]})
        if abs(measures["area"]) < 1:
            sampled = sampled_ink(g, glyphs, bounds)
            finding("CHECK_AREA" if sampled else "EMPTY_FILL", "warning" if sampled else "block", char,
                    "Inspect winding and cancelled contours. Confirm visible ink at the target size.",
                    "optical", category="stroke", evidence={"signed_area": measures["area"], "sample_grid": 32,
                                                            "sampled_ink": sampled})
        if (x0 < 0 or x1 > g.width) and not (len(char) == 1 and unicodedata.category(char).startswith("M")):
            finding("OVERHANG", "recommendation", char, "Check the overhang in context at the intended size.",
                    "optical", category="spacing", evidence={"left": x0, "right": g.width-x1})
    return metrics


def test_words(c, words, required, full):
    result = list(words if words is not None else c["words"])
    if full and "niqqud" in c["modules"]:
        result.extend(context_words(required))
        result.extend(["שָׁ", "שִׂ", "בְּ", "ךָ", "שָׁלוֹם", "רוּחַ", "שָּׁ", "שְּׂ", "תֹּם", "מִפִּי"])
        for ch in sorted(required):
            if len(ch) == 1 and 0x5B0 <= ord(ch) <= 0x5C7 and unicodedata.category(ch) == "Mn":
                base = {"ׁ": "ש", "ׂ": "ש", "ֺ": "ו"}.get(ch, "ב")
                result.append(base + ch)
        result.extend(ch + "ָ" for ch in "אבגדהוזחטיךכלםמןנסעףפץצקרשת")
    # Cantillation uses the scoped reference contexts and the edition-specific
    # words and windows above/below. All declared codepoints still receive glyph QA.
    if full:
        result.extend(case["word"] for case in c.get("mark_cases", []))
    return list(dict.fromkeys(result))


def check_mark_pairs(layouts, metrics, font, finding):
    cmap = font.getBestCmap()
    for base, mark in (("ב", "ּ"), ("ש", "ׁ"), ("ש", "ׂ"), ("ך", "ָ"), ("ו", "ֹ")):
        word = base + mark
        if word not in layouts or base not in metrics or not metrics[base]["bounds"]:
            continue
        glyphs = layouts[word]["glyphs"]
        b = next((g for g in glyphs if not g["mark"] and g["box"]), None)
        m = next((g for g in glyphs if g["mark"]), None)
        if any(a["strategy"] == "integrated-substitution" for a in layouts[word]["attachments"]):
            finding("INTEGRATED_MARK_REVIEW", "info", word,
                    "Inspect the mark drawn inside the substituted glyph at target size.",
                    "optical", path=["layouts", word], category="marks",
                    evidence={"separate_mark_origin": False, "glyphs": [g["name"] for g in glyphs]})
            continue
        if not b or not m or not m["box"]:
            finding("MARK_PAIR", "block", word, "Inspect the shaped mark substitution.",
                    path=["layouts", word], category="marks", evidence={"output": [g["name"] for g in glyphs]})
            continue
        left, bottom, right, top = b["box"]
        left -= b["origin"][0]
        right -= b["origin"][0]
        bottom -= b["origin"][1]
        top -= b["origin"][1]
        bmid = (left + right) / 2
        x0, y0, x1, y1 = m["box"]
        x = (x0+x1)/2 - b["origin"][0]
        y = (y0+y1)/2 - b["origin"][1]
        if mark == "ּ":
            valid = left < x < right and bottom < y < top
        elif mark in "ׁׂ":
            valid = top-80 < y < top+350 and (bmid <= x <= right+100 if mark == "ׁ" else left-100 <= x <= bmid)
        elif mark == "ֹ":
            valid = top-80 < y < top+350 and left-150 < x < right+150
        else:
            valid = bottom-350 < y < bottom+(top-bottom)/2 and left-180 < x < right+180
        if m["advance"]:
            finding("MARK_ADVANCE", "block", word,
                    "Restore the zero horizontal advance of this Hebrew combining mark.",
                    category="marks", path=["layouts", word], evidence={"mark": mark, "advance": m["advance"]})
        if not valid:
            finding("MARK_POSITION", "warning", word, "Move the attachment and inspect the exact pair.",
                    "optical", category="marks", path=["layouts", word], evidence={"center_relative_to_base": [x,y],
                    "base_bounds": [left,bottom,right,top], "advance": m["advance"]})


def check_contract_marks(font, layouts, cases, finding):
    cmap = font.getBestCmap()
    for case in cases:
        word = case["word"]
        if layouts[word]["engine"] == "browser-required":
            finding("CONTRACT_LAYOUT_REQUIRED", "block", word,
                    "Enable system ICU to validate this contract mark window.", category="marks",
                    path=["layouts", word], evidence={"mark": case["mark"], "bounds": case["bounds"]})
            continue
        positions = [g["origin"] for g in layouts[word]["glyphs"] if g["mark"] and
                     (g["name"] == cmap.get(ord(case["mark"])) or
                      "source_index" in g and word[g["source_index"]] == case["mark"])]
        x0,y0,x1,y1 = case["bounds"]
        if not positions or not all(x0 <= x <= x1 and y0 <= y <= y1 for x,y in positions):
            finding("CONTRACT_MARK_POSITION", "block", word, "Compare the mark origin with the approved proof window.",
                    category="marks", path=["layouts", word], evidence={"mark": case["mark"],
                    "origins": positions, "bounds": case["bounds"]})


def qa(raw, c, chars=None, words=None, location=None):
    font = TTFont(io.BytesIO(raw))
    hbfont = hb.Font(hb.Face(normal_font(raw)))
    if location is not None:
        hbfont.set_variations({"wght": location})
        font = instantiateVariableFont(font, {"wght": location})
    required = coverage(c) if chars is None else set(chars)
    runs, layouts = {}, {}
    report = dict(hash=sha(raw), weight=location, findings=[], runs=runs, layouts=layouts,
                  rubric=rubric(c), sizes=c["sizes"], coverage=sorted(required))

    def finding(rule, level, item, action, kind="technical", **kwargs):
        kwargs.setdefault("path", ["metrics", item])
        _finding(report, rule, level, item, action, kind, **kwargs)

    metrics = report["metrics"] = glyph_metrics(font, required, finding)
    review_outlines({ch:m for ch,m in metrics.items() if "sections" in m}, c["sizes"], font["head"].unitsPerEm, finding)
    words_to_test = test_words(c, words, required, chars is None)
    if chars is None and "niqqud" in c["modules"]:
        words_to_test = list(dict.fromkeys([*words_to_test, "וֹ"]))
    cmap = font.getBestCmap()
    aliases = {}
    for cp, name in sorted(cmap.items()):
        aliases.setdefault(name, []).append(cp)
    report["glyph_identities"] = [aliases.get(name) or name for name in font.getGlyphOrder()]
    direct_anchors = hebrew_attachments(font)
    bounds_by_name = {cmap[ord(ch)]: m["bounds"] for ch,m in metrics.items()
                      if len(ch) == 1 and ord(ch) in cmap}
    declared_words = set(c["words"]) | {case["word"] for case in c.get("mark_cases", [])}
    for word in words_to_test:
        layout = layouts[word] = word_layout(font, hbfont, word, bounds_by_name=bounds_by_name)
        layout["purpose"] = ("contract" if word in declared_words else "reference-context" if word in MARK_PROBES
                             else "mechanical-positioning-probe")
        layout["attachments"] = attachment_evidence(font, hbfont, word, layout, direct_anchors)
        if word in MARK_PROBES:
            layout["probe"] = {"purpose": MARK_PROBES[word], "source": HEBREW_REFERENCE,
                               "tradition": c.get("tradition")}
        if any(case["word"] == word for case in c.get("mark_cases", [])):
            character_rows = shape_line(hbfont, word, layout["runs"], character_clusters=True)
            if [r[:1]+r[2:] for r in character_rows] == [r[:1]+r[2:] for r in layout["rows"]]:
                for glyph, row in zip(layout["glyphs"], character_rows):
                    glyph["source_index"] = row[1]
        rows = runs[word] = layout.pop("rows")
        path = ["layouts", word]
        if layout["engine"] == "browser-required":
            required_line = word in c["words"] or any(case["word"] == word for case in c.get("mark_cases", []))
            level = "block" if chars is None and c["route"] == "Professional" and required_line else "warning"
            finding("BIDI_REVIEW_REQUIRED", level, word,
                    "Enable local ICU to resolve and validate this proof line.",
                    path=path, evidence={"engine": layout["engine"], "verification_status": "unverified"})
            continue
        if not rows or any(not row[0] for row in rows):
            finding("MISSING_SHAPED_GLYPH", "block", word, "Inspect codepoints and shaping.",
                    path=path, evidence={"missing_clusters": [r[1] for r in rows if not r[0]]})
        # NFC and NFD often both reorder a noncanonical source. Include the source
        # run and ignore only the logical indexes changed by normalization.
        reference = [r[:1] + r[2:] for r in rows]
        for form in sorted({unicodedata.normalize(f, word) for f in ("NFC", "NFD")} - {word}):
            engine, parts = itemize(form)
            if engine != "browser-required" and [r[:1] + r[2:] for r in shape_line(hbfont, form, parts)] != reference:
                finding("CANONICAL_POSITION", "block", word, "Check original and canonically normalized mark order.",
                        path=path, evidence={"normalized": form})
        if len(word) == 2 and unicodedata.combining(word[1]) and len(layout["glyphs"]) == 2:
            pair = tuple(cmap.get(ord(ch)) for ch in word)
            if any(a["strategy"] == "unresolved" for a in layout["attachments"]):
                finding("DIRECT_MARK_ANCHOR", "warning", word,
                        "Inspect the active Hebrew mark-to-base attachment or confirm the contextual alternative.",
                        "optical", category="marks", path=path,
                        evidence={"direct_hebrew_mark_base_pair": False, "glyph_names": pair, "feature_effect": "unobserved"})
        for index, clash in enumerate(layout["overlaps"]):
            # Ink inside a base bounding box is normal for many marks. A visible
            # mark/base finding needs a common filled sample in the actual glyphs.
            if clash["kind"] == "mark-base" and not clash["ink_sample"]:
                continue
            finding("MARK_INK_CONTACT" if clash["ink_sample"] else "MARK_BOX_OVERLAP",
                    "warning", word,
                    "Inspect the indicated marks and neighboring ink at target sizes. Adjust anchors or stacking clearance if unintended.",
                    "optical", category="marks", path=path+["overlaps",index],
                    glyphs=[layout["glyphs"][i]["name"] for i in clash["indices"]], evidence=clash)
        if word in c["words"]:
            parts = layout["runs"]
            unkerned = shape_line(hbfont, word, parts, {"kern":False})
            layout["kerning_delta_fu"] = layout["advance"] - sum(row[2] for row in unkerned)
            neighbors = [(i,g) for i,g in enumerate(layout["glyphs"]) if not g["mark"]]
            gaps = []
            for (i,a),(j,b) in zip(neighbors,neighbors[1:]):
                if a["box"] and b["box"]:
                    gaps.append({"indices":[i,j],"gap_fu":b["box"][0]-a["box"][2]})
            layout["visual_gaps"] = gaps
            if gaps and min(g["gap_fu"] for g in gaps) < -font["head"].unitsPerEm * 0.06:
                finding("TIGHT_PAIR", "recommendation", word, "Inspect the pair with and without kerning before revising its bearings.",
                        "optical", category="spacing", path=path+["visual_gaps"], evidence=min(gaps,key=lambda g:g["gap_fu"]))

    report["mark_distinctions"] = mark_distinctions(font, layouts)
    report["line_metrics"] = inspect_lines(font, layouts, c["words"], c["sizes"], finding)
    if chars is None:
        if "niqqud" in c["modules"]:
            check_mark_pairs(layouts, metrics, font, finding)
        check_contract_marks(font, layouts, c.get("mark_cases", []), finding)
    first = words_to_test[0] if words_to_test else None
    finding("PROOF_REQUIRED", "info", first or ".notdef",
            "Read the actual word shapes, spacing and mark positions at each target size.",
            "optical", path=["layouts",first] if first else ["metrics",".notdef"],
            evidence={"required_sizes_px":c["sizes"], "visual_review_status":"pending"})
    note_intent(report, c)
    unencoded = {r[0] for rows in runs.values() for r in rows if isinstance(report["glyph_identities"][r[0]], str)}
    report["alternate_ink"] = {str(gid): outline(font, gid) for gid in sorted(unencoded)}
    report["upm"] = font["head"].unitsPerEm
    return report


def sample_locations(c):
    weights = c["weights"]
    points = set(weights) | set(c.get("instances", []))
    for a,b in zip(weights,weights[1:]):
        points.update(a+(b-a)*f for f in (0.25,0.5,0.75))
    return sorted(points)


def compare_runs(reference, candidate, rule, position_tolerance=1, outline_tolerance=2):
    a_ids, b_ids = reference["glyph_identities"], candidate["glyph_identities"]
    for word, expected in reference["runs"].items():
        actual = candidate["runs"][word]
        problem = None
        if len(actual) != len(expected):
            problem = {"expected_count":len(expected), "actual_count":len(actual)}
        else:
            for i,(a,b) in enumerate(zip(expected, actual)):
                a_name,b_name = a_ids[a[0]],b_ids[b[0]]
                if isinstance(a_name, str) and isinstance(b_name, str):
                    different = mismatch(reference["alternate_ink"][str(a[0])],
                                         candidate["alternate_ink"][str(b[0])], outline_tolerance)
                else:
                    different = a_name != b_name
                if different or a[1] != b[1] or any(abs(x-y)>position_tolerance for x,y in zip(a[2:],b[2:])):
                    problem = {"index":i,"expected":[a_name,*a[1:]],"actual":[b_name,*b[1:]],
                               "position_tolerance_fu":position_tolerance, "edge_tolerance_fu":outline_tolerance}
                    break
        if problem:
            _finding(candidate,rule,"block",word,"Compare the indicated cluster, cmap identity and advances in both artifacts.",
                     evidence={"reference":reference["hash"],**problem},path=["layouts",word])


def family_reports(files, c):
    reports = {}
    for name,raw in files.items():
        reports[name] = [qa(raw,c)]
        if "Variable" in name:
            reports[name].extend(qa(raw,c,location=w) for w in sample_locations(c))
    for weight in [*c["weights"],*c.get("instances", [])]:
        base = static_basename(weight,c["weights"])
        ref = reports[base+".ttf"][0]
        for suffix in (".woff2",".otf"):
            lossless = suffix == ".woff2"
            compare_runs(ref, reports[base+suffix][0], "FLAVOR_SHAPING",
                         position_tolerance=0 if lossless else 1, outline_tolerance=0 if lossless else 2)
        if "Font-Variable.ttf" in reports:
            var = next(r for r in reports["Font-Variable.ttf"] if r["weight"] == weight)
            compare_runs(ref,var,"INSTANCE_SHAPING")
            for ch,m in ref["metrics"].items():
                v = var["metrics"].get(ch, {})
                if m["bounds"] and v.get("bounds") and max(abs(x-y) for x,y in zip(m["bounds"],v["bounds"])) > 2:
                    _finding(var,"INSTANCE_BOUNDS","warning",ch,"Compare the source instance outline with the variable weight.",
                             category="balance",path=["metrics",ch],evidence={"static":m["bounds"],"variable":v["bounds"],
                             "reference":ref["hash"]})
    if "Font-Variable.ttf" in reports:
        for a,b in zip(reports["Font-Variable.ttf"],reports["Font-Variable.woff2"]):
            compare_runs(a, b, "FLAVOR_SHAPING", position_tolerance=0, outline_tolerance=0)
    for samples in reports.values():
        for report in samples:
            weights = report["rubric"]["weights"]
            report["review_queue"] = sorted(
                (i for i,f in enumerate(report["findings"]) if f["kind"] == "optical"),
                key=lambda i: ("design_intent" in report["findings"][i]["evidence"],
                               -weights[report["findings"][i]["category"]]))
    return reports
