"""SQLite persistence: connection handling, schema, and migrations.

The whole application state lives in a single SQLite file, which keeps the
workbench trivial to run, back up, and inspect.  Schema changes are applied
through the ordered ``MIGRATIONS`` list; the current version is tracked in
the ``schema_version`` table so an existing database is upgraded in place
instead of being recreated.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

DEFAULT_DB_PATH = os.environ.get("WORKBENCH_DB", "workbench.db")

# Each migration is (version, sql).  Migrations must only ever be appended;
# never edit a released one, or existing databases will diverge.
MIGRATIONS: list[tuple[int, str]] = [
    (
        1,
        """
        CREATE TABLE IF NOT EXISTS projects (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            created_at  TEXT NOT NULL,
            updated_at  TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS criteria (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            name        TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            sort_order  INTEGER NOT NULL DEFAULT 0,
            created_at  TEXT NOT NULL,
            UNIQUE (project_id, name)
        );

        CREATE TABLE IF NOT EXISTS items (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            prompt      TEXT NOT NULL,
            output_a    TEXT NOT NULL,
            output_b    TEXT,
            source      TEXT,
            external_id TEXT,
            created_at  TEXT NOT NULL,
            updated_at  TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS evaluations (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            item_id    INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
            evaluator  TEXT NOT NULL,
            preference TEXT CHECK (preference IN ('A', 'B', 'tie')),
            notes      TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (item_id, evaluator)
        );

        CREATE TABLE IF NOT EXISTS scores (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            evaluation_id INTEGER NOT NULL REFERENCES evaluations(id) ON DELETE CASCADE,
            criterion_id  INTEGER NOT NULL REFERENCES criteria(id) ON DELETE CASCADE,
            score         INTEGER NOT NULL CHECK (score BETWEEN 1 AND 5),
            UNIQUE (evaluation_id, criterion_id)
        );

        CREATE INDEX IF NOT EXISTS idx_criteria_project ON criteria(project_id);
        CREATE INDEX IF NOT EXISTS idx_items_project ON items(project_id);
        CREATE INDEX IF NOT EXISTS idx_evaluations_item ON evaluations(item_id);
        CREATE INDEX IF NOT EXISTS idx_scores_evaluation ON scores(evaluation_id);
        CREATE INDEX IF NOT EXISTS idx_scores_criterion ON scores(criterion_id);
        """,
    ),
]

SCHEMA_VERSION = MIGRATIONS[-1][0]


def utcnow() -> str:
    """Current UTC time as an ISO-8601 string (stored verbatim in the DB)."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    """Thin wrapper around a SQLite database file.

    A fresh connection is opened per operation.  That is slightly less
    efficient than pooling, but it makes the threaded HTTP server safe
    without any locking gymnastics, and SQLite handles this workload easily.
    Writes are serialised with a lock so concurrent requests cannot hit
    ``database is locked`` under normal use.
    """

    def __init__(self, path: str | Path = DEFAULT_DB_PATH):
        self.path = str(path)
        self._write_lock = threading.Lock()
        if self.path != ":memory:":
            parent = Path(self.path).expanduser().parent
            if str(parent):
                parent.mkdir(parents=True, exist_ok=True)
        self.initialise()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        if self.path != ":memory:":
            conn.execute("PRAGMA journal_mode = WAL")
        return conn

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        """Yield a connection inside a transaction, committing on success."""
        with self._write_lock:
            conn = self.connect()
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def initialise(self) -> None:
        """Create the schema if needed and apply pending migrations."""
        with self._write_lock:
            conn = self.connect()
            try:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS schema_version ("
                    "  version INTEGER NOT NULL"
                    ")"
                )
                row = conn.execute("SELECT version FROM schema_version").fetchone()
                current = row["version"] if row else 0
                for version, sql in MIGRATIONS:
                    if version > current:
                        conn.executescript(sql)
                        current = version
                conn.execute("DELETE FROM schema_version")
                conn.execute(
                    "INSERT INTO schema_version (version) VALUES (?)", (current,)
                )
                conn.commit()
            finally:
                conn.close()

    def schema_version(self) -> int:
        with self.read() as conn:
            row = conn.execute("SELECT version FROM schema_version").fetchone()
            return int(row["version"]) if row else 0
