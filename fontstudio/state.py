"""Private transactional revision store. SQLite commits blobs, events and the branch head together."""

import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from .checks import encode, require, sha
from .private_io import private_directory, unlinked, windows_private

SCHEMA = """
CREATE TABLE project(id TEXT PRIMARY KEY, version INTEGER NOT NULL);
CREATE TABLE objects(id TEXT PRIMARY KEY, data BLOB NOT NULL);
CREATE TABLE revisions(id TEXT PRIMARY KEY, snapshot TEXT NOT NULL REFERENCES objects,
  parents TEXT NOT NULL, event TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE branches(name TEXT PRIMARY KEY, head TEXT NOT NULL REFERENCES revisions);
CREATE TABLE builds(key TEXT PRIMARY KEY, artifact TEXT NOT NULL REFERENCES objects);
CREATE TABLE requests(id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, result TEXT NOT NULL);
"""
TOKEN = re.compile(r"[a-zA-Z0-9_-]{1,80}")
DB = "state.sqlite3"


def token(value):
    require(isinstance(value, str) and TOKEN.fullmatch(value), "INVALID_IDENTIFIER")
    return value


def object_put(db, data):
    key = sha(data)
    db.execute("INSERT OR IGNORE INTO objects VALUES (?,?)", (key, data))
    return key


def object_get(db, key):
    row = db.execute("SELECT data FROM objects WHERE id=?", (key,)).fetchone()
    require(row and sha(row[0]) == key, "OBJECT_INTEGRITY")
    return row[0]


def snapshot(db, revision):
    row = db.execute("SELECT snapshot FROM revisions WHERE id=?", (revision,)).fetchone()
    require(row, "UNKNOWN_REVISION")
    data = json.loads(object_get(db, row[0]))
    if data.pop("drawing_store", None) == 1:
        for group in ("directions", "masters"):
            data[group] = {k: json.loads(object_get(db, v)) for k, v in data[group].items()}
    return data


def record(db, state, parents, event):
    packed = dict(state, drawing_store=1)
    for group in ("directions", "masters"):
        packed[group] = {k: object_put(db, encode(v)) for k, v in state[group].items()}
    sid = object_put(db, encode(packed))
    key = sha(encode([sid, parents, event]))
    db.execute(
        "INSERT INTO revisions VALUES (?,?,?,?,?)",
        (
            key,
            sid,
            json.dumps(parents),
            json.dumps(event, ensure_ascii=False),
            datetime.now(timezone.utc).isoformat(),
        ),
    )
    return key


def start(root, state, legacy_files=None):
    root = Path(root).absolute()
    require(not any(p.is_symlink() for p in (root, *root.parents)), "LINKED_PROJECT")
    unlinked(root)
    require(
        not any((p / ".git").exists() for p in (root, *root.parents)),
        "USE_PRIVATE_DIRECTORY_OUTSIDE_GIT",
    )
    root.parent.mkdir(parents=True, exist_ok=True)
    if root.exists():
        private_directory(root)
        require(not any(root.iterdir()), "PROJECT_EXISTS: use resume or choose a new directory")
    else:
        root.mkdir(mode=0o700)
        windows_private(root, initialize=True)
    private_directory(root)
    with TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp) / DB
        fd = os.open(stage, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
        os.close(fd)
        windows_private(stage, initialize=True)
        with closing(sqlite3.connect(stage)) as db, db:
            db.executescript(SCHEMA)
            pid = uuid4().hex
            db.execute("INSERT INTO project VALUES (?,1)", (pid,))
            if legacy_files is not None:
                state["legacy"]["files"] = {
                    name: object_put(db, data) for name, data in legacy_files.items()
                }
            head = record(db, state, [], {"kind": "new"})
            db.execute("INSERT INTO branches VALUES ('main',?)", (head,))
        os.link(stage, root / DB)  # publish complete DB exclusively
    return {"project": pid, "branch": "main", "head": head}


def connect(root):
    private_directory(root)
    require(
        not any(
            (root / name).is_symlink() for name in (DB, DB + "-journal", DB + "-wal", DB + "-shm")
        ),
        "LINKED_DATABASE",
    )
    path = root / DB
    require(path.is_file(), "LEGACY_OR_UNKNOWN_PROJECT: use migrate with the original intact")
    windows_private(path)
    info = path.stat()
    require(
        info.st_nlink == 1
        and (os.name != "posix" or (info.st_uid == os.getuid() and not info.st_mode & 0o077)),
        "DATABASE_PERMISSIONS",
    )
    require(
        not any(os.path.lexists(root / name) for name in ("comparison.json", "study.json")),
        "EXTERNAL_DATA",
    )
    db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=10)
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA foreign_keys=ON")
    return db


def pointer(db, branch):
    row = db.execute("SELECT head FROM branches WHERE name=?", (token(branch),)).fetchone()
    require(row, "UNKNOWN_BRANCH")
    project, version = db.execute("SELECT id,version FROM project").fetchone()
    require(version == 1, "UNSUPPORTED_SCHEMA")
    return {"project": project, "head": row[0], "branch": branch}


def mutate(root, context, operation, payload, handler):
    project, branch, expected, request = (
        context[k] for k in ("project", "branch", "head", "request")
    )
    token(request)
    fingerprint = sha(encode([context, operation, payload]))
    with closing(connect(root)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        current = pointer(db, branch)
        require(project == current["project"], "WRONG_PROJECT")
        prior = db.execute(
            "SELECT fingerprint,result FROM requests WHERE id=?", (request,)
        ).fetchone()
        if prior:
            require(prior[0] == fingerprint, "REQUEST_CONFLICT")
            return json.loads(prior[1])
        require(expected == current["head"], "STALE_HEAD")
        data = snapshot(db, expected)
        extra, other_parents = handler(db, data, current, payload)
        destination = token(payload["name"]) if operation == "branch" else branch
        event = {
            "kind": operation,
            "request": request,
            "on": branch,
            "payload": object_put(db, encode(payload)),
        }
        parents_for_commit = (
            other_parents if operation == "branch" and other_parents else [expected, *other_parents]
        )
        revision = record(db, data, parents_for_commit, event)
        if destination != branch:
            db.execute("INSERT INTO branches VALUES (?,?)", (destination, revision))
        else:
            require(operation != "branch", "BRANCH_EXISTS")
            db.execute(
                "UPDATE branches SET head=? WHERE name=? AND head=?", (revision, branch, expected)
            )
        result = dict(
            project=project, branch=destination, head=revision, stage=data["stage"], **extra
        )
        db.execute(
            "INSERT INTO requests VALUES (?,?,?)", (request, fingerprint, json.dumps(result))
        )
        return result


def parents(db, revision):
    row = db.execute("SELECT parents FROM revisions WHERE id=?", (revision,)).fetchone()
    require(row, "UNKNOWN_REVISION")
    return json.loads(row[0])


def ancestors(db, head):
    pending, seen = [head], {}
    for rev in pending:
        if rev not in seen:
            seen[rev] = len(seen)
            pending.extend(parents(db, rev))
    return seen


def recover(db):
    require(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "DATABASE_INTEGRITY")
    for (key,) in db.execute("SELECT id FROM objects"):
        object_get(db, key)
    for key, sid, lineage, event in db.execute("SELECT id,snapshot,parents,event FROM revisions"):
        require(
            key == sha(encode([sid, json.loads(lineage), json.loads(event)])), "REVISION_INTEGRITY"
        )
        for parent in json.loads(lineage):
            parents(db, parent)
    require(not db.execute("PRAGMA foreign_key_check").fetchall(), "BROKEN_REFERENCE")
    return {"integrity": "ok"}
