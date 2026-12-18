"""SQLite persistence. Tokens are never written here."""
import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS repositories (
  name TEXT PRIMARY KEY, meta TEXT NOT NULL, source TEXT NOT NULL, synced_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS issues (
  repo TEXT NOT NULL, number INTEGER NOT NULL, data TEXT NOT NULL, PRIMARY KEY (repo, number));
CREATE TABLE IF NOT EXISTS reviews (
  repo TEXT NOT NULL, a INTEGER NOT NULL, b INTEGER NOT NULL, status TEXT NOT NULL, updated_at TEXT NOT NULL,
  PRIMARY KEY (repo, a, b));
CREATE TABLE IF NOT EXISTS overrides (
  repo TEXT NOT NULL, number INTEGER NOT NULL, priority TEXT NOT NULL, updated_at TEXT NOT NULL,
  PRIMARY KEY (repo, number));
CREATE TABLE IF NOT EXISTS analyses (
  repo TEXT NOT NULL, number INTEGER NOT NULL, data TEXT NOT NULL, analysed_at TEXT NOT NULL,
  PRIMARY KEY (repo, number));
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Storage:
    def __init__(self, path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.version = 0  # bumped on every write so analysis caches can be invalidated
        with self._db() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def _db(self):
        with self.lock:
            connection = sqlite3.connect(self.path, timeout=10)
            try:
                with connection:
                    yield connection
            finally:
                connection.close()

    def save_repository(self, meta, issues, source, synced_at=None, *, activate=True):
        name = meta["full_name"]
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO repositories VALUES (?,?,?,?)",
                       (name, json.dumps(meta), source, synced_at or now()))
            db.execute("DELETE FROM issues WHERE repo=?", (name,))
            db.execute("DELETE FROM analyses WHERE repo=?", (name,))
            db.executemany("INSERT OR REPLACE INTO issues VALUES (?,?,?)",
                           [(name, i["number"], json.dumps(i)) for i in issues])
        self.version += 1
        if activate:
            self.set_setting("active_repository", name)

    def get_repository(self, name=None):
        name = name or self.get_setting("active_repository")
        if not name:
            return None
        with self._db() as db:
            row = db.execute("SELECT meta, source, synced_at, name FROM repositories WHERE lower(name)=lower(?)",
                             (name,)).fetchone()
        return {**json.loads(row[0]), "source": row[1], "synced_at": row[2], "full_name": row[3]} if row else None

    def get_issues(self, repo):
        with self._db() as db:
            rows = db.execute("SELECT data FROM issues WHERE repo=? ORDER BY number DESC", (repo,)).fetchall()
        return [json.loads(r[0]) for r in rows]

    def set_review(self, repo, a, b, status):
        a, b = sorted((a, b))
        with self._db() as db:
            if status == "unreviewed":
                db.execute("DELETE FROM reviews WHERE repo=? AND a=? AND b=?", (repo, a, b))
            else:
                db.execute("INSERT OR REPLACE INTO reviews VALUES (?,?,?,?,?)", (repo, a, b, status, now()))
        self.version += 1

    def get_reviews(self, repo):
        with self._db() as db:
            return {(a, b): s for a, b, s in db.execute("SELECT a,b,status FROM reviews WHERE repo=?", (repo,))}

    def set_override(self, repo, number, priority):
        with self._db() as db:
            if priority is None:
                db.execute("DELETE FROM overrides WHERE repo=? AND number=?", (repo, number))
            else:
                db.execute("INSERT OR REPLACE INTO overrides VALUES (?,?,?,?)", (repo, number, priority, now()))
        self.version += 1

    def get_overrides(self, repo):
        with self._db() as db:
            return dict(db.execute("SELECT number, priority FROM overrides WHERE repo=?", (repo,)).fetchall())

    def save_analyses(self, repo, rows):
        stamp = now()
        with self._db() as db:
            db.executemany("INSERT OR REPLACE INTO analyses VALUES (?,?,?,?)", [
                (repo, r["number"], json.dumps({"category": r["category"], "priority": r["priority"]["level"],
                                                "method": r["classification"]["method"]}), stamp) for r in rows])

    def get_setting(self, key, default=None):
        with self._db() as db:
            row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set_setting(self, key, value):
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, json.dumps(value)))

    def clear(self):
        with self._db() as db:
            for table in ("repositories", "issues", "reviews", "overrides", "analyses", "settings"):
                db.execute(f"DELETE FROM {table}")
        self.version += 1
