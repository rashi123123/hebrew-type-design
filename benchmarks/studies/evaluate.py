"""Run matched no-loop/repair-loop studies, then unseal held-out lines for measurement."""

import argparse
from io import BytesIO
import json
from pathlib import Path
import platform

import uharfbuzz as hb
from fontTools.ttLib import TTFont

from fontstudio.build import compile_family, versions
from fontstudio.checks import encode, sha
from fontstudio.quality import qa
from fontstudio.repair import he_clearance, plan, search
from .drawings import contract_for, design
from .render import plate

BRIEFS = (
    ("book","he-detached-leg",{"token":"leg_lift"},128),
    ("sign","physical-pair-gap",{},128),
    ("pointed","mark-contact",{"anchor":"bottom","axis":"y"},96),
)


def request_for(drawing, contract, weight, case, handle, limit, budget=8):
    info = plan(drawing, contract, weight)
    t = next(t for t in info["targets"] if t["case"] == case)
    return dict(source=info["source"], font_hash=info["font_hash"], target=t["target_id"],
                handle=handle, limit_fu=limit, budget=budget)


def checked_outcome(raw, contract, words, case):
    with TTFont(BytesIO(raw)) as font:
        cmap = set(map(chr,font.getBestCmap()))
    result = qa(raw, {**contract, "words":words}, chars=cmap, words=words)
    if case == "book":
        aperture = he_clearance(raw)
        return dict(he_gap_fu=aperture["min_gap_fu"], he_gap_px=aperture["min_gap_fu"]*min(contract["sizes"])/1000,
                    lines_with_he=sum("ה" in w for w in words))
    layouts = result["layouts"]
    if case == "sign":
        readings = []
        for w in words:
            layout = layouts[w]
            for gap in layout["visual_gaps"]:
                glyphs = [layout["glyphs"][i] for i in gap["indices"]]
                cluster = min(g["cluster"] for g in glyphs)
                if w[cluster:cluster+2] == "בר" and {g["name"] for g in glyphs} == {"uni05D1","uni05E8"}:
                    readings.append(dict(word=w,gap_fu=gap["gap_fu"]))
        return dict(bet_resh_gaps=readings)
    return dict(mark_contacts={w:sum(bool(row["ink_sample"]) for row in layouts[w]["overlaps"]) for w in words})


def bearing_study():
    """Move a physical bearing first; retain ink and record collateral contexts."""
    drawing, contract = design("sign"), contract_for("sign")
    drawing["kerning"] = []
    drawing["glyphs"]["ר"]["width"] = 300
    contract["words"] = ["הדר","ברכה","כבר","דבר","הור"]
    req = request_for(drawing,contract,400,"repeated-side-bearing",{},128)
    fixed, result, fonts = search(drawing,contract,400,req)
    if fixed is None:
        raise ValueError("NO_BEARING_CANDIDATE")
    # A pre-existing, deliberately loose third pair makes the largest changes
    # unsuitable for the whole glyph. Keep the failed trials in the record.
    loose = design("sign")
    loose["glyphs"]["ר"]["width"] = 300
    loose["kerning"] = [["ו","ר",280]]
    second = request_for(loose,contract,400,"repeated-side-bearing",{},128)
    _, collateral, _ = search(loose,contract,400,second)
    return dict(input_advance_fu=300, proposed_advance_fu=fixed["glyphs"]["ר"]["width"],
                proof_words=contract["words"], result=result, collateral_case=collateral)


def run(directory):
    directory.mkdir(mode=0o700)
    heldout_path = Path(__file__).with_name("heldout.json")
    report = dict(seed=None, randomization="none", model=None, effort="enumerate up to eight local candidate edits per target",
                  source="independent authored fixtures", python=platform.python_version(), versions=versions(),
                  harfbuzz=hb.version_string(), heldout_sha256=sha(heldout_path.read_bytes()),
                  evidence_class="compiled measurements", scenarios={})
    selected = {}
    for case, rule, handle, limit in BRIEFS:
        c = contract_for(case)
        studies = []
        for w in c["weights"]:
            prior = design(case,w)
            request = request_for(prior,c,w,rule,handle,limit)
            after, result, binaries = search(prior,c,w,request)
            if after is None:
                raise ValueError("EVALUATION_NO_CANDIDATE")
            studies.append((w,prior,after,result,binaries))
        selected[case] = c, studies
    # No holdout strings were read by the optimizer above.
    heldout = json.loads(heldout_path.read_bytes())
    for case, (c, studies) in selected.items():
        record = report["scenarios"][case] = dict(brief=c, contract_hash=sha(encode(c)), weights={})
        for w, before, after, result, bins in studies:
            rows = [(n, " ".join(c["words"])) for n in c["sizes"]]
            if case == "book":
                rows.append((38,"אבגדהוזחטיכךלמםנןסעפףצץקרשת"))
            proof_rows = [(n, word) for n in c["sizes"][:2] for word in heldout[case]]
            info = record["weights"][str(w)] = dict(before_source=sha(encode(before)), after_source=sha(encode(after)),
                fit_words=c["words"], heldout_words=heldout[case], sizes_px=c["sizes"], result=result, arms={})
            for arm, key in (("no-loop","Before"),("loop","After")):
                raw = bins[key]
                prefix=f"{case}-{w}-{arm}"
                files = {".ttf":raw, "-fit.svg":plate(raw,rows).encode(), "-heldout.svg":plate(raw,proof_rows).encode()}
                for suffix, data in files.items():
                    (directory/(prefix+suffix)).write_bytes(data)
                info["arms"][arm]=dict(files={prefix+s:sha(d) for s,d in files.items()}, heldout=checked_outcome(raw,c,heldout[case],case))
        if case == "book":
            compiled, checks = compile_family({str(w):after for w,_,after,_,_ in studies},c)
            record["family_files"] = {name:sha(data) for name,data in compiled.items()}
            record["blocking_findings"] = sum(f["severity"] == "block" for group in checks.values() for q in group for f in q["findings"])
            for name, data in compiled.items():
                (directory/("book-family-"+name)).write_bytes(data)
            drawing = studies[0][1]
            req = request_for(drawing,c,400,"he-detached-leg",{"token":"leg_lift"},128,1)
            _, record["inconclusive"], _ = search(drawing,c,400,req)
            req = request_for(drawing,c,400,"counter-opening",{},64)
            req["exception"] = "Calibration counterexample: the taper meets another arm at a deliberate join. Retain the skeleton and ask a reader."
            _, record["exception"], _ = search(drawing,c,400,req)
    report["repeated_bearing"] = bearing_study()
    (directory/"results.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory",type=Path,help="new local output directory")
    args = cli.parse_args()
    result = run(args.directory)
    print(json.dumps({k:list(v["weights"]) for k,v in result["scenarios"].items()}))
