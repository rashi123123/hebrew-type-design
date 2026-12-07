"""Project stages, recommended actions and questions for human review."""

from .checks import require

DRAW = "SKETCH_EXPLORATION"
SELECT = "AWAITING_DIRECTION_APPROVAL"
REFINE = "DESIGN_REFINEMENT"
APPROVE = "AWAITING_DESIGN_APPROVAL"
PRODUCTION = (
    "ALPHABET_DEVELOPMENT",
    "SPACING_AND_SUPPORT",
    "FAMILY_DEVELOPMENT",
    "QUALITY_ASSURANCE",
)
PRIVATE = "PRIVATE_BUILD_READY"
HANDOFF = "HANDOFF_REVIEW"
READY = "RELEASE_READY"


def check_stage(project, *allowed):
    require(project["stage"] in allowed, "INVALID_STAGE")


def clear_delivery(project):
    project.pop("receipt", None)
    project.update(build=None, metadata=None, attestation=None, proposal=None)
    if project["stage"] in (PRIVATE, HANDOFF, READY):
        project["stage"] = "QUALITY_ASSURANCE"


ACTIONS = {
    DRAW: ("sketch", "present"),
    SELECT: ("choose", "feedback", "reopen"),
    REFINE: ("sketch", "present"),
    APPROVE: ("approve", "feedback", "reopen"),
    **{stage: ("propose", "apply", "present", "advance") for stage in PRODUCTION[:-1]},
    PRODUCTION[-1]: ("propose", "apply", "build"),
    PRIVATE: ("inspect", "review-metadata"),
    HANDOFF: ("attest",),
    READY: ("package",),
}

ATTESTATION_RECORDED = "הצהרת המפעיל נרשמה"


def next_actions(project):
    stage = project["stage"]
    if stage in (HANDOFF, READY) and "embedding" not in project["contract"]:
        return ["scope"]
    if stage == READY and project["attestation"].get("font_files_authorized") is not True:
        return ["review-metadata"]
    return list(ACTIONS[stage])


def review_interaction(stage):
    if stage == HANDOFF:
        return {
            "kind": "font_file_permission",
            "question": "האם ההרשאה כוללת מסירת קובצי הפונט עצמם לנמען ולפעולה שנבחרו?",
            "options": ["צילום PNG בלבד", "מסירת קובצי הפונט"],
            "allow_free_text": True,
        }
    if stage == SELECT:
        return {
            "kind": "direction_choice",
            "question": "איזה כיוון נמשיך לעדן?",
            "options": ["A", "B", "C"],
            "allow_free_text": True,
        }
    if stage == APPROVE:
        return {
            "kind": "refined_design_approval",
            "question": "האם העיצוב המעודן מוכן להמשך?",
            "options": ["לאשר את העיצוב", "לבקש תיקונים"],
            "allow_free_text": True,
        }
    return None
