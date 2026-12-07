"""Local Hebrew type studio. Run python studio.py --help from the installed skill."""

import argparse
import json
import sqlite3
import sys
from contextlib import closing
from functools import partial
from pathlib import Path

from fontstudio.checks import require, sha
from fontstudio.handoff import current_receipt, license_bytes
from fontstudio.intake import brief_rule
from fontstudio.private_io import read_private
from fontstudio.project_files import (
    export_sources,
    materialize_proof,
    migrate,
    save_artifact,
    view_proof,
)
from fontstudio.revisions import differences
from fontstudio.stages import (
    ATTESTATION_RECORDED,
    READY,
    next_actions,
    review_interaction,
)
from fontstudio.state import (
    connect,
    mutate,
    object_get,
    pointer,
    recover,
    snapshot,
    start,
)
from fontstudio.workflow import COMMANDS, handle, initial


def data_arg(path):
    if path:
        return json.loads(read_private(path))
    data = sys.stdin.buffer.read(8_000_001)
    require(len(data) <= 8_000_000, "INPUT_TOO_LARGE")
    return json.loads(data) if data.strip() else {}


def current_feedback(db, project, context):
    feedback = project.get("last_feedback")
    if (
        not feedback
        or feedback["branch"] != context["branch"]
        or feedback["project"] != context["project"]
    ):
        return None
    # Older snapshots kept last_feedback across new briefs and sketch sets. Each
    # first-round proof includes its parent revision, even for identical drawings.
    proof = project.get("proof")
    if proof and proof["id"] == feedback["proof"]:
        return feedback
    rounds = project["rounds"]
    if not rounds:
        return None
    reviewed = snapshot(db, feedback["revision"])["rounds"]
    if reviewed and all(
        rounds.get(direction) and rounds[direction][0]["proof"] == versions[0]["proof"]
        for direction, versions in reviewed.items()
    ):
        return feedback
    return None


def project_status(db, project, context, include_private=False):
    actions = next_actions(project)
    proof = project["proof"]
    feedback = current_feedback(db, project, context)
    result = dict(
        **context,
        stage=project["stage"],
        proof={key: proof[key] for key in ("id", "revision", "branch")} if proof else None,
        locked=project["locked"],
        chosen=project["chosen"],
        next_actions=actions,
        proposal=project["proposal"],
        build=project["build"],
        legacy=project.get("legacy", {}).get("status"),
        has_feedback=feedback is not None,
    )
    if include_private:
        result.update(
            contract={
                key: value
                for key, value in project["contract"].items()
                if key not in ("prompt", "license", "notices")
            },
            proof=proof,
            decisions=project["decisions"][-2:],
            last_feedback=feedback,
        )
    if project["stage"] == READY and actions == ["package"]:
        result["status_label"] = ATTESTATION_RECORDED
    return result


def proposal_impact(db, project, folder, include_private):
    key = project["proposal"]
    require(key, "NO_PROPOSAL")
    proposal = json.loads(object_get(db, key))
    affected = proposal["affected"]
    result = {
        "proposal": key,
        "weight": proposal["weight"],
        "affected": affected,
        "locked": [glyph for glyph in affected if glyph in project["locked"]]
        if proposal["weight"] == "400"
        else [],
    }
    if include_private:
        result.update(proposal)
    if "html" in proposal:
        result["before_after"] = materialize_proof(db, folder, "impact", proposal["html"], project["contract"])
    return result


def read_command(args):
    with closing(connect(args.folder)) as db, db:
        db.execute("BEGIN")
        ctx = pointer(db, args.branch)
        s = snapshot(db, ctx["head"])
        op = args.op
        if op in ("status", "resume"):
            return project_status(db, s, ctx, args.include_private)
        if op == "recover":
            return recover(db)
        if op == "history":
            return dict(
                **ctx,
                branches=dict(db.execute("SELECT name,head FROM branches")),
                revisions=[
                    {"id": r, "parents": json.loads(p), "event": json.loads(e), "at": t}
                    for r, p, e, t in db.execute(
                        "SELECT id,parents,event,at FROM revisions ORDER BY rowid"
                    )
                ],
            )
        if op == "compare":
            a, b = (snapshot(db, r) for r in (args.first, args.second))
            empty = {"glyphs": {}}
            return {
                "masters": {
                    w: differences(a["masters"].get(w, empty), b["masters"].get(w, empty))
                    for w in a["masters"].keys() | b["masters"].keys()
                },
                "stages": [a["stage"], b["stage"]],
            }
        if op == "impact":
            return proposal_impact(db, s, args.folder, args.include_private)
        if op == "receipt":
            return current_receipt(s)
        if op == "inspect":
            require(s["build"], "PRIVATE_BUILD_REQUIRED")
            build = json.loads(object_get(db, s["build"]))
            build.pop("ufo_files", None)
            return dict(**build, build=s["build"], license_hash=sha(license_bytes(s["contract"])))
        if op == "qa":
            if not s["build"]:
                require(s["masters"], "APPROVE_FIRST")
                from fontstudio.build import compile_family

                _, reports = compile_family(s["masters"], s["contract"])
                return reports
            build = json.loads(object_get(db, s["build"]))
            return json.loads(object_get(db, build["qa"]))
        if op == "view":
            return view_proof(args, db, s)
        if op == "sources":
            return export_sources(db, s, args.folder, ctx["head"])
        if op == "save":
            return save_artifact(args, db, s)
        raise ValueError("UNKNOWN_OPERATION")


def argument_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="op", required=True)
    doctor = commands.add_parser("doctor")
    doctor.add_argument("--check", action="store_true", help="exit with an error when the runtime or interface is unavailable")
    intake = commands.add_parser("intake")
    intake.add_argument("text", nargs="?")
    intake.add_argument("--brief-file", type=Path)
    for op in (
        "new",
        "migrate",
        "resume",
        "status",
        "history",
        "recover",
        "compare",
        "view",
        "impact",
        "inspect",
        "receipt",
        "qa",
        "save",
        "sources",
        *COMMANDS,
    ):
        cmd = commands.add_parser(op)
        cmd.add_argument("folder", type=lambda p: Path(p).absolute())
        cmd.add_argument("--branch", default="main")
        if op in ("resume", "status", "impact"):
            cmd.add_argument(
                "--include-private",
                action="store_true",
                help="include private design and review data in command output",
            )
        if op in (*COMMANDS, "new", "migrate"):
            cmd.add_argument("--input", type=Path, help="owner-only JSON, otherwise read stdin")
        if op in COMMANDS:
            for flag in ("project", "head", "request"):
                cmd.add_argument("--" + flag, required=True)
        if op == "migrate":
            cmd.add_argument("--from-project", required=True, type=Path)
            cmd.add_argument("--consent", required=True, action="store_true")
        if op == "compare":
            cmd.add_argument("first")
            cmd.add_argument("second")
        if op == "view":
            cmd.add_argument("--before-after", action="store_true")
            cmd.add_argument("--revision")
            cmd.add_argument("--direction")
            cmd.add_argument("--round", type=int)
        if op == "save":
            cmd.add_argument("name")
    return parser


def main(argv=None):
    args = argument_parser().parse_args(argv)
    try:
        op = args.op
        if op == "doctor":
            from fontstudio.doctor import diagnose

            result = diagnose()
        elif op == "intake":
            text = (
                read_private(args.brief_file)
                if args.brief_file
                else args.text or (sys.stdin.read(4001) if sys.stdin.isatty()
                                   else sys.stdin.buffer.read(16004).decode("utf-8")[:4001])
            )
            rule = brief_rule(text)
            print(rule)
            return 0 if rule == "draw" else 2
        elif op in ("new", "migrate"):
            c = data_arg(args.input)
            result = (
                migrate(args.from_project, args.folder, c)
                if op == "migrate"
                else start(args.folder, initial(c))
            )
        elif op in COMMANDS:
            ctx = {k: getattr(args, k) for k in ("project", "branch", "head", "request")}
            p = data_arg(args.input)
            if op == "feedback":
                require(p.get("request_id") == ctx["request"], "REQUEST_CONFLICT")
            result = mutate(args.folder, ctx, op, p, partial(handle, op))
            if op == "present":
                # Open the revision just committed, even on an idempotent retry.
                view = argparse.Namespace(
                    op="view",
                    folder=args.folder,
                    branch=args.branch,
                    revision=result["head"],
                    round=None,
                    before_after=False,
                )
                result["primary_review"] = read_command(view)["path"]
        else:
            result = read_command(args)
        if op in ("present", "resume", "status", "review-metadata") and result.get(
            "next_actions"
        ) != ["scope"]:
            interaction = review_interaction(result["stage"])
            if interaction:
                result["interaction"] = interaction
        ready = op != "doctor" or not args.check or (
            result["local_runtime"] and result["interface_font"] == "verified"
        )
        print(json.dumps(dict(ok=ready, **result), ensure_ascii=True, allow_nan=False))
        return 0 if ready else 2
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        IndexError,
        sqlite3.Error,
        RecursionError,
        ImportError,
    ) as exc:
        # Avoid echoing confidential text, absolute user paths or an entire invalid record.
        message = str(exc)
        code = message.split()[0].rstrip(":") if message else ""
        if not code.replace("_", "").isupper() or len(code) > 64:
            code = "INVALID_INPUT"
        print(json.dumps({"ok": False, "code": code}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
