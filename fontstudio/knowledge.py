"""Select first-party drawing exercises and proof words for the commission in hand."""

import json

from .runtime import SKILL_DIRECTORY
from .drawing import PROOF_CONTROLS, coverage
from .qa_rubric import rubric


def select_cases(contract, glyphs=(), rules=(), style=None):
    """Prefer matches to current evidence. Historical suggestions do not certify a defect."""
    cases = json.loads((SKILL_DIRECTORY / "references/design/cases.json").read_text(encoding="utf-8"))
    profile = rubric(contract)["profile"]
    active_rules, active_glyphs = set(rules), set(glyphs)
    ranked = []
    for case in cases:
        matched = sorted(active_rules.intersection(case["rules"]))
        if active_rules and not matched:
            continue
        if active_glyphs and case["glyphs"] and not active_glyphs.intersection(case["glyphs"]):
            continue
        if style and style not in case["styles"]:
            continue
        fit = int(profile in case["profiles"])
        if not fit and not matched:
            continue
        # Keep fixture proof words separate from the actual contract's words.
        ranked.append((len(matched), fit, len(active_glyphs.intersection(case["glyphs"])), case["id"],
                       dict(case, matched_rules=matched, actual_sizes=contract["sizes"])))
    return [entry[-1] for entry in sorted(ranked, key=lambda e: (-e[0], -e[1], -e[2], e[3]))]


def guide(contract, production=False, rules=(), glyph_filter=(), style=None):
    directory = "references/design/"
    lessons = json.loads((SKILL_DIRECTORY / directory / "anatomy.json").read_text(encoding="utf-8"))
    controls = list(lessons) if production else contract["controls"]
    allowed = (coverage(contract) if production else set(controls + " ")) | PROOF_CONTROLS
    words = contract["words"]
    glyphs = {}
    for char in controls:
        if glyph_filter and char not in glyph_filter:
            continue
        anatomy, correction, later = lessons[char]
        glyphs[char] = dict(anatomy=anatomy, correction=correction,
                            control_words=[w for w in words if char in w and set(w) <= allowed],
                            later_word=later)
    references = [directory + "construction.md", directory + "spacing.md"]
    modules = set(contract["modules"])
    if modules.intersection({"niqqud", "biblical", "hebrew-extended", "english-basic", "editorial-punctuation"}):
        references.append(directory + "pointed-and-mixed.md")
    if len(contract["weights"]) > 1:
        references.append(directory + "parameters.md")
    profile = rubric(contract)["profile"]
    exercise = {
        "book": "הדפיסו פסקה בגודל הגוף המבוקש. סמנו רצף גגות כהה או רווח שקוטע את השורה.",
        "screen": "קראו בגודל היעד בזום ברירת מחדל. חזרו על המילה בצפיפות פיקסל אחרת וסמנו פתח שנסגר.",
        "headline": "הציבו את הכותרת המלאה ברוחב המיועד. בדקו זוגות בולטים גם ליד קצה השורה.",
        "branding": "בדקו את מילת המותג בהקטנה ולצד טקסט משני. סמנו את המפגש שבזכותו האות נשארת מזוהה.",
        "signage": "בקשו מקורא לתמלל מילת בקרה במרחק הצפייה. רשמו את המרחק, הגודל והאות שבה התלבט.",
        "religious": "קבלו רצפים מנוקדים מן המהדיר המוסמך. בדקו אשכולות ושתי שורות רצופות עם טעמים.",
    }[profile]
    return dict(cases=select_cases(contract, glyph_filter or controls, rules, style), glyphs=glyphs, target_sizes=contract["sizes"], references=references, exercise=exercise,
                use=contract["use"], stage="alphabet and support" if production else "control letters")
