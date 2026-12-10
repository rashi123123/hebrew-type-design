"""Offline artifact-level survey for the two complete original benchmark families."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from benchmarks.studies.drawings import contract_for, design
from fontstudio.build import compile_family
from fontstudio.drawing import coverage
from fontstudio.toolcheck import TOOLS, check_file, family_styles
from tests.studio_fixture import brief, drawing_set


def family(study):
    if study in ("book", "book-repaired", "book-delivery"):
        contract = contract_for("book")
        drawings = {str(w): design("book", w) for w in contract["weights"]}
        if study in ("book-repaired", "book-delivery"):
            from benchmarks.studies.evaluate import request_for
            from fontstudio.repair import search
            for weight in contract["weights"]:
                source = drawings[str(weight)]
                request = request_for(source, contract, weight, "he-detached-leg", {"token": "leg_lift"}, 128)
                candidate, log, _ = search(source, contract, weight, request)
                if candidate is None:
                    raise ValueError("Study has no verified repair: " + log["status"])
                drawings[str(weight)] = candidate
            if study == "book-delivery":
                refine_heavy_joins(drawings["650"])
    else:
        contract = brief(["niqqud", "english-basic", "numbers-punctuation"], (400, 700))
        contract.update(instances=[550], words=["סדר", "שער B12 (3)", "שָׁלוֹם"])
        drawings = {str(w): drawing_set(contract, full=True, w=w) for w in contract["weights"]}
    return contract, drawings


def refine_heavy_joins(drawing):
    """Redraw only the folded inner elbows in this study's heavy master.

    Keep the two existing endpoints and the master's point correspondence. The
    chosen quadratic controls round the inner joint without changing advances.
    """
    edits = [("י", 0, list(range(12, 21)), (118, 555)),
             ("ס", 1, [34, 0, 1, 2], (152, 538)),
             ("ת", 0, list(range(1, 10)), (102, 122))]
    for char, contour, region, (cx, cy) in edits:
        path = drawing["glyphs"][char]["contours"][contour]["segments"]
        x0, y0 = path[region[0]][1:]
        x1, y1 = path[region[-1]][1:]
        for step, index in enumerate(region[1:-1], 1):
            t = step / (len(region) - 1)
            u = 1 - t
            path[index][1:] = [round(u*u*x0 + 2*u*t*cx + t*t*x1, 2),
                               round(u*u*y0 + 2*u*t*cy + t*t*y1, 2)]


def gate_survey(files, contract, tools):
    """Exercise the real technical gate in a disposable fixture, without attesting a delivery."""
    from contextlib import closing
    import sqlite3
    from fontstudio.checks import encode
    from fontstudio.stages import PRIVATE
    from fontstudio.state import SCHEMA, object_get, object_put
    from fontstudio.toolcheck import check_build, verify_professional
    with TemporaryDirectory() as temp, closing(sqlite3.connect(Path(temp) / "test.sqlite3")) as db:
        db.executescript(SCHEMA)
        manifest = {name:object_put(db, data) for name, data in files.items()}
        build = object_put(db, encode({"files": manifest}))
        project = dict(build=build, stage=PRIVATE, contract=dict(contract, route="Professional"))
        check_build(db, project, {}, {"build":build, "tools":tools})
        report = json.loads(object_get(db, project["compatibility"]))
        try:
            verify_professional(db, project)
            status = "pass"
        except ValueError as error:
            status = str(error)
        return {n: {t:report["tools"][t][n] for t in tools} for n in files}, report["family_styles"], status


def measure(study, tools, gate=False):
    contract, masters = family(study)
    files, reports = compile_family(masters, contract)
    blockers = {name: [f["rule_id"] for sample in rows for f in sample["findings"] if f["severity"] == "block"]
                for name, rows in reports.items()}
    if gate:
        records, styles, status = gate_survey(files, contract, tools)
        return dict(study=study, technical_gate=status, technical_blockers=blockers, files=records, family_styles=styles)
    records = {}
    with TemporaryDirectory() as tmp:
        for name, raw in sorted(files.items()):
            path = Path(tmp) / name
            path.write_bytes(raw)
            records[name] = {tool: check_file(tool, raw, path, contract["sizes"], coverage(contract),
                                               words=contract["words"], companion=files.get(path.stem + ".ttf"))
                             for tool in tools}
    style_report = family_styles(files) if "fontbakery" in tools else {"status":"not_run"}
    return dict(study=study, technical_blockers=blockers, files=records, family_styles=style_report)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--study", choices=["book", "book-repaired", "book-delivery", "calibration"], required=True)
    p.add_argument("--tools", nargs="+", choices=TOOLS, default=TOOLS)
    p.add_argument("--gate", action="store_true", help="run the actual technical gate in a temporary project")
    args = p.parse_args()
    report = measure(args.study, list(args.tools), args.gate)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print({tool: dict(Counter(row[tool]["status"] for row in report["files"].values())) for tool in args.tools})
    sys.exit(1 if any(r[t]["status"] not in ("pass", "not_applicable")
                      for r in report["files"].values() for t in args.tools)
             or ("fontbakery" in args.tools and report["family_styles"]["status"] != "pass")
             or report.get("technical_gate", "pass") != "pass" or any(report["technical_blockers"].values()) else 0)
