"""Content-addressed, offline checks on delivery bytes. Each required tool has its own row."""
import base64
from collections import Counter
from importlib import metadata
from io import BytesIO
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from .checks import encode, require, sha
from .drawing import PROOF_CONTROLS, coverage, exact
from .stages import HANDOFF, PRIVATE, READY, check_stage
from .state import object_get, object_put

TOOLS = ("ots", "freetype", "fontbakery", "webfont")
REPORT_VERSION = 3
STYLE_CHECKS = ("opentype/fsselection", "opentype/italic_angle", "opentype/mac_style", "name/italic_names")
STYLE_LINK_CHECK = "opentype/family/bold_italic_unique_for_nameid1"


def run_cli(command, directory, payload=None):
    process = subprocess.run(command, cwd=directory, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, input=payload, timeout=120, check=False)
    return dict(status="pass" if process.returncode == 0 else "fail", exit_code=process.returncode,
                detail=(process.stdout + process.stderr)[-4000:].decode("utf-8", "replace")), process.stdout


def validator_bytes(raw, web):
    if not web:
        return raw
    from fontTools.ttLib.woff2 import decompress
    stream = BytesIO()
    decompress(BytesIO(raw), stream)
    return stream.getvalue()


def bakery(path, source, original):
    version = metadata.version("fontbakery")
    with TemporaryDirectory(dir=path.parent) as folder:
        directory = Path(folder)
        # SFNT suffix and original basename are meaningful to some check conditions.
        target = directory / (path.stem + (".otf" if source[:4] == b"OTTO" else ".ttf"))
        target.write_bytes(source)
        output = directory / "checks.json"
        run, _ = run_cli([sys.executable, "-m", "fontbakery", "check-universal", "--skip-network",
                          "--no-progress", "--no-colors", "--succinct", "--json", str(output),
                          target.name], directory)
        if not output.is_file():
            return dict(run, status="fail", detail="Incomplete FontBakery report: " + run["detail"])
        data = json.loads(output.read_bytes())
    checks, findings = [], []
    for section in data["sections"]:
        for item in section["checks"]:
            code = item["key"][1].removeprefix("<FontBakeryCheck:").removesuffix(">")
            native = item["result"]
            logs = [{"code": log["message"]["code"], "message": log["message"]["message"],
                     "level": log["status"]} for log in item["logs"]]
            status = {"PASS": "pass", "INFO": "pass", "WARN": "pass", "SKIP": "not_applicable",
                      "FAIL": "fail", "ERROR": "fail", "FATAL": "fail"}.get(native, "not_run")
            missing_style_context = (code in (*STYLE_CHECKS, STYLE_LINK_CHECK)
                                     and any(log["code"] == "unfulfilled-conditions" for log in logs))
            if native == "SKIP" and (code == "opentype/vendor_id" or missing_style_context
                                     or any("network" in log["message"].lower() for log in logs)):
                status = "not_run"
            checks.append(dict(check_id=code, status=status, level=native,
                               reasons=logs if native not in ("PASS", "INFO") else []))
            if native in ("WARN", "FAIL", "ERROR", "FATAL"):
                findings.append(dict(check_id=code, severity=native, file=path.name, artifact_hash=original,
                                     evidence=logs, proof_ref=f"{path.name}#fontbakery/{code}",
                                     remediation=item["description"]))
    finished = checks and not data["result"].get("(not finished)") and all(
        row["level"] in {"PASS", "INFO", "WARN", "SKIP", "FAIL", "ERROR", "FATAL"} for row in checks)
    return dict(status="pass" if finished and run["status"] == "pass" and
                all(c["status"] != "fail" for c in checks) else "fail",
                exit_code=run["exit_code"], version=version, profile="universal-offline",
                checks=checks, diagnostics=findings)


def webfont(raw, path, sizes, words, companion):
    from fontTools.ttLib import TTFont
    if companion is None:
        return dict(status="not_run", detail="Matched delivery TTF required")
    with TTFont(BytesIO(raw)) as font:
        cmap = font.getBestCmap() or {}
        require(words and all(set(w) - PROOF_CONTROLS <= {chr(cp) for cp in cmap} for w in words),
                "WEBFONT_MISSING_COVERAGE")
        weights = {font["OS/2"].usWeightClass}
        if "fvar" in font:
            axis = next(a for a in font["fvar"].axes if a.axisTag == "wght")
            weights.update([axis.minValue, axis.defaultValue, axis.maxValue,
                            (axis.minValue + axis.maxValue) / 2])
            weights.update(i.coordinates["wght"] for i in font["fvar"].instances)
    payload = dict(fonts=[base64.b64encode(b).decode("ascii") for b in (raw, companion)],
                   words=words, sizes=sizes, weights=sorted(weights))
    info, stdout = run_cli(["node", str(Path(__file__).with_name("webformat.cjs"))],
                           path.parent, encode(payload))
    if info["status"] == "fail":
        return info
    result = json.loads(stdout)
    require(result["status"] in ("pass", "fail", "unavailable"), "INVALID_BROWSER_REPORT")
    return result


def check_file(tool, raw, path, sizes, chars, *, words=None, companion=None):
    from fontTools.ttLib import TTLibError
    original = sha(raw)
    web = path.suffix.lower() == ".woff2"
    identity = dict(artifact_hash=original, validator_input_hash=original, container="original")
    try:
        if tool == "webfont" and not web:
            return dict(identity, status="not_applicable", detail="SFNT delivery")
        require(path.read_bytes() == raw, "FILE_CHANGED")
        if tool == "ots":
            executable = shutil.which("ots-sanitize")
            if not executable:
                import ots
                executable = ots.OTS_SANITIZE
            result, _ = run_cli([executable, path.name, "sanitized.sfnt"], path.parent)
        elif tool == "webfont":
            result = webfont(raw, path, sizes, words, companion)
        elif tool in ("fontbakery", "freetype"):
            source = validator_bytes(raw, web)
            identity.update(validator_input_hash=sha(source),
                            container="decoded SFNT" if web else "original")
            if tool == "fontbakery":
                result = bakery(path, source, original)
            else:
                import freetype
                face = freetype.Face.from_bytes(source)
                probes = 0
                for size in sizes:
                    face.set_pixel_sizes(0, size)
                    for char in sorted(chars):
                        index = face.get_char_index(ord(char))
                        require(index, f"Missing cmap U+{ord(char):04X}")
                        face.load_glyph(index, freetype.FT_LOAD_RENDER)
                        probes += 1
                result = dict(status="pass", sizes=sizes, probes=probes, version=list(freetype.version()))
        else:
            raise ValueError("UNKNOWN_VALIDATOR")
        return dict(identity, **result)
    except (ImportError, metadata.PackageNotFoundError, FileNotFoundError) as error:
        return dict(identity, status="unavailable", detail=str(error)[:500])
    except (OSError, RuntimeError, ValueError, TTLibError, subprocess.TimeoutExpired, KeyError, TypeError) as error:
        return dict(identity, status="fail", detail=str(error)[:500])
    except Exception as error:
        # Native rasterizer, Brotli and browser bindings define their own exception classes.
        return dict(identity, status="fail", detail=f"{type(error).__name__}: {error}"[:500])


def family_styles(files):
    """Exercise filename-conditioned style checks on hash-identical sibling exports.

    FontBakery infers RIBBI from a file's spelling. The original-name universal
    run remains intact; this second run derives a temporary alias from name ID 2.
    """
    from fontTools.ttLib import TTFont
    manifest = {name: sha(raw) for name, raw in files.items()}
    groups = {}
    try:
        version = metadata.version("fontbakery")
        for suffix in sorted({Path(n).suffix for n in files}):
            members = {n: b for n, b in files.items() if Path(n).suffix == suffix}
            with TemporaryDirectory() as folder:
                root = Path(folder)
                aliases = {}
                for index, (name, raw) in enumerate(sorted(members.items())):
                    data = validator_bytes(raw, suffix == ".woff2")
                    with TTFont(BytesIO(data)) as font:
                        style = font["name"].getDebugName(2)
                    require(style in ("Regular", "Bold", "Italic", "Bold Italic"), "UNVERIFIED_STYLE_LINK")
                    alias = f"Member{index}-{style.replace(' ', '')}" + (".otf" if data[:4] == b"OTTO" else ".ttf")
                    aliases[alias] = dict(original=name, validator_input_hash=sha(data), style=style)
                    (root / alias).write_bytes(data)
                selected = [flag for check in (*STYLE_CHECKS, STYLE_LINK_CHECK) for flag in ("-c", check)]
                run, _ = run_cli([sys.executable, "-m", "fontbakery", "check-universal", "--skip-network",
                                  "--no-progress", "--no-colors", "--succinct", "--json", "style.json",
                                  *selected, *aliases], root)
                if not (root / "style.json").is_file():
                    return dict(status="fail", files=manifest, detail=run["detail"])
                report = json.loads((root / "style.json").read_bytes())
            rows = []
            for section in report["sections"]:
                for item in section["checks"]:
                    code = item["key"][1].removeprefix("<FontBakeryCheck:").removesuffix(">")
                    alias = Path(item.get("filename") or "").name
                    rows.append(dict(check_id=code, file=aliases.get(alias, {}).get("original"),
                                     level=item["result"], reasons=[log["message"] for log in item["logs"]
                                     if log["status"] in ("SKIP", "WARN", "FAIL", "ERROR", "FATAL")]))
            ran = {(r["file"], r["check_id"]) for r in rows if r["level"] in ("PASS", "WARN", "INFO")}
            for entry in aliases.values():
                if "Italic" not in entry["style"]:
                    for row in rows:
                        if (row["file"] == entry["original"] and row["check_id"] == "name/italic_names" and
                            row["level"] == "SKIP" and any(msg["message"] == "Font is not Italic."
                                                         for msg in row["reasons"])):
                            row["applicability"] = "not_applicable_upright"
                            ran.add((row["file"], row["check_id"]))
            complete = all((n, c) in ran for n in members for c in STYLE_CHECKS) and any(
                r["check_id"] == STYLE_LINK_CHECK and r["level"] == "PASS" for r in rows)
            groups[suffix] = dict(aliases=aliases, checks=rows, status="pass" if complete and
                                  run["status"] == "pass" else "fail")
        return dict(status="pass" if groups and all(g["status"] == "pass" for g in groups.values()) else "fail",
                    files=manifest, version=version, groups=groups)
    except (ImportError, metadata.PackageNotFoundError, FileNotFoundError) as error:
        return dict(status="unavailable", files=manifest, detail=str(error)[:500])
    except Exception as error:
        return dict(status="fail", files=manifest, detail=f"{type(error).__name__}: {error}"[:500])


def satisfactory(tool, name, entry, artifact):
    expected = "not_applicable" if tool == "webfont" and not name.endswith(".woff2") else "pass"
    return entry.get("status") == expected and entry.get("artifact_hash") == artifact


def check_build(db, project, context, payload):
    exact(payload, ("build", "tools"))
    check_stage(project, PRIVATE, HANDOFF, READY)
    require(payload["build"] == project["build"], "STALE_BUILD")
    selected = payload["tools"]
    require(isinstance(selected, list) and all(isinstance(t, str) for t in selected)
            and 0 < len(set(selected)) == len(selected) and set(selected) <= set(TOOLS),
            "INVALID_TOOL_SELECTION")
    files = json.loads(object_get(db, project["build"]))["files"]
    previous = project.get("compatibility")
    report = json.loads(object_get(db, previous)) if previous else {}
    if report.get("build") != project["build"] or report.get("version") != REPORT_VERSION:
        report = dict(version=REPORT_VERSION, build=project["build"], tools={
            tool: {n: dict(status="not_run", artifact_hash=h) for n, h in files.items()} for tool in TOOLS})
    folder = Path(db.execute("PRAGMA database_list").fetchone()[2]).parent
    with TemporaryDirectory(dir=folder) as directory:
        for name, key in files.items():
            target = Path(directory) / name
            require(target.parent == Path(directory), "INVALID_ARTIFACT_NAME")
            raw = object_get(db, key)
            target.write_bytes(raw)
            peer = files.get(target.stem + ".ttf") if target.suffix == ".woff2" else None
            for tool in selected:
                row = check_file(tool, raw, target, project["contract"]["sizes"], coverage(project["contract"]),
                                 words=project["contract"]["words"], companion=object_get(db, peer) if peer else None)
                report["tools"][tool][name] = dict(row, artifact_hash=sha(raw))
    if "fontbakery" in selected:
        report["family_styles"] = family_styles({name: object_get(db, key) for name, key in files.items()})
    else:
        report.setdefault("family_styles", dict(status="not_run", files=files))
    project["compatibility"] = object_put(db, encode(report))
    if project["stage"] in (HANDOFF, READY) and previous != project["compatibility"]:
        project.pop("receipt", None)
        project.update(stage=PRIVATE, metadata=None, attestation=None)
    return {"report": project["compatibility"], "family_styles": report["family_styles"]["status"], "counts": {
        t: dict(Counter(e["status"] for e in rows.values())) for t, rows in report["tools"].items()},
            "status": {t: all(satisfactory(t, n, e, files[n]) for n,e in rows.items())
                       for t, rows in report["tools"].items()}}, []


def verify_professional(db, project, resolution=None):
    if project["contract"]["route"] != "Professional":
        return
    require(project.get("compatibility"), "RUN_COMPATIBILITY")
    report = json.loads(object_get(db, project["compatibility"]))
    require(report.get("build") == project["build"], "STALE_COMPATIBILITY")
    require(report.get("version") == REPORT_VERSION, "COMPATIBILITY_REQUIRED_RERUN_LEGACY_REPORT")
    files = json.loads(object_get(db, project["build"]))["files"]
    require(files, "EMPTY_BUILD")
    family = report.get("family_styles", {})
    require(family.get("status") == "pass" and family.get("files") == files, "COMPATIBILITY_REQUIRED family_styles")
    for tool in TOOLS:
        entries = report["tools"].get(tool, {})
        require(entries.keys() == files.keys() and all(
            satisfactory(tool, name, e, files[name]) for name, e in entries.items()),
            "COMPATIBILITY_REQUIRED " + tool)
