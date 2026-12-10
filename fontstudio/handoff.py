"""Build privately, inspect recipient metadata and package the authorized font files."""

import json
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from .checks import encode, require, sha
from .drawing import exact
from .intake import decision_evidence, evidence, recorded_date
from .stages import (
    ATTESTATION_RECORDED,
    HANDOFF,
    PRIVATE,
    PRODUCTION,
    READY,
    check_stage,
    clear_delivery,
    next_actions,
)
from .state import object_get, object_put


def require_file_handoff(contract, attestation):
    require(isinstance(attestation, dict), "INVALID_FIELDS")
    require("embedding" in contract, "CHOOSE_EMBEDDING_FOR_HANDOFF")
    require(attestation.get("font_files_authorized") is True, "FONT_FILES_NOT_AUTHORIZED_USE_PNG")


def license_bytes(contract):
    return (contract.get("license", "") + "\n").encode("utf-8")


def build_private(db, project, _context, payload):
    from .build import compiler_key

    exact(payload, ())
    check_stage(project, PRODUCTION[-1], PRIVATE)
    cache = compiler_key(project["masters"], project["contract"])
    row = db.execute("SELECT artifact FROM builds WHERE key=?", (cache,)).fetchone()
    if row:
        artifact = row[0]
        build = json.loads(object_get(db, artifact))
        for key in (*build["files"].values(), build["qa"]):
            object_get(db, key)
    else:
        build = compile_build(db, project)
        artifact = object_put(db, encode(build))
        db.execute("INSERT INTO builds VALUES (?,?)", (cache, artifact))

    same_checks = project.get("compatibility") if project.get("build") == artifact else None
    clear_delivery(project)
    if same_checks:
        project["compatibility"] = same_checks
    project.update(build=artifact, stage=PRIVATE)
    return {"build": artifact, "files": build["files"], "cached": bool(row)}, []


def compile_build(db, project):
    from .build import compile_family, versions
    from .font_binary import inspect

    design_contract = project["contract"]
    source_files = {}
    files, reports = compile_family(project["masters"], design_contract, source_files)
    problems = [
        f for r in reports.values() for q in r for f in q["findings"] if f["severity"] == "block"
    ]
    require(not problems, "QA_BLOCKED " + str([(f["rule_id"], f["scope"]) for f in problems[:5]]))
    manifest = {name: object_put(db, b) for name, b in files.items()}
    meta = {name: inspect(b) for name, b in files.items()}
    return {
        "files": manifest,
        "qa": object_put(db, encode(reports)),
        "metadata": meta,
        "tools": versions(),
        "schema": 1,
        "source": sha(encode(project["masters"])),
        "contract": sha(encode(design_contract)),
        "ufo_files": {name: object_put(db, data) for name, data in source_files.items()},
    }


def review_metadata(db, project, context, payload):
    exact(payload, ("build", "actor", "evidence"), ("advisory_resolution",))
    check_stage(project, PRIVATE, HANDOFF, READY)
    require(payload["build"] == project["build"], "STALE_BUILD")
    from .review import final_reviews
    from .toolcheck import verify_professional

    final_reviews(project, context["branch"])
    verify_professional(db, project, payload.get("advisory_resolution"))
    evidence(payload, "actor", "evidence")
    project.pop("receipt", None)
    project.update(metadata=payload, attestation=None, stage=HANDOFF)
    actions = next_actions(project)
    return {"next_actions": actions} if actions == ["scope"] else {}, []


def attest(db, project, _context, payload):
    design_contract = project["contract"]
    check_stage(project, HANDOFF)
    require_file_handoff(design_contract, payload)
    exact(
        payload,
        (
            "build",
            "manifest",
            "actor",
            "role",
            "date",
            "rights_holder",
            "rights_basis",
            "name_search",
            "recipient",
            "action",
            "permission",
            "font_files_authorized",
            "evidence",
            "license_hash",
            "embedding",
            "open_issues",
        ),
    )
    evidence(
        payload,
        "actor",
        "role",
        "rights_holder",
        "rights_basis",
        "name_search",
        "recipient",
        "evidence",
    )
    evidence(design_contract, "license")
    recorded_date(payload["date"], "date")
    decision_evidence(payload["permission"], "permission")
    build = json.loads(object_get(db, project["build"]))
    require(
        project["metadata"]["build"] == project["build"] == payload["build"]
        and payload["manifest"] == build["files"]
        and payload["action"] in ("deliver", "distribute")
        and payload["open_issues"] == []
        and design_contract.get("license")
        and payload["license_hash"] == sha(license_bytes(design_contract))
        and type(payload["embedding"]) is int
        and payload["embedding"] == design_contract["embedding"],
        "HANDOFF_SCOPE_MISMATCH",
    )
    for metadata in build["metadata"].values():
        for name_id, wanted in (
            (13, design_contract["license"]),
            (14, design_contract.get("license_url", "")),
        ):
            actual = {r["text"] for r in metadata["name_records"] if r["name_id"] == name_id}
            require(actual == ({wanted} if wanted else set()), "METADATA_MISMATCH")
        require(metadata["fs_type"] == payload["embedding"], "EMBEDDING_MISMATCH")
    project.update(attestation=payload, stage=READY)
    return {"status_label": ATTESTATION_RECORDED}, []


def package(db, project, _context, payload):
    design_contract = project["contract"]
    exact(payload, ("build", "recipient", "action"))
    check_stage(project, READY)
    from .toolcheck import verify_professional
    verify_professional(db, project)
    attestation = project["attestation"]
    require_file_handoff(design_contract, attestation)
    require(all(attestation[k] == v for k, v in payload.items()), "HANDOFF_SCOPE_MISMATCH")
    files = {name: object_get(db, key) for name, key in attestation["manifest"].items()}
    files["FONT-LICENSE.txt"] = license_bytes(design_contract)
    archive = BytesIO()
    with ZipFile(archive, "w") as z:
        for name, raw in sorted(files.items()):
            member = ZipInfo(name, (2000, 1, 1, 0, 0, 0))
            member.compress_type = ZIP_DEFLATED
            z.writestr(member, raw)
    out = {"package": object_put(db, archive.getvalue())}
    project["receipt"] = dict(
        **out, attestation=attestation, metadata=project["metadata"], publisher_verified=False
    )
    return out, []


def current_receipt(project):
    receipt = project.get("receipt")
    require(
        project["stage"] == READY and receipt and receipt["attestation"] == project["attestation"],
        "HANDOFF_REQUIRED",
    )
    return receipt


def saved_package(project):
    receipt = current_receipt(project)
    require_file_handoff(project["contract"], project["attestation"])
    return "handoff-" + sha(encode(receipt))[:24] + ".zip", receipt["package"]


RELEASE_COMMANDS = {
    "build": build_private,
    "review-metadata": review_metadata,
    "attest": attest,
    "package": package,
}
