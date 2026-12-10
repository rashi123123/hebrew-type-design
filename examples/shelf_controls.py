"""Original Hebrew shelf-label controls. Emit a sketch drawing or its fictional brief."""

import argparse
import json


CONTROLS = "בדהוכר"
WORDS = ["ברכה", "דבר", "הדר", "רוב"]


def parameter(value, low, high, source, local=False):
    return dict(value=value, min=low, max=high, unit="fu", source=source, overridable=local)


def place(offset=0, **terms):
    return dict(offset=offset, terms=terms)


def contour(name, *commands):
    return dict(id=name, segments=[list(command) for command in commands] + [["Z"]])


def glyph(width, *contours, **overrides):
    return dict(width=width, origin="Original shelf-label control drawing", contours=list(contours),
                overrides=overrides)


def brief():
    return dict(prompt="אות לשלט מדף קטן. אני רוצה לקרוא את המילה ברכה.", brief="תוויות מדף במרחק זרוע",
                use="שילוט", family="Shelf Control Study", controls=CONTROLS, words=WORDS,
                modules=["core-he"], sizes=[18, 32, 76], route="Quick", weights=[400])


def flat(refined=False):
    tokens = {
        "roof": parameter(650, 620, 680, "Height of the flat shelf roofs"),
        "bar": parameter(86, 74, 100, "Horizontal stroke"),
        "stem": parameter(73, 58, 90, "Vertical stroke, measured below its turn", True),
        "spine": parameter(437, 420, 450, "Outside edge of the broad letters"),
        "left": parameter(60, 48, 70, "Flat terminal inset"),
        "overshoot": parameter(8, 3, 12, "Round bowl overshoot"),
        "inside": dict(derive=place(spine=1, stem=-1), min=325, max=405,
                       unit="fu", source="Shared inside wall", overridable=False),
    }
    roof, left, outer, inner = "$roof", "$left", "$spine", "$inside"
    under, low = place(roof=1, bar=-1), place(overshoot=-1)
    shelf = place(spine=1, left=1)
    foot = place(47, spine=1)
    # Each path is a single continuous silhouette except the detached left leg of he.
    rows = {
        "ב": glyph(place(52, spine=1, left=1), contour("fold",
            ("M", left, roof), ("L", 331, roof), ("C", 407, roof, outer, 616, outer, 543),
            ("L", outer, "$bar"), ("L", foot, "$bar"), ("L", place(43, spine=1), 0),
            ("L", left, 0), ("L", place(-4, left=1), "$bar"), ("L", inner, "$bar"),
            ("L", inner, 522), ("C", inner, 554, 350, under, 316, under), ("L", left, under))),
        "כ": glyph(shelf, contour("bowl",
            ("M", left, roof), ("L", 241, roof), ("C", 373, roof, 454, 550, 454, 331),
            ("C", 454, 112, 381, low, 232, low), ("L", left, low), ("L", left, 80),
            ("L", 222, 80), ("C", 321, 80, 376, 164, 376, 330),
            ("C", 376, 493, 330, under, 237, under), ("L", left, under))),
        "ד": glyph(place(18 if refined else 0, spine=1, left=1), contour("lintel",
            ("M", left, roof), ("L", place(12 if not refined else 54, spine=1), roof),
            ("L", place(10 if not refined else 52, spine=1), under),
            ("L", outer, under), ("L", outer, 0), ("L", inner, 0),
            ("L", inner, under), ("L", left, under))),
        "ר": glyph(shelf, contour("shoulder",
            ("M", left, roof), ("L", 275, roof), ("C", 393, roof, outer, 605, outer, 486),
            ("L", outer, 0), ("L", inner, 0), ("L", inner, 481),
            ("C", inner, 545, 339, under, 274, under), ("L", left, under))),
        "ה": glyph(shelf, contour("lintel",
            ("M", left, roof), ("L", outer, roof), ("L", outer, 0), ("L", inner, 0),
            ("L", inner, under), ("L", left, under)),
            contour("leg", ("M", left, 380 if refined else 445), ("L", place(left=1,stem=1), 401 if refined else 466),
                    ("L", place(left=1,stem=1), 0), ("L", left, 0))),
        "ו": glyph(236, contour("head",
            ("M", 50, roof), ("L", 150, roof), ("C", 178, roof, 188, 631, 188, 600),
            ("L", 188, 0), ("L", place(188, stem=-1), 0), ("L", place(188, stem=-1), 540),
            ("C", place(188, stem=-1), 558, 105, under, 89, under), ("L", 50, under)),
            stem=75 if refined else 68),
        " ": glyph(222),
        ".notdef": glyph(425, contour("frame", ("M", 60, 0), ("L", 365, 0), ("L", 365, 650), ("L", 60, 650)),
                         contour("hole", ("M", 120, 60), ("L", 120, 590), ("L", 305, 590), ("L", 305, 60))),
    }
    return dict(tokens=tokens, glyphs=rows, reason="Round shoulder against a projecting flat roof",
                strength="ההבדל בין הקערה של הכ״ף לבסיס הישר של הבי״ת ניכר במילה ברכה.",
                weakness="בתווית קטנה יש לבדוק אם הבליטה של הדל״ת נפרדת מהכתף של הרי״ש.")


def polygon(name, *points):
    return contour(name, *(("M" if i == 0 else "L", x, y) for i, (x, y) in enumerate(points)))


def folded(refined=False):
    """Broad folded lintels, cut corners and interlocking diagonal joins."""
    rows = {
        "ב": glyph(608, polygon("fold", (60, 606), (114, 650), (434, 650), (518, 565),
            (518, 90), (574, 90), (549, 0), (48, 0), (82, 87), (436, 87),
            (436, 525), (399, 562), (66, 562))),
        "כ": glyph(560, polygon("bowl", (58, 605), (109, 650), (358, 650), (505, 510),
            (505, 152), (348, -5), (110 if refined else 51, 16 if refined else -5),
            (144 if refined else 84, 99 if refined else 80), (308, 80), (423, 191),
            (423, 473), (324, 564), (64, 564))),
        "ד": glyph(560, polygon("beam", (58, 601), (114, 650), (528, 650), (495, 558),
            (458, 558), (458, 38), (372, -4), (372, 558), (57, 558))),
        "ר": glyph(540, polygon("beam", (54, 600), (113, 650), (366, 650), (478, 534),
            (478, 42), (394, -3), (394, 486), (321, 560), (56, 560))),
        "ה": glyph(560, polygon("beam", (62, 605), (120, 650), (487, 650), (487, 39),
            (406, -3), (406, 557), (60, 557)),
            polygon("spur", (86, 409), (168, 455), (168, 38), (86, -3))),
        "ו": glyph(245, polygon("notch", (24 if refined else 46, 613 if refined else 594), (64 if refined else 105, 650), (193, 650), (193, 40),
            (112, -3), (112, 562), (24 if refined else 45, 562))),
    }
    return dict(glyphs=rows, reason="Folded planes with diagonal transitions at the shoulder and foot",
                strength="הקפל האלכסוני בכ״ף מחזיק את הצורה גם כשהיא רחבה.",
                weakness="יש לבדוק שהקיטום בקצות הגגות נשאר משני למבנה האות.")


def pen_built(refined=False):
    """A low pen approach, curving returns, and inward-cut feet."""
    rows = {
        "ב": glyph(601, contour("flow",
            ("M", 52, 572), ("C", 125, 594, 227, 647, 324, 651),
            ("C", 422, 657, 473, 610, 476, 507), ("C", 481, 382, 444, 198, 442, 100),
            ("C", 477, 96, 506, 104, 551, 127), ("L", 529, 18),
            ("C", 402, -4, 190, 17, 62, -2), ("L", 78, 87),
            ("C", 171, 106, 272, 105, 373, 102), ("C", 374, 246, 409, 416, 398, 500),
            ("C", 386, 581, 305, 566, 236, 549), ("L", 72, 501))),
        "כ": glyph(546, contour("bowl",
            ("M", 65, 577), ("C", 127, 596, 196, 638, 260, 650),
            ("C", 386, 679, 473, 589, 488, 402), ("C", 516, 153, 352, -12, 162, -8),
            ("C", 115, -6, 81, 0, 49, 13), ("L", 70, 89),
            ("C", 139, 62, 224, 86, 284, 137), ("C", 387, 221, 431, 386, 397, 486),
            ("C", 356, 607, 234, 558, 85, 504))),
        "ד": glyph(566 if refined else 533, contour("sweep",
            ("M", 48, 567), ("C", 181, 604, 289, 664, 411, 645),
            ("C", 442, 640, 489 if refined else 469, 644, 538 if refined else 497, 661 if refined else 657),
            ("L", 519 if refined else 476, 558), ("L", 431, 552),
            ("C", 435, 389, 407, 214, 401, 42), ("L", 320, -6),
            ("C", 325, 192, 353, 383, 351, 555), ("C", 243, 565, 134, 509, 65, 492))),
        "ר": glyph(510, contour("return",
            ("M", 49, 571), ("C", 122, 592, 212, 637, 289, 646),
            ("C", 412, 659, 459, 581, 451, 448), ("C", 443, 319, 412, 155, 404, 38),
            ("L", 327, -4), ("C", 330, 123, 365, 300, 376, 447),
            ("C", 388, 604, 268, 562, 184, 538), ("L", 68, 499))),
        "ה": glyph(551, contour("canopy",
            ("M", 52, 569), ("C", 198, 611, 350, 678, 480, 634),
            ("C", 493, 457, 448, 182, 437, 40), ("L", 357, -3),
            ("C", 363, 139, 406, 407, 405, 550), ("C", 303, 581, 159, 515, 67, 495)),
            contour("leg", ("M", 86, 358), ("C", 120, 389, 149, 409, 173, 428),
                    ("C", 156, 323, 138, 179, 133, 46), ("L", 59, -4),
                    ("C", 60, 116, 70, 263, 86, 358))),
        "ו": glyph(247, contour("flick",
            ("M", 33 if refined else 39, 566 if refined else 574),
            ("C", 90 if refined else 94, 590 if refined else 597, 131 if refined else 132, 636 if refined else 639, 183, 650),
            ("C", 209, 556, 194, 407, 179, 268), ("L", 161 if refined else 158, 45), ("L", 65 if refined else 82, -3),
            ("C", 83 if refined else 91, 164, 110 if refined else 116, 332, 121, 476),
            ("C", 126 if refined else 124, 539 if refined else 546, 100 if refined else 104, 547 if refined else 554, 45 if refined else 52, 501 if refined else 509))),
    }
    return dict(glyphs=rows, reason="Pen-built rising roofs with curved returns and an oblique exit",
                strength="כניסת הקו המשופעת משאירה מרווח פתוח בראש הכ״ף.",
                weakness="יש לבדוק אם ההטיה של הרגליים שומרת על קצב יציב בשורה קצרה.")


def drawing(refined=False, direction="A"):
    builders = {"A": flat, "B": folded, "C": pen_built}
    result = builders[direction](refined)
    if direction != "A":
        common = flat()["glyphs"]
        for key in (" ", ".notdef"):
            result["glyphs"][key] = common[key]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", choices=("brief", "initial", "refined"))
    parser.add_argument("--direction", choices=("A", "B", "C"), default="A")
    args = parser.parse_args()
    kind = args.record
    print(json.dumps(brief() if kind == "brief" else drawing(kind == "refined", args.direction), ensure_ascii=False, indent=2))
