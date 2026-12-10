"""Bounded local edits to an authored master, selected by compiled evidence."""

from collections import Counter
from copy import deepcopy
from io import BytesIO
import json

from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib import TTFont
from ufo2ft import compileTTF

from .checks import encode, require, sha
from .drawing import PROOF_CONTROLS, exact, glyph_name, materialize, resolved
from .font_binary import OPTIONS, binary
from .geometry import Segments, section_profile
from .knowledge import select_cases
from .parameters import token_values
from .quality import qa
from .revisions import differences, store_proposal
from .stages import PRIVATE, PRODUCTION, check_stage
from .state import object_get, object_put


def projected(drawing, contract, weight):
    ufo = materialize(drawing, contract["family"], "Regular" if weight == 400 else f"Weight{weight}", weight, contract)
    raw = binary(compileTTF(ufo, **OPTIONS))
    chars = {k for k in drawing["glyphs"] if len(k) == 1}
    words = [w for w in contract["words"] if set(w) <= chars | PROOF_CONTROLS]
    return raw, qa(raw, contract, chars=chars, words=words)


def he_clearance(raw):
    """Observe vertical white across the detached lower-left contour of a two-contour he."""
    with TTFont(BytesIO(raw)) as f:
        name = f.getBestCmap().get(ord("ה"))
        if not name:
            return None
        glyphs = f.getGlyphSet()
        g = glyphs[name]
        pen = Segments(glyphs)
        g.draw(pen)
        if len(pen.contours) != 2:
            return None
        bounds_pen = BoundsPen(glyphs)
        g.draw(bounds_pen)
        x0, y0, x1, y1 = bounds_pen.bounds
        boxes = []
        for contour in pen.contours:
            points = [p for s in contour for p in s]
            boxes.append((min(p[0] for p in points), max(p[0] for p in points), max(p[1] for p in points)))
        leg = min(boxes, key=lambda b: b[1]-b[0])
        if leg[1] >= (x0+x1)/2 or leg[2] >= y1 or leg[1] == leg[0]:
            return None
        samples = []
        for t in (.3, .5, .7):
            x = leg[0] + t*(leg[1]-leg[0])
            section = section_profile(g, glyphs, pen.contours[0]+pen.contours[1],
                                      (x0,y0,x1,y1), 1, (x-x0)/(x1-x0))
            if len(section["ink"]) != 2 or len(section["white"]) != 1:
                return None
            lo, hi = section["white"][0]
            samples.append([section["at"], lo, hi])
        return dict(samples_fu=samples, min_gap_fu=min(hi-lo for _,lo,hi in samples))


def observations(raw, report, contract):
    """Give each target a stable semantic identity and bind it separately to the binary."""
    items = []
    def add(case, rule, glyphs, word, error, evidence):
        locator = dict(case=case, rule=rule, glyphs=glyphs, word=word)
        if "indices" in evidence:
            locator["indices"] = evidence["indices"]
        items.append(dict(**locator, target_id=sha(encode(locator)), deficit=round(error, 4), evidence=evidence))
    size = min(contract["sizes"])
    he = he_clearance(raw)
    context = next((w for w in contract["words"] if "ה" in w and w in report["layouts"]), None)
    if he and context:
        he["gap_px"] = he["min_gap_fu"]*size/1000
        add("he-detached-leg", "HE_LEG_CLEARANCE", ["ה"], context, max(0, 1.5-he["gap_px"]),
            dict(**he, size_px=size, suggested_min_px=1.5))
    neighbors = {}
    for word, layout in report["layouts"].items():
        if word not in contract["words"]:
            continue
        glyphs = layout["glyphs"]
        for gap in layout.get("visual_gaps", []):
            a, b = (glyphs[i] for i in gap["indices"])
            ordered = sorted((a,b), key=lambda g:g["cluster"])
            pair = [word[g["cluster"]] for g in ordered]
            # Edit a literal, adjacent Hebrew pair only.
            if (ordered[1]["cluster"] == ordered[0]["cluster"]+1 and
                    all("א" <= c <= "ת" for c in pair) and
                    all(g["name"] == glyph_name(ch) for g,ch in zip(ordered,pair))):
                left, right = word[a["cluster"]], word[b["cluster"]]
                neighbors.setdefault(left, []).append(dict(word=word, neighbor=right,
                    gap_fu=gap["gap_fu"], indices=gap["indices"]))
                add("physical-pair-gap","TIGHT_PAIR",pair,word,max(0, 8-gap["gap_fu"]),
                    dict(gap_fu=gap["gap_fu"], desired_min_fu=8, indices=gap["indices"]))
        for clash in layout["overlaps"]:
            if not clash["ink_sample"] or clash["kind"] != "mark-base":
                continue
            adjacent = [glyphs[i] for i in clash["indices"]]
            base, mark = sorted(adjacent, key=lambda g:g["mark"])
            base_char = word[base["cluster"]]
            if base["name"] != glyph_name(base_char):
                continue
            box = clash["box"]
            add("mark-contact","MARK_INK_CONTACT",[base_char],word,1,
                dict(mark=mark["name"], base=base["name"], overlap=box, witness=clash["ink_sample"],
                     indices=clash["indices"]))
    bearing_glyphs = set()
    for ch, instances in neighbors.items():
        if len({r["word"] for r in instances}) < 2 or len({r["neighbor"] for r in instances}) < 2:
            continue
        tight = [r for r in instances if r["gap_fu"] < -60]
        active = len({r["neighbor"] for r in tight}) >= 2 and len({r["word"] for r in tight}) >= 2
        error = max(max(0, 8 - r["gap_fu"]) for r in instances)
        add("repeated-side-bearing", "REPEATED_TIGHT_BEARING", [ch], instances[0]["word"], error,
            dict(physical_side="right", contexts=instances, desired_min_fu=8, active=active))
        if active:
            bearing_glyphs.add(ch)
    for item in items:
        if item["rule"] == "TIGHT_PAIR":
            physical_left = item["glyphs"][-1]  # Hebrew adjacent pair in logical order.
            item["evidence"]["bearing_first"] = physical_left in bearing_glyphs
    for finding in report["findings"]:
        if finding["rule_id"] not in {"NARROW_WHITE", "SIMILAR_CONTROL_PAIR", "STROKE_OUTLIER", "OVERHANG"}:
            continue
        cases = select_cases(contract, finding["glyphs"], [finding["rule_id"]])
        word = next((w for w in contract["words"] if all(g in w for g in finding["glyphs"])), None)
        if cases:
            add(cases[0]["id"], finding["rule_id"], finding["glyphs"], word or finding["scope"], 1,
                dict(**finding["evidence"], diagnostic_ref=finding["proof_ref"]))
    # Multiple occurrences of a pair in one line retain the worst measured occurrence.
    worst = {}
    for item in items:
        key = item["target_id"]
        if key not in worst or item["deficit"] > worst[key]["deficit"]:
            worst[key] = item
    return worst


def document(report, targets):
    return dict(font_hash=report["hash"], targets=targets)


def located(target, doc):
    ident = target["target_id"]
    return dict(target, proof_ref=f"sha256:{sha(encode(doc))}#/targets/{ident}/evidence")


def actionable(target):
    if not target["deficit"]:
        return False
    if target["rule"] == "TIGHT_PAIR":
        return target["evidence"]["gap_fu"] < -60 and not target["evidence"]["bearing_first"]
    if target["rule"] == "REPEATED_TIGHT_BEARING":
        return target["evidence"]["active"]
    return True


def plan(drawing, contract, weight):
    raw, report = projected(drawing, contract, weight)
    targets = observations(raw, report, contract)
    doc = document(report, targets)
    return dict(source=sha(encode(drawing)), font_hash=report["hash"], weight=weight,
                evidence_document=doc, targets=[located(t,doc) for t in targets.values() if actionable(t)])


def changed_drawing(drawing, target, handle, delta):
    candidate = deepcopy(drawing)
    chars = target["glyphs"]
    row = candidate["glyphs"][chars[0]]
    if target["rule"] == "HE_LEG_CLEARANCE":
        exact(handle, ("token",))
        key = handle["token"]
        tokens = candidate.get("tokens", {})
        require(key in tokens and tokens[key]["overridable"] and "value" in tokens[key], "REPAIR_NEEDS_LOCAL_TOKEN")
        current = token_values(tokens, row.get("overrides", {}))[key]
        row.setdefault("overrides", {})[key] = current + delta
    elif target["rule"] == "REPEATED_TIGHT_BEARING":
        exact(handle, ())
        old = row["width"]
        if isinstance(old, str):
            row["width"] = dict(offset=delta, terms={old[1:]:1})
        elif isinstance(old, dict):
            row["width"] = dict(old, offset=old["offset"]+delta)
        else:
            row["width"] += delta
    elif target["rule"] == "TIGHT_PAIR":
        exact(handle, ())
        pairs = [p for p in candidate.get("kerning", []) if list(p[:2]) == chars]
        require(len(pairs) == 1 and type(pairs[0][2]) in (int,float), "REPAIR_NEEDS_EXPLICIT_PAIR")
        pairs[0][2] += delta
    else:
        exact(handle, ("anchor","axis"))
        name, axis = handle["anchor"], handle["axis"]
        require(axis in ("x","y") and name in row.get("anchors", {}) and not name.startswith("_"), "REPAIR_NEEDS_BASE_ANCHOR")
        pos = row["anchors"][name]
        index = "xy".index(axis)
        require(type(pos[index]) in (int,float), "REPAIR_NEEDS_NUMERIC_ANCHOR")
        pos[index] += delta
    return candidate


def problems(report):
    return Counter((f["rule_id"], f["scope"], f["severity"]) for f in report["findings"]
                   if f["severity"] in ("block","warning"))


def search(drawing, contract, weight, request, locked=()):
    exact(request, ("source","font_hash","target","handle","limit_fu","budget"), ("exception",))
    raw, before = projected(drawing, contract, weight)
    current = sha(encode(drawing))
    require(request["source"] == current and request["font_hash"] == before["hash"], "STALE_REPAIR_SOURCE")
    targets = observations(raw, before, contract)
    target = targets.get(request["target"])
    require(target and actionable(target), "NO_REPAIR_TARGET")
    before_doc = document(before, targets)
    target = located(target, before_doc)
    case = next(c for c in select_cases(contract, target["glyphs"], [target["rule"]]) if c["id"] == target["case"])
    limit, budget = request["limit_fu"], request["budget"]
    require(type(limit) is int and 1 <= limit <= case["max_delta_fu"] and type(budget) is int and 1 <= budget <= 8,
            "INVALID_REPAIR_BUDGET")
    require(not set(target["glyphs"]).intersection(locked), "REPAIR_GLYPH_LOCKED")
    log = dict(source=current, before_hash=before["hash"], before_document=before_doc, target=target, case=case["id"],
               handle=request["handle"], limit_fu=limit, budget=budget, trials=[],
               source_weight=weight, status="inconclusive")
    if "exception" in request:
        from .drawing import short
        log.update(status="retained_exception", exception=short(request["exception"]))
        return None, log, None
    if target["rule"] not in {"HE_LEG_CLEARANCE","TIGHT_PAIR","REPEATED_TIGHT_BEARING","MARK_INK_CONTACT"}:
        log["status"] = "manual_review"
        return None,log,None
    prior = problems(before)
    # Test both directions at prescribed amplitudes. Prefer the smallest edit that
    # actually clears the target. Partial improvements remain available for review.
    deltas = list(dict.fromkeys(delta for fraction in (.25,.5,.75,1.0)
                                for step in (round(limit*fraction),) if step
                                for delta in (step, -step)))
    valid = []
    for delta in deltas[:budget]:
        trial = dict(delta_fu=delta)
        log["trials"].append(trial)
        try:
            candidate = changed_drawing(drawing, target, request["handle"], delta)
            candidate_raw, check = projected(candidate, contract, weight)
            changed = differences(drawing,candidate)
            if not changed or set(changed) - set(target["glyphs"]):
                trial["status"] = "scope_changed"
                continue
        except ValueError as exc:
            trial.update(status="invalid", code=str(exc).split(":")[0][:64])
            continue
        after_targets = observations(candidate_raw, check, contract)
        after = after_targets.get(target["target_id"])
        # Vanished point contact can establish separation only when both boxes are
        # present and do not intersect; a missed ink sample alone is inconclusive.
        if after is None and target["rule"] == "MARK_INK_CONTACT":
            layout = check["layouts"].get(target["word"], {})
            names = [target["evidence"][field] for field in ("base", "mark")]
            indices = target["evidence"]["indices"]
            rows = [layout["glyphs"][i] for i in indices if i < len(layout.get("glyphs", []))]
            if sorted(g["name"] for g in rows) == sorted(names) and all(g["box"] for g in rows):
                a,b = (g["box"] for g in rows)
                if a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]:
                    after = dict(deficit=0, evidence=dict(disjoint_boxes=[a,b]))
        regressions = list((problems(check)-prior).elements())
        worsened = [k for k,value in after_targets.items() if value["deficit"] >
                    targets.get(k, {"deficit":0})["deficit"] and (value["rule"] != "TIGHT_PAIR" or value["evidence"]["gap_fu"] < -60)]
        collateral = []
        if target["rule"] == "REPEATED_TIGHT_BEARING" and after:
            old_contexts = target["evidence"]["contexts"]
            new_contexts = after["evidence"]["contexts"]
            for previous, current_gap in zip(old_contexts, new_contexts, strict=True):
                if previous["gap_fu"] >= 8 and current_gap["gap_fu"] > max(160, previous["gap_fu"]+64):
                    collateral.append(dict(before=previous, after=current_gap))
        trial.update(font_hash=check["hash"], collateral=collateral, evidence=after["evidence"] if after else None,
                     regressions=regressions, worsened_targets=worsened)
        if not after or regressions or worsened or collateral or after["deficit"] >= target["deficit"]:
            trial["status"] = "no_verified_gain"
            continue
        trial.update(status="improved", deficit=after["deficit"])
        candidate_doc = dict(font_hash=check["hash"], targets={target["target_id"]:after})
        trial["proof_ref"] = located(target,candidate_doc)["proof_ref"]
        valid.append((after["deficit"], abs(delta), len(valid), candidate, candidate_raw, trial, candidate_doc))
    if not valid:
        return None,log,None
    _,_,_, drawing, new_raw, best, best_doc = min(valid, key=lambda entry:entry[:3])
    log.update(status="candidate", chosen=best, candidate_document=best_doc, candidate_source=sha(encode(drawing)))
    return drawing, log, {"Before":raw, "After":new_raw}


def family_blockers(reports):
    """Bind regressions to the format, weight, word, region, glyphs and positional evidence."""
    blocks = Counter()
    for name, samples in reports.items():
        for index, sample in enumerate(samples):
            for f in sample["findings"]:
                if f["severity"] != "block":
                    continue
                # Binary hashes change with the edit. Only compare their proof locations.
                path = f["proof_ref"].partition("#")[2]
                evidence = {k:v for k,v in f["evidence"].items() if k not in ("reference","artifact_hash")}
                blocks[(name,index,sample.get("weight"),f["rule_id"],f["scope"],path,
                        tuple(f["glyphs"]),sha(encode(evidence)))] += 1
    return blocks


def propose_repair(db, project, context, payload):
    check_stage(project, *PRODUCTION, PRIVATE)
    require(not project.get("proposal"), "PENDING_PROPOSAL")
    exact(payload, ("weight","search"))
    w = payload["weight"]
    require(type(w) is int and str(w) in project["masters"], "UNKNOWN_MASTER")
    old = project["masters"][str(w)]
    candidate, record, binaries = search(old, project["contract"], w, payload["search"],
                                         project["locked"] if w == 400 else [])
    record.update(branch=context["branch"], source_revision=context["head"])
    if candidate is None:
        project["proposal"] = None
        project["last_repair"] = object_put(db, encode(record))
        return {"repair":project["last_repair"], "status":record["status"], "proposal":None}, []
    # Full family/format QA remains the build gate. Check the candidate across all
    # currently complete masters before offering it to a reviewer.
    from .drawing import coverage
    c = project["contract"]
    ready = all(coverage(c) <= project["masters"].get(str(weight),{}).get("glyphs",{}).keys() for weight in c["weights"])
    if ready:
        from .build import compile_family
        for masters, label in [(project["masters"], "before"), (dict(project["masters"], **{str(w):candidate}), "after")]:
            try:
                _, reports = compile_family(masters,c)
            except Exception as exc:
                # The compiler can raise backend-specific errors. No candidate advances
                # after an incomplete check. Keep the exception class in private evidence.
                record.update(status="manual_review", family_validation="compiler_failed",
                              failed_arm=label, error_type=type(exc).__name__)
                project["last_repair"] = object_put(db,encode(record))
                return {"repair":project["last_repair"],"status":"manual_review","proposal":None}, []
            blocks = family_blockers(reports)
            if label == "before":
                base_blocks = blocks
            elif blocks-base_blocks:
                record.update(status="manual_review", family_validation="new_blocker",
                              new_blockers=list((blocks-base_blocks).elements()))
                project["last_repair"] = object_put(db,encode(record))
                return {"repair":project["last_repair"],"status":"manual_review","proposal":None}, []
    record["family_validation"] = "all_binaries" if ready else "partial_master_only"
    proof = store_proposal(db, project, context, "Bounded evidence-driven correction", str(w), old, candidate, [],
                           repair_record=record, binaries=binaries)
    project["last_repair"] = object_put(db, encode(record))
    return dict(proof, repair=project["last_repair"], status="candidate"), []

def reject(db, project, context, payload):
    from .drawing import short
    check_stage(project, *PRODUCTION, PRIVATE)
    exact(payload, ("proposal", "reviewed_proof", "actor", "reason"))
    require(project["proposal"] and project["proposal"] == payload["proposal"], "STALE_PROPOSAL")
    proposal = json.loads(object_get(db, project["proposal"]))
    record = proposal.get("repair")
    require(record and payload["reviewed_proof"] == proposal["html"], "REPAIR_PROOF_APPROVAL_REQUIRED")
    # A later stage invalidates acceptance. A deliberate decline of the exact
    # still-pending artifact can always clear it, without changing a drawing.
    require(context["branch"] == record["branch"], "STALE_REPAIR_SOURCE")
    rejection = dict(record, status="rejected", actor=short(payload["actor"]), reason=short(payload["reason"]))
    project["last_repair"] = object_put(db, encode(rejection))
    project["proposal"] = None
    return {"status":"rejected", "repair":project["last_repair"]}, []
