"""Original geometric calibration shapes for engineering tests. Never a commission."""
import unicodedata
from uuid import uuid4
from functools import partial

from fontstudio import drawing, state, workflow

CONTROLS = "אבדהמסרש"


def brief(modules=(), weights=(400,)):
    return dict(prompt="שלט בכניסה לחדר", brief="אותיות פתוחות למרחק קריאה קצר",
                family="Calibration", use="שילוט", route="Quick", controls=CONTROLS,
                sizes=[18, 56], words=["סדר", "אדמה"], weights=list(weights),
                modules=["core-he", *modules], embedding=0, license="Engineering fixture")


def row(ch, key="A", weight=400, revision=0):
    x = 55 + ord(ch[0]) % 19 + revision * 3
    right = 430 + (weight - 400) / 8
    shapes = {
        "A": [["M", x, 0], ["L", right, 0], ["L", right - 65, 610], ["Z"]],
        "B": [["M", x, 0], ["L", right, 0], ["L", right, 530], ["L", x, 610], ["Z"]],
        "C": [["M", x, 0], ["C", x, 790, right, 790, right, 0], ["L", 245, 210], ["Z"]],
    }
    segments = shapes[key]
    width = 535
    anchors = dict(middle=[280, 340], top=[220, 685], left=[100, 695],
                   right=[380, 695], bottom=[238, -82])
    if len(ch) == 1 and unicodedata.category(ch).startswith("M"):
        anchor = {"ּ": "middle", "ׁ": "right", "ׂ": "left", "ֹ": "top"}.get(ch, "bottom")
        anchors, width = {"_" + anchor: [0, 0]}, 0
        segments = [["M", -12, 0], ["L", 2, 14], ["L", 14, -5], ["Z"]]
    contours = [] if ch == " " else [{"id": "body", "segments": segments}]
    return dict(width=width, anchors=anchors, contours=contours, origin="Original calibration drawing")


def drawing_set(c, key="A", rev=0, full=False, w=400):
    chars = drawing.coverage(c) if full else set(c["controls"] + " ")
    return dict(reason=f"Construction {key}, optical edit {rev}",
                glyphs={ch: row(ch, key, w, rev) for ch in sorted(chars | {".notdef"})})


class Session:
    def __init__(self, root, c=None):
        self.root = root
        self.c = c or brief()
        self.ctx = state.start(root, workflow.initial(self.c))

    def send(self, op, payload=None):
        result = state.mutate(self.root, dict(self.ctx, request=uuid4().hex), op,
                              payload or {}, partial(workflow.handle, op))
        self.ctx = {k: result[k] for k in ("project", "head", "branch")}
        return result

    def sketches(self):
        for key in "ABC":
            for rev in (0, 1):
                self.send("sketch", dict(direction=key, drawing=drawing_set(self.c, key, rev)))

    def approvals(self):
        self.sketches()
        decision = dict(actor="Test operator", evidence="Simulated test input",
                        decision="Selected this calibration proof for testing")
        proof = self.send("present")["proof"]
        self.send("choose", dict(**decision, direction="A", proof=proof))
        self.send("sketch", dict(direction="A", drawing=drawing_set(self.c, rev=2)))
        self.send("approve", dict(**decision, proof=self.send("present")["proof"]))
