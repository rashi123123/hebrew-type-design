"""Design commands: from a text brief through direction choice and creative approval."""

import json
from copy import deepcopy
from datetime import datetime, timezone

from .checks import encode, require
from .drawing import (
    DIRECTIONS,
    ROUTES,
    contract,
    control_ink,
    exact,
    materialize,
    short,
)
from . import review
from .directions import compare_controls
from .handoff import RELEASE_COMMANDS
from .intake import decision_evidence
from .revisions import REVISION_COMMANDS, differences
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
from .toolcheck import check_build
from .state import object_get, object_put, token


def initial(brief):
    return {
        "contract": contract(brief),
        "stage": DRAW,
        "directions": {},
        "rounds": {},
        "reviews": [],
        "chosen": None,
        "proof": None,
        "decisions": [],
        "locked": [],
        "masters": {},
        "proposal": None,
        "build": None,
        "metadata": None,
        "attestation": None,
    }


def reset_design(project, new_contract):
    # Revision history keeps the old design and any handoff receipt.
    project.update(initial(new_contract))
    for key in ("receipt", "last_feedback", "last_repair", "refined", "required_rounds", "compatibility"):
        project.pop(key, None)


def proof_check(project, context, data):
    proof = project.get("proof")
    require(
        proof and data.get("proof") == proof["id"] and proof["branch"] == context["branch"],
        "STALE_PROOF",
    )
    return proof


def decision(project, context, payload, kind):
    proof = proof_check(project, context, payload)
    for k in ("actor", "evidence", "decision"):
        short(payload[k])
    decision_evidence(payload["decision"], "decision")
    row = {
        "actor_ref": payload["actor"],
        "evidence_ref": payload["evidence"],
        "decision": payload["decision"],
        "decision_kind": kind,
        "scope": payload.get("keep", project["contract"]["controls"]),
        "direction": payload.get("direction", project["chosen"]),
        "proof_id": proof["id"],
        "target_revision": proof["revision"],
        "source": "user_action",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    project["decisions"].append(row)


def check_control(drawing, design_contract):
    require(
        set(drawing["glyphs"]) >= set(design_contract["controls"] + " ") | {".notdef"}
        and all(
            k in design_contract["controls"] + " " or k == ".notdef" or k.startswith("_")
            for k in drawing["glyphs"]
        ),
        "CONTROL_SCOPE",
    )
    materialize(drawing, design_contract["family"])


def direction_keys(contract):
    return DIRECTIONS[:contract.get("quick_directions", 3)]


def present(db, project, context, payload):
    from .proof import render

    exact(payload, ())
    phase = project["stage"]
    check_stage(project, DRAW, REFINE, *PRODUCTION, PRIVATE)
    design_contract = project["contract"]
    comparison = {}
    if phase == DRAW:
        keys = direction_keys(design_contract)
        rounds = 1 if len(keys) < 3 else 2
        require(set(project["directions"]) == set(keys)
                and all(len(project["rounds"][k]) >= rounds for k in keys),
                "THREE_REVISED_DIRECTIONS_REQUIRED" if len(keys) == 3 else "QUICK_DIRECTIONS_REQUIRED")
        require(all(len(project["rounds"][k]) >= n for k, n in project.get("required_rounds", {}).items()),
                "REQUESTED_REVISIONS_REQUIRED")
        drawings = project["directions"]
        require(len({drawing["reason"] for drawing in drawings.values()}) == len(keys),
                "INDISTINCT_DIRECTIONS")
        comparison = compare_controls(drawings, design_contract) if len(keys) > 1 else {}
        review.sketch_reviews(project, context["branch"], keys)
        project["stage"] = SELECT
    elif phase == REFINE:
        require(project.get("refined"), "REFINEMENT_REQUIRED")
        review.sketch_reviews(project, context["branch"], [project["chosen"]], refining=True)
        drawings = {project["chosen"]: project["directions"][project["chosen"]]}
        project["stage"] = APPROVE
    else:
        drawings = {"Regular": project["masters"]["400"]}
    binaries = None
    if phase == PRIVATE:
        built = json.loads(object_get(db, project["build"]))["files"]
        variable = "Font-Variable.ttf" in built
        name = "Font-Variable.ttf" if variable else "Font.ttf"
        binaries = {"Regular": object_get(db, built[name])}
    proof_id, page, model = render(
        context,
        design_contract,
        drawings,
        production=phase in (*PRODUCTION, PRIVATE),
        binaries=binaries,
        partial=phase in PRODUCTION,
    )
    project["proof"] = {
        "id": proof_id,
        "revision": context["head"],
        "branch": context["branch"],
        "html": object_put(db, page),
        "directions": {k: v["chars"] for k, v in model["assets"].items()},
    }
    if phase == PRIVATE:
        project["proof"]["build"] = project["build"]
    if comparison:
        project["proof"]["comparison"] = comparison
    return {"proof": proof_id, "direction_options": list(drawings) if phase == DRAW else []}, []


def sketch(db, project, context, payload):
    design_contract = project["contract"]
    exact(payload, ("direction", "drawing"))
    check_stage(project, DRAW, REFINE)
    direction, drawing = payload["direction"], payload["drawing"]
    require(
        direction in (direction_keys(design_contract) if project["stage"] == DRAW else [project["chosen"]]),
        "WRONG_DIRECTION",
    )
    check_control(drawing, design_contract)
    old = project["directions"].get(direction)
    if old:
        changes = differences(old, drawing)
        require(
            control_ink(old, design_contract) != control_ink(drawing, design_contract),
            "REFINE_CONTROL_OUTLINES",
        )
        require(changes and not set(changes).intersection(project["locked"]), "NO_EDIT_OR_LOCKED")
    else:
        changes = list(design_contract["controls"])
    from .proof import render

    proof_id, page, _ = render(context, design_contract, {direction: drawing})
    project["rounds"].setdefault(direction, []).append(
        {
            "branch": context["branch"],
            "drawing": object_put(db, encode(drawing)),
            "proof": proof_id,
            "html": object_put(db, page),
            "changed": changes,
            "reason": drawing["reason"],
        }
    )
    if old:
        _, comparison, _ = render(context, design_contract, {"Before": old, "After": drawing})
        project["rounds"][direction][-1]["comparison"] = object_put(db, comparison)
    project["directions"][direction] = drawing
    project["refined"] = project["stage"] == REFINE
    project["proof"] = None
    return {"changed": changes, "proof": proof_id}, []


def choose(db, project, context, payload):
    design_contract = project["contract"]
    check_stage(project, SELECT)
    exact(payload, ("direction", "actor", "evidence", "decision", "proof"), ("keep",))
    require(payload["direction"] in project["directions"], "WRONG_DIRECTION")
    keep = payload.get("keep", [])
    require(
        isinstance(keep, list) and set(keep) <= set(design_contract["controls"]),
        "UNKNOWN_SELECTION",
    )
    proof_check(project, context, payload)
    review.require_resolved(project, context["branch"], payload["proof"], payload["direction"])
    decision(project, context, payload, "choose_direction")
    project.update(
        stage=REFINE, chosen=payload["direction"], locked=keep, refined=False, proof=None
    )
    return {}, []


def reopen(db, project, context, payload):
    design_contract = project["contract"]
    exact(payload, ("proof", "mode", "note"), ("unlock", "directions"))
    proof_check(project, context, payload)
    short(payload["note"])
    require(payload["mode"] in ("new-set", "refine", "revise-directions"), "INVALID_MODE")
    require("directions" not in payload or payload["mode"] == "revise-directions", "INVALID_FIELDS")
    if payload["mode"] == "new-set":
        reset_design(project, design_contract)
    elif payload["mode"] == "revise-directions":
        check_stage(project, SELECT)
        keys = payload.get("directions")
        require(isinstance(keys, list) and keys and set(keys) <= project["directions"].keys(), "WRONG_DIRECTION")
        project.update(stage=DRAW, proof=None, required_rounds={k: len(project["rounds"][k])+1 for k in keys})
    else:
        require(project["chosen"], "CHOOSE_FIRST")
        project.update(
            stage=REFINE,
            locked=[k for k in project["locked"] if k not in payload.get("unlock", [])],
            refined=False,
            proof=None,
            masters={},
        )
    clear_delivery(project)
    return {}, []


def approve(db, project, context, payload):
    design_contract = project["contract"]
    check_stage(project, APPROVE)
    exact(payload, ("proof", "actor", "evidence", "decision"))
    proof_check(project, context, payload)
    review.require_resolved(project, context["branch"], payload["proof"], project["chosen"])
    decision(project, context, payload, "approve_refinement")
    project.update(
        stage=PRODUCTION[0],
        locked=list(design_contract["controls"]),
        masters={"400": deepcopy(project["directions"][project["chosen"]])},
    )
    return {}, []


def feedback(db, project, context, payload):
    exact(
        payload,
        (
            "v",
            "kind",
            "project",
            "branch",
            "revision",
            "proof",
            "direction",
            "selection",
            "changes",
            "note",
            "request_id",
        ),
        ("context",),
    )
    proof = proof_check(project, context, payload)
    require(
        payload["v"] == 1
        and payload["kind"] == "design_feedback"
        and payload["branch"] == context["branch"]
        and payload["project"] == context["project"]
        and payload["revision"] == proof["revision"]
        and payload["direction"] in proof["directions"],
        "STALE_PROOF",
    )
    selection = payload["selection"]
    require(
        isinstance(selection, list)
        and len(selection) <= 128
        and all(
            isinstance(k, str) and len(k) == 1 and k in proof["directions"][payload["direction"]]
            for k in selection
        ),
        "UNKNOWN_SELECTION",
    )
    require(
        isinstance(payload["note"], str)
        and len(payload["note"]) <= 600
        and isinstance(payload["changes"], list)
        and len(payload["changes"]) <= 12,
        "INVALID_FEEDBACK",
    )
    for row in payload["changes"]:
        exact(row, ("trait", "intent"))
        require(
            row["trait"] in review.TRAITS
            and row["intent"] in ("increase", "decrease"),
            "INVALID_TRAIT",
        )
    if "context" in payload:
        detail = payload["context"]
        exact(detail, ("text", "size_px", "weight", "kerning"))
        short(detail["text"], 2000)
        require(type(detail["size_px"]) in (int, float) and 1 <= detail["size_px"] <= 512
                and type(detail["weight"]) in (int, float) and 1 <= detail["weight"] <= 1000
                and type(detail["kerning"]) is bool, "INVALID_FEEDBACK_CONTEXT")
    token(payload["request_id"])
    project["last_feedback"] = payload
    return {}, []


def route(db, project, context, payload):
    design_contract = project["contract"]
    exact(payload, ("route",))
    require(payload["route"] in ROUTES, "INVALID_ROUTE")
    if payload["route"] != design_contract["route"]:
        check_stage(project, DRAW)
    design_contract["route"] = payload["route"]
    return {}, []


def scope(db, project, context, payload):
    exact(payload, ("contract", "reason"))
    short(payload["reason"])
    reset_design(project, payload["contract"])
    return {}, []


def advance(db, project, context, payload):
    design_contract = project["contract"]
    exact(payload, ("next", "evidence"))
    check_stage(project, *PRODUCTION)
    short(payload["evidence"])
    stages = [
        stage
        for stage in PRODUCTION
        if stage != "FAMILY_DEVELOPMENT" or design_contract["weights"] != [400]
    ]
    next_index = stages.index(project["stage"]) + 1
    require(next_index < len(stages) and stages[next_index] == payload["next"], "INVALID_STAGE")
    project["stage"] = payload["next"]
    return {}, []


def propose_repair(db, project, context, payload):
    from .repair import propose_repair as propose
    return propose(db, project, context, payload)


def reject_repair(db, project, context, payload):
    from .repair import reject
    return reject(db, project, context, payload)


DESIGN_COMMANDS = {
    "sketch": sketch,
    "repair": propose_repair,
    "reject-repair": reject_repair,
    "present": present,
    "choose": choose,
    "reopen": reopen,
    "approve": approve,
    "feedback": feedback,
    "review": review.record,
    "check-tools": check_build,
    "route": route,
    "scope": scope,
    "advance": advance,
}
COMMANDS = {**DESIGN_COMMANDS, **REVISION_COMMANDS, **RELEASE_COMMANDS}


def handle(op, db, project, context, payload):
    require(op in COMMANDS, "UNKNOWN_OPERATION")
    return COMMANDS[op](db, project, context, payload)
