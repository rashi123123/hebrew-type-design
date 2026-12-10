"""Local fictional family studies, built from original landmarks and their pen paths."""

from copy import deepcopy
from math import hypot

from .repertoire import body_letters, path, sign_letters


def vertices(parts):
    points = []
    for part in parts:
        if part[0] != "Q":
            points.append(part)
            continue
        x, y = points[-1]
        _, cx, cy, ex, ey = part
        for i in range(1, 9):
            t = i / 8
            u = 1 - t
            points.append((u*u*x + 2*t*u*cx + t*t*ex, u*u*y + 2*t*u*cy + t*t*ey))
    return points


def normal(a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    dist = hypot(dx, dy)
    return -dy / dist, dx / dist


def polygon(name, points):
    return dict(id=name, segments=[["M" if i == 0 else "L", round(x, 2), round(y, 2)]
                                   for i, (x, y) in enumerate(points)] + [["Z"]])


def ribbon(name, stroke, vertical, horizontal):
    parts, closed, gain = stroke
    points = vertices(parts)
    if closed and points[0] == points[-1]:
        points.pop()
    rims = [[], []]
    for i, (x, y) in enumerate(points):
        after = normal((x, y), points[(i+1) % len(points)]) if closed or i < len(points)-1 else None
        before = normal(points[i-1], (x, y)) if closed or i else after
        after = after or before
        vx, vy = before[0]+after[0], before[1]+after[1]
        blend = max(.55, vx*after[0] + vy*after[1])
        ox, oy = gain * vx * vertical/(2*blend), gain * vy * horizontal/(2*blend)
        rims[0].append((x + ox, y + oy))
        rims[1].append((x - ox, y - oy))
    if closed:
        return [polygon(name+"Outer", rims[0]), polygon(name+"Inner", rims[1][::-1])]
    return [polygon(name, rims[0]+rims[1][::-1])]


CONTROLS = "בדהוכר"


def design(case, weight=400):
    if case not in {"book", "sign", "pointed"} or weight not in (400, 650):
        raise ValueError("UNKNOWN_EVALUATION_STUDY")
    glyphs = {}
    heavy = weight == 650
    for ch, (width, strokes) in (sign_letters() if case == "sign" else body_letters()).items():
        contours = []
        for i, stroke in enumerate(strokes):
            # Heavy masters thicken horizontal and vertical strokes separately. Leave extra
            # counter space at the joins in the densest letters of the running-text study.
            stem, bar = (101, 110) if heavy else (69, 84)
            if ch in "אשמצ":
                stem -= 6 if heavy else 2
            if case == "sign":
                stem, bar = (102, 105) if heavy else (80, 83)
            contours.extend(ribbon("ink"+str(i), stroke, stem, bar))
        glyphs[ch] = dict(width=width + (17 if heavy else 0), contours=contours,
                          origin="First-party evaluation skeleton and weight master")
    glyphs[" "] = dict(width=248 if heavy else 235, contours=[], origin="First-party word space")
    glyphs[".notdef"] = dict(width=422, contours=[
        polygon("outer",[(48,0),(370,0),(370,620),(48,620)]),
        polygon("inner",[(98,50),(98,570),(320,570),(320,50)])], origin="First-party missing glyph")
    result = dict(reason="Independent evaluation drawing", glyphs=glyphs)
    if case == "book":
        for mark, outline in {
            ".": [(78,13),(148,13),(148,83),(78,83)],
            ",": [(72,-60),(124,10),(80,10),(80,92),(155,92),(155,6),(96,-74)],
        }.items():
            glyphs[mark] = dict(width=226, origin="First-party reading punctuation",
                                 contours=[polygon("punct",outline)])
        result["tokens"] = {"leg_lift": dict(value=120, min=0, max=126, unit="fu",
            source="Position of the detached he leg above its initial reading height", overridable=True)}
        for cmd in glyphs["ה"]["contours"][1]["segments"]:
            if cmd[0] != "Z" and cmd[2] > 370:
                cmd[2] = {"offset":cmd[2], "terms":{"leg_lift":1}}
    elif case == "sign":
        result["kerning"] = [["ב", "ר", -190]]
    else:
        add_marks(glyphs)
        glyphs["ב"]["anchors"]["bottom"][1] = 48
    return result


def add_marks(glyphs):
    for ch, g in glyphs.items():
        if ch not in (" ", ".notdef"):
            g["anchors"] = dict(bottom=[round(g["width"]*.53), -72])
    marks = {"ָ":[[(0,-38),(0,0)],[(-42,0),(42,0)]], "ַ":[[(-40,0),(40,0)]],
             "ִ":[[(0,-4),(0,5)]], "ְ":[[(0,-28),(0,-22)],[(0,14),(0,20)]]}
    for ch, strokes in marks.items():
        contours = []
        for i, stroke in enumerate(strokes):
            contours.extend(ribbon("point"+str(i), path(*stroke), 19, 20))
        glyphs[ch] = dict(width=0, contours=contours, anchors={"_bottom":[0,0]},
                          origin="First-party point drawing")


def contract_for(case):
    uses = {"book": "טקסט רץ לספר", "sign": "שילוט במסדרון", "pointed":"טקסט מנוקד ללימוד"}
    return dict(prompt=uses[case], brief="משפחת ניסוי מקורית לבדיקת קריאה וריווח", use=uses[case],
                family={"book":"Courtyard Reading", "sign":"Ledge Signs", "pointed":"Courtyard Points"}[case],
                sizes=[16, 26, 44] if case != "sign" else [18, 36, 72], controls=CONTROLS,
                route="Balanced", modules=["core-he"], extra={"book":".,", "pointed":"ְִַָ", "sign":""}[case],
                words={"book":["ברכה","ספל","אור"],"sign":["ברכה","דבר","רוב"],"pointed":["ברכה","דָבָר","בַר"]}[case],
                weights=[400,650] if case=="book" else [400])
