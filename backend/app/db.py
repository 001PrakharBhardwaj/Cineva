"""SQLite storage for projects and every version of their edit plans."""
import json
import sqlite3
from contextlib import contextmanager

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(
  id TEXT PRIMARY KEY, name TEXT NOT NULL, source TEXT NOT NULL, options TEXT NOT NULL,
  created TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  status TEXT NOT NULL DEFAULT 'working', stage TEXT NOT NULL DEFAULT 'Waiting to start',
  progress REAL NOT NULL DEFAULT 0, error TEXT, media TEXT, timings TEXT, rendered INTEGER);
CREATE TABLE IF NOT EXISTS plans(
  project TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  number INTEGER NOT NULL, plan TEXT NOT NULL,
  created TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  PRIMARY KEY(project, number));
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""
JSON_FIELDS = ("options", "media", "timings", "files", "reply")


@contextmanager
def connect():
    con = sqlite3.connect(config.DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        with con:
            yield con
    finally:
        con.close()


def init() -> None:
    config.PROJECTS.mkdir(parents=True, exist_ok=True)
    with connect() as c:
        c.executescript(SCHEMA)
        if "files" not in [r[1] for r in c.execute("PRAGMA table_info(projects)")]:
            # Phase 2: a project can hold several files. Older projects have one, in "source".
            c.execute("ALTER TABLE projects ADD COLUMN files TEXT")
        columns = [r[1] for r in c.execute("PRAGMA table_info(projects)")]
        if "reply" not in columns:
            # Phase 5: the editor's answer to the last change request.
            c.execute("ALTER TABLE projects ADD COLUMN reply TEXT")
        if "originals_deleted" not in columns:
            # Phase 6: the user deleted the uploaded files and kept only the finished video.
            c.execute("ALTER TABLE projects ADD COLUMN originals_deleted INTEGER NOT NULL DEFAULT 0")
        if "label" not in [r[1] for r in c.execute("PRAGMA table_info(plans)")]:
            # Phase 6: what each version changed, for the history list.
            c.execute("ALTER TABLE plans ADD COLUMN label TEXT")
        c.execute("UPDATE projects SET status='failed', error='The app was closed before this finished.' "
                  "WHERE status='working'")


def _row(r):
    d = dict(r)
    for k in JSON_FIELDS:
        d[k] = json.loads(d[k]) if d[k] else None
    m = d["media"] or {}
    # Seconds of footage, for the page: one video, or every video in a montage.
    d["footage"] = m.get("duration") if "duration" in m else sum(
        x["duration"] for x in m.values() if x.get("kind", "video") == "video") if m else None
    return d


def add_project(id: str, name: str, source: str, options: str, files: str | None = None) -> None:
    with connect() as c:
        c.execute("INSERT INTO projects(id,name,source,options,files) VALUES(?,?,?,?,?)",
                  (id, name, source, options, files))


def update(id: str, **fields) -> None:
    sets = ",".join(f"{k}=?" for k in fields)
    with connect() as c:
        c.execute(f"UPDATE projects SET {sets} WHERE id=?", (*fields.values(), id))


def claim(id: str) -> bool:
    """Mark a project busy. False when it already is, so two jobs never overlap."""
    with connect() as c:
        return c.execute("UPDATE projects SET status='working',stage='Waiting to start',progress=0,error=NULL "
                         "WHERE id=? AND status!='working'", (id,)).rowcount == 1


def project(id: str):
    with connect() as c:
        r = c.execute("SELECT * FROM projects WHERE id=?", (id,)).fetchone()
    return _row(r) if r else None


def projects():
    with connect() as c:
        return [_row(r) for r in c.execute("SELECT * FROM projects ORDER BY created DESC, rowid DESC")]


def delete(id: str) -> None:
    with connect() as c:
        c.execute("DELETE FROM projects WHERE id=?", (id,))


def save_plan(id: str, plan: str, label: str | None = None) -> int:
    with connect() as c:
        return c.execute("INSERT INTO plans(project,number,plan,label) SELECT ?,COALESCE(MAX(number),0)+1,?,? FROM plans "
                         "WHERE project=? RETURNING number", (id, plan, (label or "")[:160] or None, id)).fetchone()[0]


def drop_plans_after(id: str, number: int | None) -> None:
    """Forget versions newer than the one last made into a video: their making was stopped."""
    with connect() as c:
        c.execute("DELETE FROM plans WHERE project=? AND number>?", (id, number or 0))


def setting(key: str, default: str | None = None) -> str | None:
    with connect() as c:
        r = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r[0] if r else default


def set_setting(key: str, value: str) -> None:
    with connect() as c:
        c.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (key, value))


def plan(id: str, number: int | None = None):
    with connect() as c:
        r = c.execute("SELECT number, plan FROM plans WHERE project=? AND (? IS NULL OR number=?) "
                      "ORDER BY number DESC LIMIT 1", (id, number, number)).fetchone()
    return {"number": r["number"], "plan": json.loads(r["plan"])} if r else None


def plan_history(id: str):
    with connect() as c:
        return [dict(r) for r in c.execute("SELECT number, created, label FROM plans WHERE project=? ORDER BY number DESC",
                                           (id,))]
