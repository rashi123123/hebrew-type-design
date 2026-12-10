"""Review priorities. Weights rank attention and never waive a technical check."""

from .checks import require

CATEGORIES = ("distinction", "stroke", "counter", "balance", "spacing", "marks", "readability")
STYLE_RULES = {"OVERHANG", "TIGHT_PAIR", "INK_BALANCE", "STROKE_OUTLIER",
               "NARROW_WHITE", "SIMILAR_CONTROL_PAIR", "MARK_BOX_OVERLAP"}
PROFILES = {
    "book": (4, 3, 4, 3, 5, 4, 5),
    "screen": (5, 4, 5, 3, 4, 3, 5),
    "branding": (4, 4, 3, 5, 5, 2, 3),
    "signage": (5, 4, 5, 3, 4, 2, 5),
    "headline": (4, 4, 3, 5, 5, 2, 3),
    "religious": (4, 3, 4, 3, 4, 5, 5),
}


def validate_rubric(contract):
    require(contract.get("qa_profile", "book") in PROFILES, "INVALID_QA_PROFILE")
    weights = contract.get("qa_weights", {})
    require(isinstance(weights, dict) and set(weights) <= set(CATEGORIES), "INVALID_QA_WEIGHTS")
    require(all(type(v) in (int, float) and 0 <= v <= 10 for v in weights.values()), "INVALID_QA_WEIGHTS")

    exemptions = contract.get("qa_exemptions", [])
    require(isinstance(exemptions, list) and len(exemptions) <= 64, "INVALID_QA_EXEMPTION")
    scopes = set()
    for entry in exemptions:
        require(isinstance(entry, dict) and entry.keys() == {"rule", "scope", "reason"}
                and entry["rule"] in STYLE_RULES
                and isinstance(entry["reason"], str) and 0 < len(entry["reason"].strip()) <= 600
                and isinstance(entry["scope"], str) and 0 < len(entry["scope"].strip()) <= 128,
                "INVALID_QA_EXEMPTION")
        key = entry["rule"], entry["scope"]
        require(key not in scopes, "DUPLICATE_QA_EXEMPTION")
        scopes.add(key)


def note_intent(report, contract):
    intents = {(r["rule"], r["scope"]): r["reason"] for r in contract.get("qa_exemptions", [])}
    for f in report["findings"]:
        reason = intents.get((f["rule_id"], f["scope"]))
        if reason and f["kind"] == "optical" and f["severity"] != "block":
            f["evidence"]["design_intent"] = reason


def rubric(contract):
    validate_rubric(contract)
    profile = contract.get("qa_profile")
    if profile is None:
        use = contract["use"].lower()
        profile = next((key for key, terms in (
            ("religious", ("religious", "biblical", "מקרא", "סידור")),
            ("signage", ("sign", "שילוט", "שלט")),
            ("headline", ("headline", "כותר")),
            ("branding", ("brand", "מיתוג", "לוגו")),
            ("screen", ("screen", "מסך")),
        ) if any(term in use for term in terms)), "book")
    weights = dict(zip(CATEGORIES, PROFILES[profile]))
    weights.update(contract.get("qa_weights", {}))
    return {"profile": profile, "weights": weights, "purpose": "review priority",
            "evidence_classes": ["measurement", "heuristic", "visual_assessment", "human_judgment"],
            "visual_assessment": None, "human_judgment": None}


def review_outlines(metrics, sizes, upm, finding):
    """Flag comparisons for a reader. Scan-line samples describe local features only."""
    from statistics import median
    hebrew = {ch: m for ch, m in metrics.items() if len(ch) == 1 and "א" <= ch <= "ת"}
    stems = {}
    for ch, m in hebrew.items():
        rows = m["sections"].get("horizontal", [])
        # A stem-width proxy on split sections ignores a solid unsplit horizontal bar.
        widths = [hi - lo for row in rows if len(row["ink"]) > 1 for lo, hi in row["ink"]]
        if widths:
            stems[ch] = median(widths)
        gaps = [hi - lo for row in rows for lo, hi in row["white"]]
        if gaps:
            narrow = min(gaps) * min(sizes) / upm
            if narrow < 1:
                finding("NARROW_WHITE", "recommendation", ch,
                        "Inspect this opening at the smallest intended size and widen its inner edge if it fills.",
                        "optical", category="counter", evidence={"minimum_sample_fu": min(gaps),
                        "size_px": min(sizes), "projected_width_px": round(narrow, 3)})
        x0, _, x1, _ = m["bounds"]
        displacement = (m["centroid"][0] - (x0 + x1) / 2) / (x1 - x0)
        if abs(displacement) > 0.2:
            finding("INK_BALANCE", "recommendation", ch,
                    "Compare its ink centroid with neighboring forms at the same advance.",
                    "optical", category="balance", evidence={"horizontal_displacement_fraction": round(displacement, 3)})
    if len(stems) >= 4:
        center = median(stems.values())
        for ch, stem in stems.items():
            if stem < center * 0.5 or stem > center * 1.8:
                finding("STROKE_OUTLIER", "recommendation", ch,
                        "Compare like stems in context and inspect joins before adjusting weight.",
                        "optical", category="stroke", evidence={"sample_stem_fu": stem, "family_median_fu": center})
    for pair in ("דר", "בו", "בכ", "הח", "חת", "וי", "ון", "ךן", "סם", "גז", "טמ"):
        if not set(pair) <= hebrew.keys():
            continue
        a, b = (hebrew[ch] for ch in pair)
        if max(abs(x-y) for x,y in zip(a["bounds"], b["bounds"])) > 0.035 * upm:
            continue
        deltas = []
        for axis in ("horizontal", "vertical"):
            ra, rb = a["sections"].get(axis, []), b["sections"].get(axis, [])
            for x, y in zip(ra, rb):
                if len(x["ink"]) != len(y["ink"]):
                    deltas.append(upm)
                else:
                    deltas.extend(abs(v-w) for p,q in zip(x["ink"],y["ink"]) for v,w in zip(p,q))
        if deltas and max(deltas) <= 0.035 * upm:
            finding("SIMILAR_CONTROL_PAIR", "recommendation", pair,
                    "Read both letters in isolation and in confusable words at the specified sizes. Inspect the distinguishing join.",
                    "optical", category="distinction", path=["metrics", pair[0]],
                    evidence={"max_scan_edge_difference_fu": round(max(deltas), 2), "compared_glyphs": list(pair)})
