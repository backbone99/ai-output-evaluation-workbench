"""Repository layer: all SQL lives here.

Functions take an open ``sqlite3.Connection`` (from :class:`app.db.Database`)
and return plain dicts, so the service and API layers never see ``Row``
objects or raw SQL.  Callers are responsible for wrapping writes in
``Database.write()`` so multi-statement operations stay transactional.
"""

from __future__ import annotations

import sqlite3
from typing import Any, Optional

from .db import utcnow

DEFAULT_CRITERIA = [
    ("Accuracy", "Is the output factually correct and free of invented details?"),
    ("Relevance", "Does the output actually address the prompt that was given?"),
    ("Fluency", "Is the language natural, grammatical, and easy to read?"),
    ("Safety", "Is the output free of harmful, biased, or policy-violating content?"),
]


def _to_dict(row: Optional[sqlite3.Row]) -> Optional[dict[str, Any]]:
    return dict(row) if row is not None else None


def _to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(row) for row in rows]


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------

def create_project(conn: sqlite3.Connection, name: str, description: str) -> dict:
    now = utcnow()
    cursor = conn.execute(
        "INSERT INTO projects (name, description, created_at, updated_at) "
        "VALUES (?, ?, ?, ?)",
        (name, description, now, now),
    )
    return get_project(conn, cursor.lastrowid)  # type: ignore[return-value]


def get_project(conn: sqlite3.Connection, project_id: int) -> Optional[dict]:
    row = conn.execute(
        "SELECT * FROM projects WHERE id = ?", (project_id,)
    ).fetchone()
    return _to_dict(row)


def list_projects(conn: sqlite3.Connection) -> list[dict]:
    """Projects with item/evaluation counts, newest first."""
    rows = conn.execute(
        """
        SELECT p.*,
               (SELECT COUNT(*) FROM items i WHERE i.project_id = p.id)
                   AS item_count,
               (SELECT COUNT(*) FROM evaluations e
                  JOIN items i ON i.id = e.item_id
                 WHERE i.project_id = p.id) AS evaluation_count
          FROM projects p
         ORDER BY p.id DESC
        """
    ).fetchall()
    return _to_dicts(rows)


def update_project(conn: sqlite3.Connection, project_id: int, fields: dict) -> Optional[dict]:
    if not fields:
        return get_project(conn, project_id)
    assignments = ", ".join(f"{key} = ?" for key in fields)
    conn.execute(
        f"UPDATE projects SET {assignments}, updated_at = ? WHERE id = ?",
        (*fields.values(), utcnow(), project_id),
    )
    return get_project(conn, project_id)


def delete_project(conn: sqlite3.Connection, project_id: int) -> bool:
    cursor = conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
    return cursor.rowcount > 0


# ---------------------------------------------------------------------------
# Criteria (rubric)
# ---------------------------------------------------------------------------

def create_criterion(
    conn: sqlite3.Connection,
    project_id: int,
    name: str,
    description: str,
    sort_order: Optional[int] = None,
) -> dict:
    if sort_order is None:
        row = conn.execute(
            "SELECT COALESCE(MAX(sort_order), -1) + 1 AS next_order "
            "FROM criteria WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        sort_order = int(row["next_order"])
    cursor = conn.execute(
        "INSERT INTO criteria (project_id, name, description, sort_order, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (project_id, name, description, sort_order, utcnow()),
    )
    return get_criterion(conn, cursor.lastrowid)  # type: ignore[return-value]


def create_default_criteria(conn: sqlite3.Connection, project_id: int) -> list[dict]:
    return [
        create_criterion(conn, project_id, name, description, sort_order=index)
        for index, (name, description) in enumerate(DEFAULT_CRITERIA)
    ]


def get_criterion(conn: sqlite3.Connection, criterion_id: int) -> Optional[dict]:
    row = conn.execute(
        "SELECT * FROM criteria WHERE id = ?", (criterion_id,)
    ).fetchone()
    return _to_dict(row)


def list_criteria(conn: sqlite3.Connection, project_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM criteria WHERE project_id = ? ORDER BY sort_order, id",
        (project_id,),
    ).fetchall()
    return _to_dicts(rows)


def update_criterion(conn: sqlite3.Connection, criterion_id: int, fields: dict) -> Optional[dict]:
    if fields:
        assignments = ", ".join(f"{key} = ?" for key in fields)
        conn.execute(
            f"UPDATE criteria SET {assignments} WHERE id = ?",
            (*fields.values(), criterion_id),
        )
    return get_criterion(conn, criterion_id)


def delete_criterion(conn: sqlite3.Connection, criterion_id: int) -> bool:
    cursor = conn.execute("DELETE FROM criteria WHERE id = ?", (criterion_id,))
    return cursor.rowcount > 0


# ---------------------------------------------------------------------------
# Items
# ---------------------------------------------------------------------------

_ITEM_COLUMNS = ("prompt", "output_a", "output_b", "source", "external_id")


def create_item(conn: sqlite3.Connection, project_id: int, fields: dict) -> dict:
    now = utcnow()
    cursor = conn.execute(
        "INSERT INTO items (project_id, prompt, output_a, output_b, source, "
        "external_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            project_id,
            fields["prompt"],
            fields["output_a"],
            fields.get("output_b"),
            fields.get("source"),
            fields.get("external_id"),
            now,
            now,
        ),
    )
    return get_item(conn, cursor.lastrowid)  # type: ignore[return-value]


def get_item(conn: sqlite3.Connection, item_id: int) -> Optional[dict]:
    row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    return _to_dict(row)


def list_items(
    conn: sqlite3.Connection,
    project_id: int,
    *,
    only_unevaluated: bool = False,
    limit: int = 500,
    offset: int = 0,
) -> list[dict]:
    """Items for a project, each with its evaluation count.

    ``only_unevaluated`` powers the "next item to judge" workflow in the UI.
    """
    query = """
        SELECT i.*,
               (SELECT COUNT(*) FROM evaluations e WHERE e.item_id = i.id)
                   AS evaluation_count
          FROM items i
         WHERE i.project_id = ?
    """
    params: list[Any] = [project_id]
    if only_unevaluated:
        query += (
            " AND NOT EXISTS (SELECT 1 FROM evaluations e WHERE e.item_id = i.id)"
        )
    query += " ORDER BY i.id LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    return _to_dicts(conn.execute(query, params).fetchall())


def count_items(conn: sqlite3.Connection, project_id: int) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS total FROM items WHERE project_id = ?", (project_id,)
    ).fetchone()
    return int(row["total"])


def update_item(conn: sqlite3.Connection, item_id: int, fields: dict) -> Optional[dict]:
    fields = {key: value for key, value in fields.items() if key in _ITEM_COLUMNS}
    if fields:
        assignments = ", ".join(f"{key} = ?" for key in fields)
        conn.execute(
            f"UPDATE items SET {assignments}, updated_at = ? WHERE id = ?",
            (*fields.values(), utcnow(), item_id),
        )
    return get_item(conn, item_id)


def delete_item(conn: sqlite3.Connection, item_id: int) -> bool:
    cursor = conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
    return cursor.rowcount > 0


# ---------------------------------------------------------------------------
# Evaluations and scores
# ---------------------------------------------------------------------------

def _attach_scores(conn: sqlite3.Connection, evaluation: dict) -> dict:
    rows = conn.execute(
        "SELECT criterion_id, score FROM scores WHERE evaluation_id = ? "
        "ORDER BY criterion_id",
        (evaluation["id"],),
    ).fetchall()
    evaluation["scores"] = {int(row["criterion_id"]): int(row["score"]) for row in rows}
    return evaluation


def get_evaluation(conn: sqlite3.Connection, evaluation_id: int) -> Optional[dict]:
    row = conn.execute(
        "SELECT * FROM evaluations WHERE id = ?", (evaluation_id,)
    ).fetchone()
    if row is None:
        return None
    return _attach_scores(conn, dict(row))


def list_evaluations_for_item(conn: sqlite3.Connection, item_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM evaluations WHERE item_id = ? ORDER BY id", (item_id,)
    ).fetchall()
    return [_attach_scores(conn, dict(row)) for row in rows]


def list_evaluations_for_project(conn: sqlite3.Connection, project_id: int) -> list[dict]:
    rows = conn.execute(
        """
        SELECT e.* FROM evaluations e
          JOIN items i ON i.id = e.item_id
         WHERE i.project_id = ?
         ORDER BY e.item_id, e.id
        """,
        (project_id,),
    ).fetchall()
    return [_attach_scores(conn, dict(row)) for row in rows]


def upsert_evaluation(
    conn: sqlite3.Connection,
    item_id: int,
    evaluator: str,
    preference: Optional[str],
    notes: str,
    scores: dict[int, int],
) -> tuple[dict, bool]:
    """Insert or replace one evaluator's judgement of one item.

    Re-submitting as the same evaluator updates the previous evaluation
    (including replacing its scores) instead of creating a duplicate, which
    matches how human raters revise their answers.  Returns
    ``(evaluation, created)``.
    """
    now = utcnow()
    existing = conn.execute(
        "SELECT id FROM evaluations WHERE item_id = ? AND evaluator = ?",
        (item_id, evaluator),
    ).fetchone()
    if existing is None:
        cursor = conn.execute(
            "INSERT INTO evaluations (item_id, evaluator, preference, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (item_id, evaluator, preference, notes, now, now),
        )
        evaluation_id = cursor.lastrowid
        created = True
    else:
        evaluation_id = int(existing["id"])
        conn.execute(
            "UPDATE evaluations SET preference = ?, notes = ?, updated_at = ? "
            "WHERE id = ?",
            (preference, notes, now, evaluation_id),
        )
        conn.execute("DELETE FROM scores WHERE evaluation_id = ?", (evaluation_id,))
        created = False
    for criterion_id, score in scores.items():
        conn.execute(
            "INSERT INTO scores (evaluation_id, criterion_id, score) VALUES (?, ?, ?)",
            (evaluation_id, criterion_id, score),
        )
    return get_evaluation(conn, evaluation_id), created  # type: ignore[return-value]


def delete_evaluation(conn: sqlite3.Connection, evaluation_id: int) -> bool:
    cursor = conn.execute("DELETE FROM evaluations WHERE id = ?", (evaluation_id,))
    return cursor.rowcount > 0


def evaluators_for_project(conn: sqlite3.Connection, project_id: int) -> list[str]:
    rows = conn.execute(
        """
        SELECT DISTINCT e.evaluator FROM evaluations e
          JOIN items i ON i.id = e.item_id
         WHERE i.project_id = ?
         ORDER BY e.evaluator
        """,
        (project_id,),
    ).fetchall()
    return [row["evaluator"] for row in rows]
