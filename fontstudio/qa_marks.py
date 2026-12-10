"""Hebrew proof contexts and observed attachments in shaped project fonts."""

import unicodedata

from .drawing import PROOF_CONTROLS
from .qa_identity import outline, mismatch
from .qa_layout import shape_line

HEBREW_REFERENCE = "https://www.unicode.org/versions/Unicode16.0.0/core-spec/chapter-9/"

# Original calibration strings. These are positioning probes, not a transcription
# or an assertion about a particular edition's spelling or pointing practice.
MARK_PROBES = {
    "וֹ": "holam on vav",
    "וֺ": "holam haser specifically on vav",
    "שָׁ": "shin dot and vowel",
    "שִׂ": "sin dot and vowel",
    "בְּ": "dagesh and sheva",
    "ךָ": "long final stem and vowel",
    "הֲֽ": "default hataf and meteg",
    "הֲ\u200dֽ": "medial meteg requested by ZWJ",
    "הֲ\u200cֽ": "left meteg requested by ZWNJ",
    "הֽ\u034fֲ": "alternate mark order retained by CGJ",
    "בְּ֖": "vowel, dagesh and disjunctive accent",
    "בְּ֖": "canonically equivalent input order",
    "ץ֜": "upper accent on a final",
}


def context_words(required):
    return [word for word in MARK_PROBES if set(word) - PROOF_CONTROLS <= required]


def attachment_evidence(font, hbfont, text, layout, direct_pairs):
    """Compare actual glyph positions with mark features toggled, at this location."""
    glyphs = layout["glyphs"]
    if not any(unicodedata.category(ch).startswith("M") and ch not in PROOF_CONTROLS for ch in text):
        return []
    rows = layout["rows"]
    separated = {g["cluster"] for g in glyphs if g["mark"]}
    changed = {}
    for feature in ("mark", "mkmk"):
        off = shape_line(hbfont, text, layout["runs"], {feature: False})
        if [row[:2] for row in rows] == [row[:2] for row in off]:
            changed[feature] = {i for i,(a,b) in enumerate(zip(rows, off)) if a[2:] != b[2:]}
    evidence = []
    for i, glyph in enumerate(glyphs):
        chars = layout["glyph_to_chars"][i]
        marks = [c for c in chars if unicodedata.category(text[c]).startswith("M")]
        if not marks:
            continue
        if glyph["mark"]:
            peers = [other for other in glyphs if other["cluster"] == glyph["cluster"] and not other["mark"]]
            direct = any((base["name"], glyph["name"]) in direct_pairs for base in peers)
            features = [feat for feat, indices in changed.items() if i in indices]
            if features:
                strategy = "feature-positioning"
            elif direct:
                strategy = "direct-coverage"
            else:
                strategy = "unresolved"
            evidence.append(dict(glyph_index=i, strategy=strategy, features=features, direct_pair=direct))
        elif glyph["cluster"] not in separated:
            # A substitution consuming a base plus mark may yield an integrated
            # glyph. Confirm it differs from the output after removing the marks.
            bases = "".join(text[c] for c in chars if c not in marks)
            if bases:
                from .bidi import itemize
                _, runs = itemize(bases)
                bare = shape_line(hbfont, bases, runs)
                if len(bare) == 1 and glyph["gid"] != bare[0][0]:
                    visible_change = mismatch(outline(font, glyph["gid"]), outline(font, bare[0][0]), 0)
                    strategy = "integrated-substitution" if visible_change else "unchanged-base-ink"
                    evidence.append(dict(glyph_index=i, strategy=strategy, features=[]))
    return evidence


def mark_distinctions(font, layouts):
    """Record positioning differences without requiring an edition to implement them."""
    cmap = font.getBestCmap()
    results = []
    for a, mark_a, b, mark_b in (
        ("וֹ", "ֹ", "וֺ", "ֺ"),
        ("הֲ\u200dֽ", "ֽ", "הֲ\u200cֽ", "ֽ"),
        ("הֽ\u034fֲ", "ֽ", "הֲ\u200cֽ", "ֽ"),
    ):
        if a not in layouts or b not in layouts:
            continue
        origins = []
        for word, ch in ((a, mark_a), (b, mark_b)):
            matches = [g for g in layouts[word]["glyphs"] if g["name"] == cmap.get(ord(ch))]
            origins.append(matches[0]["origin"] if len(matches) == 1 else None)
        status = "unmeasurable" if None in origins else ("same" if origins[0] == origins[1] else "different")
        results.append({"words":[a,b], "marks":[mark_a,mark_b], "origins":origins,
                        "origin_comparison": status, "source": HEBREW_REFERENCE})
    return results
