"""Import legacy project evidence or materialize artifacts in the private project directory."""

import json
import os
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

from .checks import require, sha
from .drawing import materialize
from .metrics import apply_family_metrics
from .handoff import saved_package
from .private_io import private_directory, read_private, save_output, snapshot_ufo
from .state import object_get, snapshot, start
from .workflow import initial


def migrate(source, root, design_contract):
    require(
        root.absolute() != source.absolute()
        and not root.absolute().is_relative_to(source.absolute()),
        "MIGRATION_DESTINATION",
    )
    private_directory(source)
    require(
        not any(os.path.lexists(source / n) for n in ("comparison.json", "study.json")),
        "EXTERNAL_DATA",
    )
    record = read_private(source / "rights.json")
    rights = json.loads(record)
    require(
        rights.get("mode") == "original"
        and rights.get("external_assets") == []
        and rights.get("comparison") is None,
        "EXTERNAL_DATA",
    )
    require(
        design_contract["prompt"] == rights["prompt"]
        and design_contract["brief"] == rights["brief"],
        "ORIGINAL_BRIEF_REQUIRED",
    )
    project = initial(design_contract)
    files = {"rights.json": record.encode()}
    if os.path.lexists(source / "workflow.json"):
        files["workflow.json"] = read_private(source / "workflow.json").encode()
    if os.path.lexists(source / "Family.ufo"):
        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "Family.ufo"
            for key in snapshot_ufo(source, dest):
                files["Family.ufo/" + key] = (dest / key).read_bytes()
    for path in source.glob("handoff-*/private-review.json"):
        require(len(files) < 4200, "MIGRATION_SIZE")
        files[str(path.relative_to(source))] = read_private(path).encode()
    require(sum(map(len, files.values())) <= 40_000_000, "MIGRATION_SIZE")
    project["legacy"] = {"status": "legacy_unverified"}
    return start(root, project, files)


def export_sources(db, project, folder, head):
    require(project["masters"], "APPROVE_FIRST")
    target = folder / ("sources-" + head)
    require(not os.path.lexists(target), "OUTPUT_EXISTS")
    with TemporaryDirectory(dir=folder) as tmp:
        staged = Path(tmp) / "sources"
        staged.mkdir(mode=0o700)
        if project["build"]:
            build = json.loads(object_get(db, project["build"]))
            for name, key in build["ufo_files"].items():
                rel = PurePosixPath(name)
                require(
                    rel.parts
                    and not rel.is_absolute()
                    and ".." not in rel.parts
                    and ":" not in name
                    and "\\" not in name,
                    "INVALID_SOURCE_PATH",
                )
                file = staged.joinpath(*rel.parts)
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(object_get(db, key))
        else:
            write_editable_sources(project, staged)
        os.rename(staged, target)
    return {"path": str(target)}


def write_editable_sources(project, directory):
    from fontTools.designspaceLib import DesignSpaceDocument

    contract = project["contract"]
    weights = contract["weights"]
    document = DesignSpaceDocument()
    document.addAxisDescriptor(
        name="Weight", tag="wght", minimum=min(weights), maximum=max(weights), default=400
    )
    fonts = {
        value: materialize(drawing, contract["family"], "Weight" + value, int(value), contract)
        for value, drawing in project["masters"].items()
    }
    if fonts:
        apply_family_metrics(fonts.values(), contract)
    for value, font in fonts.items():
        name = "Weight" + value
        filename = name + ".ufo"
        font.save(directory / filename)
        document.addSourceDescriptor(filename=filename, name=name, location={"Weight": int(value)})
    if len(weights) > 1:
        document.write(directory / "Family.designspace")


def materialize_proof(db, folder, prefix, key, contract):
    from .proof import display_copy

    page = display_copy(object_get(db, key), contract)
    return save_output(folder, prefix + "-" + sha(page) + ".html", page)


def view_proof(args, db, project):
    if args.revision:
        project = snapshot(db, args.revision)
    if args.round is not None:
        require(
            args.direction in project["rounds"]
            and 1 <= args.round <= len(project["rounds"][args.direction]),
            "UNKNOWN_ROUND",
        )
        item = project["rounds"][args.direction][args.round - 1]
    else:
        item = project["proof"]
    require(item, "PRESENT_FIRST")
    key = item["comparison"] if args.before_after else item["html"]
    return {"path": materialize_proof(db, args.folder, "proof", key, project["contract"])}


def save_artifact(args, db, project):
    if args.name == "font.zip":
        name, key = saved_package(project)
    else:
        require(project["build"], "PRIVATE_BUILD_REQUIRED")
        files = json.loads(object_get(db, project["build"]))["files"]
        require(args.name in files, "UNKNOWN_ARTIFACT")
        key = files[args.name]
        name = "private-" + key[:16] + "-" + args.name
    return {"path": save_output(args.folder, name, object_get(db, key))}
