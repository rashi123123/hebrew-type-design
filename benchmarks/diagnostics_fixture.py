"""Original labelled binary mutations. Built using the frozen calibration UFO generator."""
from io import BytesIO

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.ttLib import TTFont
from ufo2ft import compileOTF, compileTTF

from fontstudio.drawing import materialize
from fontstudio.font_binary import OPTIONS, binary
from tests.studio_fixture import brief, drawing_set


def contract_fixture():
    c = brief(["niqqud", "biblical", "english-basic", "numbers-punctuation"])
    c.update(tradition="Original Tiberian placement exercise",
             words=["סדר", "בּ", "קָ", "בְּ֖", "הֲ\u200dֽ", "א\u2066A\u2067ב2\u2069Z\u2069ג"])
    return c


def compiled(c, *, feature=None, alternate=None, alter=0, composite=False, cff=False):
    ufo = materialize(drawing_set(c, full=True), c["family"])
    if alternate:
        new = ufo.newGlyph(alternate)
        origin = ufo["uni05D1" if composite else "uni05E1"]
        origin.draw(new.getPen())
        new.width = origin.width
        if alter:
            # Change the apex while keeping the advance and outline topology fixed.
            new.contours[0].points[2].x += alter
        if composite:
            pen = new.getPen()
            pen.moveTo((100, 330))
            pen.lineTo((122, 330))
            pen.lineTo((110, 354))
            pen.closePath()
    font = compileOTF(ufo, optimizeCFF=0, **OPTIONS) if cff else compileTTF(ufo, **OPTIONS)
    if feature:
        addOpenTypeFeaturesFromString(font, "languagesystem DFLT dflt; languagesystem hebr dflt; " + feature)
    return binary(font)


def sources():
    c = contract_fixture()
    plain = compiled(c)
    escaped = TTFont(BytesIO(plain))
    escaped["OS/2"].usWinAscent = 540
    compressed = TTFont(BytesIO(plain))
    compressed["OS/2"].sTypoAscender = 160
    compressed["OS/2"].sTypoDescender = -40
    compressed["OS/2"].sTypoLineGap = 0
    compressed["OS/2"].fsSelection |= 128
    contextual = """lookup PositionMark { pos uni05B8 <240 -82 0 0>; } PositionMark;
                    feature mark { pos uni05E7 uni05B8' lookup PositionMark; } mark;"""
    removed = TTFont(BytesIO(plain))
    del removed["GPOS"]
    mark_to_mark = """
      markClass uni05B8 <anchor 0 0> @vowel;
      markClass uni0591 <anchor 0 0> @accent;
      feature mark { pos base uni05D1 <anchor 250 -80> mark @vowel; } mark;
      feature mkmk { pos mark uni05B8 <anchor -20 -70> mark @accent; } mkmk;
    """
    files = {
        "ordinary.ttf": plain,
        "contextual.ttf": compiled(c, feature=contextual),
        "unattached.ttf": binary(removed),
        "integrated.ttf": compiled(c, alternate="bet.marked", composite=True,
                                   feature="feature ccmp { sub uni05D1 uni05BC by bet.marked; } ccmp;"),
        "mkmk.ttf": compiled(c, feature=mark_to_mark),
        "clipped.ttf": binary(escaped),
        "tight-lines.ttf": binary(compressed),
    }
    for stem, name, change, cff in (("ref","first.alt",0,False), ("ref","first.alt",0,True), ("renamed","renamed.alt",0,True),
                                    ("wrong","first.alt",52,True), ("near","other.alt",1,True)):
        files[stem + (".otf" if cff else ".ttf")] = compiled(
            c, feature=f"feature ccmp {{ sub uni05E1 by {name}; }} ccmp;",
            alternate=name, alter=change, cff=cff)
    font = TTFont(BytesIO(files["ref.ttf"]))
    files["ref.woff2"] = binary(font, "woff2")
    advance, lsb = font["hmtx"].metrics["first.alt"]
    font["hmtx"].metrics["first.alt"] = (advance + 1, lsb)
    files["lossy.woff2"] = binary(font, "woff2")
    return c, files
