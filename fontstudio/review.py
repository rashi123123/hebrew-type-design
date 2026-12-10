"""Local role assignments and observations attached to the rendered revision inspected."""
from .checks import require
from .drawing import PROOF_CONTROLS, exact, short
from .stages import APPROVE, DRAW, PRIVATE, REFINE, SELECT, check_stage
from .state import object_get

ROLES = {
    "director": "Choose constructions and comparable proof words from the independent brief.",
    "typographer": "Read the controls at the requested sizes. Identify letter or mark ambiguities.",
    "designer": "Correct named outlines and preserve the previous drawing and same-size proof.",
    "spacing": "Compare repeated letters, side bearings, word spaces and exceptional pairs.",
    "opentype": "Inspect cmap, GPOS, metrics and shaped output across requested formats and weights.",
    "critic": "Open the actual rendered proof. Locate a visible weakness and prescribe a correction.",
    "qa": "Verify the binary findings, intermediate weights, platform checks and before/after evidence.",
}
PRODUCTION_ROLES = ("typographer", "spacing", "opentype", "qa")
TRAITS = ("spacing", "width", "terminal_roundness", "stroke", "contrast", "counter",
          "overshoot", "kerning", "mark_clearance", "distinction")


def current_artifacts(project, branch):
    """Proof IDs are branch-local. A branch can inherit a drawing and re-render it."""
    if project["stage"] in (DRAW, REFINE):
        choices = project["rounds"].items()
        if project["stage"] == REFINE:
            choices = [(project["chosen"], project["rounds"][project["chosen"]])]
        return {key: items[-1] for key, items in choices
                if items and items[-1].get("branch", branch) == branch}
    proof = project["proof"]
    if not proof or proof["branch"] != branch:
        return {}
    return {key: dict(proof=proof["id"], html=proof["html"]) for key in proof["directions"]}


def plan(project, context):
    artifacts = current_artifacts(project, context["branch"])
    reviews = project.get("reviews", [])
    targets = {}
    for direction, item in artifacts.items():
        targets[direction] = {
            "round": len(project["rounds"][direction]) if project["stage"] in (DRAW, REFINE) else None,
            "proof": item["proof"], "artifact": item["html"],
            "roles_recorded": sorted({r["role"] for r in reviews
                                      if r["proof"] == item["proof"] and r["direction"] == direction
                                      and r["branch"] == context["branch"]}),
        }
    return dict(route=project["contract"]["route"], roles=ROLES, targets=targets,
                stage=project["stage"], execution=["single_agent", "separate_agent", "human"])


def record(db, project, context, payload):
    check_stage(project, DRAW, REFINE, SELECT, APPROVE, PRIVATE)
    exact(payload, ("role", "execution", "reviewer", "direction", "proof", "artifact",
                    "word", "size_px", "glyphs", "observation", "severity", "remediation",
                    "render_evidence"), ("designer_run", "reviewer_run"))
    require(payload["role"] in ROLES and payload["execution"] in
            ("single_agent", "separate_agent", "human"), "INVALID_REVIEW_ROLE")
    targets = current_artifacts(project, context["branch"])
    direction = payload["direction"]
    target = targets.get(direction)
    require(target and payload["proof"] == target["proof"] and payload["artifact"] == target["html"],
            "STALE_PROOF")
    object_get(db, target["html"])
    for field in ("reviewer", "word", "observation", "remediation", "render_evidence"):
        short(payload[field])
    if payload["execution"] == "separate_agent":
        for field in ("designer_run", "reviewer_run"):
            short(payload.get(field), 160)
        require(payload["designer_run"] != payload["reviewer_run"], "SAME_REVIEWER_RUN")
    else:
        require("designer_run" not in payload and "reviewer_run" not in payload, "INVALID_REVIEW_RUN")
    glyphs = payload["glyphs"]
    chars = (project["proof"]["directions"][direction] if project["proof"]
             else project["contract"]["controls"] + " ")
    require(isinstance(glyphs, list) and 0 < len(glyphs) <= 32
            and all(isinstance(g, str) and len(g) == 1 and g in chars for g in glyphs)
            and set(payload["word"]) <= set(chars) | PROOF_CONTROLS and set(glyphs) <= set(payload["word"]),
            "UNKNOWN_SELECTION")
    require(type(payload["size_px"]) is int and 8 <= payload["size_px"] <= 256
            and payload["severity"] in ("info", "recommendation", "warning", "block"),
            "INVALID_REVIEW_DETAIL")
    # The host supplies the observation and execution identities. Only references are machine-checked.
    project.setdefault("reviews", []).append(dict(payload, branch=context["branch"],
        evidence_class="human_judgment" if payload["execution"] == "human" else "visual_assessment"))
    return {"proof": target["proof"], "recorded_role": payload["role"]}, []


def has_review(project, branch, proof, direction, role):
    return any(r["branch"] == branch and r["proof"] == proof and
               r["direction"] == direction and r["role"] == role for r in project.get("reviews", []))


def sketch_reviews(project, branch, directions, refining=False):
    route = project["contract"]["route"]
    for key in directions:
        rounds = project["rounds"][key]
        require_resolved(project, branch, rounds[-1]["proof"], key)
        if route == "Quick":
            continue
        if not refining:
            # Any observed earlier iteration followed by an actual outline correction.
            require(any(has_review(project, branch, r["proof"], key, "critic")
                        for r in rounds[:-1]), "REVIEW_THEN_REVISE")
        if route == "Professional":
            require(has_review(project, branch, rounds[-1]["proof"], key, "critic"),
                    "REVIEW_REVISED_PROOF")


def require_resolved(project, branch, proof, direction):
    require(not any(r["branch"] == branch and r["proof"] == proof and
                    r["direction"] == direction and r["severity"] == "block"
                    for r in project.get("reviews", [])), "REVISE_BLOCKED_PROOF")


def final_reviews(project, branch):
    if project["contract"]["route"] == "Professional":
        proof = project["proof"]
        require(proof and proof.get("build") == project["build"] and
                all(has_review(project, branch, proof["id"], "Regular", r) for r in PRODUCTION_ROLES),
                "REVIEW_COMPILED_FAMILY")
        require_resolved(project, branch, proof["id"], "Regular")
