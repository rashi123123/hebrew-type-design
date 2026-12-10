"""Branch from a revision and prepare, merge or apply a selection of glyph edits."""

import json
from copy import deepcopy

from .checks import encode, require, sha
from .drawing import exact, materialize, resolved, short
from .stages import (
    APPROVE,
    DRAW,
    PRIVATE,
    PRODUCTION,
    REFINE,
    SELECT,
    check_stage,
    clear_delivery,
)
from .state import ancestors, object_get, object_put, snapshot
from .state import parents as parent_revisions


def differences(a, b):
    return [
        k
        for k in sorted(a["glyphs"].keys() | b["glyphs"].keys())
        if resolved(a, k) != resolved(b, k)
    ]


def branch(db, project, context, payload):
    parents = []
    exact(payload, ("name",), ("from",))
    if "from" in payload:
        require(payload["from"] in ancestors(db, context["head"]), "UNKNOWN_ANCESTOR")
        project.clear()
        project.update(snapshot(db, payload["from"]))
        parents = [payload["from"]]
    clear_delivery(project)
    project.pop("last_feedback", None)
    project.pop("last_repair", None)
    if project["stage"] in (SELECT, APPROVE):
        project["stage"] = DRAW if project["stage"] == SELECT else REFINE
    project["proof"] = None
    return {}, parents


def previous_master(project, payload):
    check_stage(project, *PRODUCTION, PRIVATE)
    short(payload["reason"])
    require(payload["weight"] in project["contract"]["weights"], "UNKNOWN_MASTER")
    weight = str(payload["weight"])
    return weight, project["masters"].get(weight, {"reason": "New master", "glyphs": {}})


def propose(db, project, context, payload):
    exact(payload, ("weight", "drawing", "reason"))
    weight, old = previous_master(project, payload)
    return store_proposal(
        db, project, context, payload["reason"], weight, old, payload["drawing"], []
    ), []


def merge_proposal(db, project, context, payload):
    exact(payload, ("weight", "from", "glyphs", "reason"))
    weight, old = previous_master(project, payload)
    drawing, parents = merge(db, context, project, payload, old, weight)
    return store_proposal(
        db, project, context, payload["reason"], weight, old, drawing, parents
    ), []


def store_proposal(db, project, context, reason, weight, old, drawing, parents, *, repair_record=None, binaries=None):
    design_contract = project["contract"]
    materialize(drawing, design_contract["family"])
    affected = differences(old, drawing)
    require(affected, "EMPTY_PATCH")
    details = {k: {"before": resolved(old, k), "after": resolved(drawing, k)} for k in affected}
    proposal = {
        "weight": weight,
        "drawing": drawing,
        "affected": affected,
        "reason": reason,
        "parents": parents,
        "impact": details,
    }
    if old["glyphs"] and all(
        set(design_contract["controls"]) <= draw["glyphs"].keys() for draw in (old, drawing)
    ):
        from .proof import render

        _, comparison, _ = render(
            context, design_contract, {"Before": old, "After": drawing}, partial=True, binaries=binaries
        )
        proposal["html"] = object_put(db, comparison)
    if repair_record is not None:
        require("html" in proposal, "REPAIR_PROOF_REQUIRED")
        proposal["repair"] = repair_record
    project["proposal"] = object_put(db, encode(proposal))
    return {
        "proposal": project["proposal"],
        "affected": affected,
        "locked": [k for k in affected if weight == "400" and k in project["locked"]],
    }


def apply(db, project, context, payload):
    design_contract = project["contract"]
    check_stage(project, *PRODUCTION, PRIVATE)
    exact(payload, ("proposal", "accept", "actor", "evidence"), ("reviewed_proof",))
    require(payload["proposal"] == project["proposal"] and project["proposal"], "STALE_PROPOSAL")
    short(payload["actor"])
    short(payload["evidence"])
    proposal = json.loads(object_get(db, project["proposal"]))
    requested = payload["accept"]
    affected = set(proposal["affected"])
    weight = proposal["weight"]
    require(
        isinstance(requested, list) and requested and set(requested) <= affected,
        "IMPACT_NOT_APPROVED",
    )
    old = project["masters"].get(weight, {"glyphs": {}, "reason": "New master"})
    if "repair" in proposal:
        from .intake import decision_evidence
        decision_evidence(payload["evidence"], "decision")
        record = proposal["repair"]
        require(payload.get("reviewed_proof") == proposal["html"], "REPAIR_PROOF_APPROVAL_REQUIRED")
        require(set(requested) == affected and len(requested) == len(affected), "REPAIR_NEEDS_EXACT_SCOPE")
        require(record["branch"] == context["branch"] and record["source"] == sha(encode(old)) and
                parent_revisions(db, context["head"]) == [record["source_revision"]], "STALE_REPAIR_SOURCE")
    else:
        require("reviewed_proof" not in payload, "INVALID_FIELDS")
    drawing = (
        proposal["drawing"]
        if set(requested) == affected
        else partial(old, proposal["drawing"], requested)
    )
    materialize(drawing, design_contract["family"])
    changed = {
        k for k in differences(old, drawing) if not (k.startswith("_f") and k not in old["glyphs"])
    }
    require(
        changed == set(requested)
        and (weight != "400" or not changed.intersection(project["locked"])),
        "IMPACT_NOT_APPROVED",
    )
    parents = proposal["parents"]
    clear_delivery(project)
    project["masters"][weight] = drawing
    project["proof"] = None
    return {}, parents


def partial(old, new, selected):
    """Freeze unselected token values and component chains if a shared dependency changed."""
    result = deepcopy(new)
    for k in set(old["glyphs"]) | set(new["glyphs"]):
        if k in selected:
            continue
        if k not in old["glyphs"]:
            result["glyphs"].pop(k, None)
            continue
        if resolved(old, k) == resolved(new, k):
            continue
        expanded = resolved(old, k)[0]

        def freeze(tree):
            row, children = deepcopy(tree)
            if row.get("components"):
                for comp, child in zip(row["components"], children):
                    alias = "_f" + sha(encode(child))[:24]
                    result["glyphs"][alias] = freeze(child)
                    comp["glyph"] = alias
            return row

        result["glyphs"][k] = freeze(expanded)
    return result


def merge(db, context, project, payload, old, weight):
    source = snapshot(db, payload["from"])
    incoming = source["masters"].get(weight)
    require(
        incoming
        and isinstance(payload["glyphs"], list)
        and payload["glyphs"]
        and set(payload["glyphs"]) <= incoming["glyphs"].keys(),
        "UNKNOWN_SELECTION",
    )
    common = set(ancestors(db, context["head"])).intersection(ancestors(db, payload["from"]))
    dominated = {parent for revision in common for parent in parent_revisions(db, revision)}
    closest = list(common - dominated)
    require(len(closest) == 1, "AMBIGUOUS_MERGE_BASE")
    base = snapshot(db, closest[0])["masters"].get(weight, {"glyphs": {}})
    result = deepcopy(old)
    for k in payload["glyphs"]:
        here, there, then = (resolved(drawing, k) for drawing in (old, incoming, base))
        require(here in (then, there), "MERGE_CONFLICT " + k)
        result["glyphs"][k] = deepcopy(incoming["glyphs"][k])
    materialize(result, project["contract"]["family"])
    require(
        all(resolved(result, k) == resolved(incoming, k) for k in payload["glyphs"]),
        "MERGE_DEPENDENCY_CONFLICT",
    )
    require(set(differences(old, result)) <= set(payload["glyphs"]), "MERGE_DEPENDENCY_CONFLICT")
    return result, [payload["from"]]


REVISION_COMMANDS = {"branch": branch, "propose": propose, "merge": merge_proposal, "apply": apply}
