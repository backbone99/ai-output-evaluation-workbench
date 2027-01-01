"""Service layer: business rules that combine repositories and statistics.

The API layer stays thin (parse request -> call service -> serialise), and
all cross-entity rules live here: default rubric creation, checking that
scores reference criteria of the right project, refusing a pairwise
preference on an item without output B, agreement computation between every
pair of evaluators, and export shaping.
"""

from __future__ import annotations

import csv
import io
import itertools
import json
import sqlite3
from typing import Any, Optional

from . import repositories as repo
from . import stats
from .db import Database
from .sample_data import (
    SAMPLE_EVALUATIONS,
    SAMPLE_ITEMS,
    SAMPLE_PROJECT_DESCRIPTION,
    SAMPLE_PROJECT_NAME,
)
from .validation import ValidationError


class NotFoundError(Exception):
    """Raised when a referenced project/item/criterion does not exist."""

    def __init__(self, resource: str, resource_id: Any):
        super().__init__(f"{resource} {resource_id} not found")
        self.resource = resource
        self.resource_id = resource_id


class ConflictError(Exception):
    """Raised for uniqueness conflicts (e.g. duplicate criterion name)."""


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------

def create_project(db: Database, fields: dict) -> dict:
    """Create a project together with the default four-criterion rubric."""
    with db.write() as conn:
        project = repo.create_project(conn, fields["name"], fields.get("description", ""))
        criteria = repo.create_default_criteria(conn, project["id"])
    project["criteria"] = criteria
    return project


def get_project_or_404(db: Database, project_id: int) -> dict:
    with db.read() as conn:
        project = repo.get_project(conn, project_id)
        if project is None:
            raise NotFoundError("project", project_id)
        project["criteria"] = repo.list_criteria(conn, project_id)
        project["item_count"] = repo.count_items(conn, project_id)
    return project


def list_projects(db: Database) -> list[dict]:
    with db.read() as conn:
        return repo.list_projects(conn)


def update_project(db: Database, project_id: int, fields: dict) -> dict:
    with db.write() as conn:
        if repo.get_project(conn, project_id) is None:
            raise NotFoundError("project", project_id)
        project = repo.update_project(conn, project_id, fields)
    return project  # type: ignore[return-value]


def delete_project(db: Database, project_id: int) -> None:
    with db.write() as conn:
        if not repo.delete_project(conn, project_id):
            raise NotFoundError("project", project_id)


# ---------------------------------------------------------------------------
# Criteria
# ---------------------------------------------------------------------------

def add_criterion(db: Database, project_id: int, fields: dict) -> dict:
    with db.write() as conn:
        if repo.get_project(conn, project_id) is None:
            raise NotFoundError("project", project_id)
        try:
            return repo.create_criterion(
                conn,
                project_id,
                fields["name"],
                fields.get("description", ""),
                fields.get("sort_order"),
            )
        except sqlite3.IntegrityError as exc:
            raise ConflictError(
                f"A criterion named '{fields['name']}' already exists in this project."
            ) from exc


def list_criteria(db: Database, project_id: int) -> list[dict]:
    with db.read() as conn:
        if repo.get_project(conn, project_id) is None:
            raise NotFoundError("project", project_id)
        return repo.list_criteria(conn, project_id)


def update_criterion(db: Database, criterion_id: int, fields: dict) -> dict:
    with db.write() as conn:
        if repo.get_criterion(conn, criterion_id) is None:
            raise NotFoundError("criterion", criterion_id)
        try:
            return repo.update_criterion(conn, criterion_id, fields)  # type: ignore[return-value]
        except sqlite3.IntegrityError as exc:
            raise ConflictError(
                "Another criterion in this project already uses that name."
            ) from exc


def delete_criterion(db: Database, criterion_id: int) -> None:
    with db.write() as conn:
        if not repo.delete_criterion(conn, criterion_id):
            raise NotFoundError("criterion", criterion_id)


# ---------------------------------------------------------------------------
# Items and import
# ---------------------------------------------------------------------------

def add_item(db: Database, project_id: int, fields: dict) -> dict:
    with db.write() as conn:
        if repo.get_project(conn, project_id) is None:
            raise NotFoundError("project", project_id)
        return repo.create_item(conn, project_id, fields)


def import_items(
    db: Database,
    project_id: int,
    valid_rows: list[dict],
    row_errors: list[dict],
) -> dict:
    """Insert all valid import rows in one transaction.

    Invalid rows were already filtered out by the parser; their errors are
    passed through so the caller can report exactly which rows were skipped.
    """
    created_ids: list[int] = []
    with db.write() as conn:
        if repo.get_project(conn, project_id) is None:
            raise NotFoundError("project", project_id)
        for row in valid_rows:
            item = repo.create_item(conn, project_id, row)
            created_ids.append(item["id"])
    return {
        "imported": len(created_ids),
        "item_ids": created_ids,
        "skipped": len(row_errors),
        "errors": row_errors,
    }


def list_items(
    db: Database, project_id: int, *, only_unevaluated: bool, limit: int, offset: int
) -> dict:
    with db.read() as conn:
        if repo.get_project(conn, project_id) is None:
            raise NotFoundError("project", project_id)
        items = repo.list_items(
            conn,
            project_id,
            only_unevaluated=only_unevaluated,
            limit=limit,
            offset=offset,
        )
        total = repo.count_items(conn, project_id)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


def get_item_or_404(db: Database, item_id: int) -> dict:
    with db.read() as conn:
        item = repo.get_item(conn, item_id)
        if item is None:
            raise NotFoundError("item", item_id)
        item["evaluations"] = repo.list_evaluations_for_item(conn, item_id)
    return item


def update_item(db: Database, item_id: int, fields: dict) -> dict:
    with db.write() as conn:
        if repo.get_item(conn, item_id) is None:
            raise NotFoundError("item", item_id)
        return repo.update_item(conn, item_id, fields)  # type: ignore[return-value]


def delete_item(db: Database, item_id: int) -> None:
    with db.write() as conn:
        if not repo.delete_item(conn, item_id):
            raise NotFoundError("item", item_id)


# ---------------------------------------------------------------------------
# Evaluations
# ---------------------------------------------------------------------------

def submit_evaluation(db: Database, item_id: int, fields: dict) -> tuple[dict, bool]:
    """Validate cross-entity rules, then upsert the evaluation.

    Rules enforced here (they need database state, so they cannot live in
    the pure validation module):
    - every scored criterion must belong to the item's project;
    - a pairwise preference requires the item to have an output B.
    """
    with db.write() as conn:
        item = repo.get_item(conn, item_id)
        if item is None:
            raise NotFoundError("item", item_id)
        if fields["preference"] is not None and not item.get("output_b"):
            raise ValidationError(
                {
                    "preference": (
                        "This item has no output B, so a pairwise preference "
                        "cannot be recorded."
                    )
                }
            )
        valid_criterion_ids = {
            criterion["id"] for criterion in repo.list_criteria(conn, item["project_id"])
        }
        unknown = sorted(set(fields["scores"]) - valid_criterion_ids)
        if unknown:
            raise ValidationError(
                {
                    "scores": (
                        "Criterion id(s) not part of this project: "
                        + ", ".join(str(cid) for cid in unknown)
                    )
                }
            )
        return repo.upsert_evaluation(
            conn,
            item_id,
            fields["evaluator"],
            fields["preference"],
            fields["notes"],
            fields["scores"],
        )


def list_evaluations(db: Database, item_id: int) -> list[dict]:
    with db.read() as conn:
        if repo.get_item(conn, item_id) is None:
            raise NotFoundError("item", item_id)
        return repo.list_evaluations_for_item(conn, item_id)


def delete_evaluation(db: Database, evaluation_id: int) -> None:
    with db.write() as conn:
        if not repo.delete_evaluation(conn, evaluation_id):
            raise NotFoundError("evaluation", evaluation_id)


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------

def project_stats(db: Database, project_id: int) -> dict:
    """Assemble the full statistics report for one project.

    Includes per-criterion score summaries, pairwise win rates, completion
    progress, per-evaluator activity, and inter-rater agreement (percent
    agreement + Cohen's kappa) for every pair of evaluators who judged at
    least one common item — computed both for pairwise preferences and for
    each criterion's scores.
    """
    with db.read() as conn:
        project = repo.get_project(conn, project_id)
        if project is None:
            raise NotFoundError("project", project_id)
        criteria = repo.list_criteria(conn, project_id)
        items = repo.list_items(conn, project_id, limit=100000)
        evaluations = repo.list_evaluations_for_project(conn, project_id)

    evaluated_item_ids = {evaluation["item_id"] for evaluation in evaluations}
    progress = stats.completion_progress(len(items), len(evaluated_item_ids))

    criterion_stats = []
    for criterion in criteria:
        values = [
            evaluation["scores"][criterion["id"]]
            for evaluation in evaluations
            if criterion["id"] in evaluation["scores"]
        ]
        criterion_stats.append(
            {
                "criterion_id": criterion["id"],
                "name": criterion["name"],
                **stats.summarise_scores(values),
            }
        )

    pairwise = stats.pairwise_summary(
        evaluation["preference"] for evaluation in evaluations
    )

    evaluators = sorted({evaluation["evaluator"] for evaluation in evaluations})
    evaluator_activity = [
        {
            "evaluator": name,
            "evaluations": sum(
                1 for evaluation in evaluations if evaluation["evaluator"] == name
            ),
        }
        for name in evaluators
    ]

    agreement = _agreement_report(criteria, evaluations, evaluators)

    return {
        "project_id": project_id,
        "project_name": project["name"],
        "progress": progress,
        "total_evaluations": len(evaluations),
        "criteria": criterion_stats,
        "pairwise": pairwise,
        "evaluators": evaluator_activity,
        "agreement": agreement,
    }


def _agreement_report(
    criteria: list[dict], evaluations: list[dict], evaluators: list[str]
) -> list[dict]:
    """Pairwise inter-rater agreement between every pair of evaluators."""
    by_evaluator: dict[str, dict[int, dict]] = {name: {} for name in evaluators}
    for evaluation in evaluations:
        by_evaluator[evaluation["evaluator"]][evaluation["item_id"]] = evaluation

    report = []
    for left_name, right_name in itertools.combinations(evaluators, 2):
        left = by_evaluator[left_name]
        right = by_evaluator[right_name]
        common_items = sorted(set(left) & set(right))
        if not common_items:
            continue

        preference_pairs = [
            (left[item_id]["preference"], right[item_id]["preference"])
            for item_id in common_items
            if left[item_id]["preference"] is not None
            and right[item_id]["preference"] is not None
        ]

        criterion_agreement = []
        for criterion in criteria:
            score_pairs = [
                (
                    left[item_id]["scores"][criterion["id"]],
                    right[item_id]["scores"][criterion["id"]],
                )
                for item_id in common_items
                if criterion["id"] in left[item_id]["scores"]
                and criterion["id"] in right[item_id]["scores"]
            ]
            if score_pairs:
                criterion_agreement.append(
                    {
                        "criterion_id": criterion["id"],
                        "name": criterion["name"],
                        **stats.agreement_summary(score_pairs),
                        "mean_absolute_difference": stats.mean_absolute_difference(
                            score_pairs
                        ),
                    }
                )

        report.append(
            {
                "evaluator_a": left_name,
                "evaluator_b": right_name,
                "common_items": len(common_items),
                "preference_agreement": stats.agreement_summary(preference_pairs),
                "criteria": criterion_agreement,
            }
        )
    return report


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------

EXPORT_COLUMNS = [
    "project_id",
    "project_name",
    "item_id",
    "external_id",
    "prompt",
    "output_a",
    "output_b",
    "source",
    "evaluator",
    "preference",
    "notes",
    "criterion",
    "score",
    "evaluation_created_at",
]


def export_rows(db: Database, project_id: int) -> list[dict]:
    """Flatten a project into one row per (evaluation, criterion score).

    Items without evaluations still appear once (with empty evaluation
    fields) so an export never silently drops unjudged items.  Evaluations
    that only carry a preference appear once with empty criterion/score.
    """
    with db.read() as conn:
        project = repo.get_project(conn, project_id)
        if project is None:
            raise NotFoundError("project", project_id)
        criteria_by_id = {
            criterion["id"]: criterion["name"]
            for criterion in repo.list_criteria(conn, project_id)
        }
        items = repo.list_items(conn, project_id, limit=100000)
        evaluations = repo.list_evaluations_for_project(conn, project_id)

    evaluations_by_item: dict[int, list[dict]] = {}
    for evaluation in evaluations:
        evaluations_by_item.setdefault(evaluation["item_id"], []).append(evaluation)

    rows: list[dict] = []
    for item in items:
        base = {
            "project_id": project_id,
            "project_name": project["name"],
            "item_id": item["id"],
            "external_id": item.get("external_id") or "",
            "prompt": item["prompt"],
            "output_a": item["output_a"],
            "output_b": item.get("output_b") or "",
            "source": item.get("source") or "",
        }
        item_evaluations = evaluations_by_item.get(item["id"], [])
        if not item_evaluations:
            rows.append(
                {
                    **base,
                    "evaluator": "",
                    "preference": "",
                    "notes": "",
                    "criterion": "",
                    "score": "",
                    "evaluation_created_at": "",
                }
            )
            continue
        for evaluation in item_evaluations:
            evaluation_base = {
                **base,
                "evaluator": evaluation["evaluator"],
                "preference": evaluation["preference"] or "",
                "notes": evaluation["notes"],
                "evaluation_created_at": evaluation["created_at"],
            }
            if not evaluation["scores"]:
                rows.append({**evaluation_base, "criterion": "", "score": ""})
            for criterion_id, score in sorted(evaluation["scores"].items()):
                rows.append(
                    {
                        **evaluation_base,
                        "criterion": criteria_by_id.get(criterion_id, str(criterion_id)),
                        "score": score,
                    }
                )
    return rows


def export_csv(db: Database, project_id: int) -> str:
    rows = export_rows(db, project_id)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=EXPORT_COLUMNS)
    writer.writeheader()
    for row in rows:
        writer.writerow({column: row.get(column, "") for column in EXPORT_COLUMNS})
    return buffer.getvalue()


def export_json(db: Database, project_id: int) -> str:
    """Structured JSON export: project, criteria, items with evaluations."""
    with db.read() as conn:
        project = repo.get_project(conn, project_id)
        if project is None:
            raise NotFoundError("project", project_id)
        criteria = repo.list_criteria(conn, project_id)
        items = repo.list_items(conn, project_id, limit=100000)
        evaluations = repo.list_evaluations_for_project(conn, project_id)

    evaluations_by_item: dict[int, list[dict]] = {}
    for evaluation in evaluations:
        evaluations_by_item.setdefault(evaluation["item_id"], []).append(
            {
                "id": evaluation["id"],
                "evaluator": evaluation["evaluator"],
                "preference": evaluation["preference"],
                "notes": evaluation["notes"],
                "scores": {
                    str(criterion_id): score
                    for criterion_id, score in evaluation["scores"].items()
                },
                "created_at": evaluation["created_at"],
                "updated_at": evaluation["updated_at"],
            }
        )

    payload = {
        "project": project,
        "criteria": criteria,
        "items": [
            {
                "id": item["id"],
                "external_id": item.get("external_id"),
                "prompt": item["prompt"],
                "output_a": item["output_a"],
                "output_b": item.get("output_b"),
                "source": item.get("source"),
                "evaluations": evaluations_by_item.get(item["id"], []),
            }
            for item in items
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# Sample data
# ---------------------------------------------------------------------------

def load_sample_data(db: Database) -> dict:
    """Create the bundled sample project, or return it if it already exists.

    Idempotent by project name, so clicking the "load sample data" button
    twice does not duplicate the dataset.
    """
    with db.read() as conn:
        existing = [
            project
            for project in repo.list_projects(conn)
            if project["name"] == SAMPLE_PROJECT_NAME
        ]
    if existing:
        return {"created": False, "project": get_project_or_404(db, existing[0]["id"])}

    project = create_project(
        db, {"name": SAMPLE_PROJECT_NAME, "description": SAMPLE_PROJECT_DESCRIPTION}
    )
    criterion_ids = {criterion["name"]: criterion["id"] for criterion in project["criteria"]}

    item_ids_by_external: dict[str, int] = {}
    with db.write() as conn:
        for sample_item in SAMPLE_ITEMS:
            item = repo.create_item(conn, project["id"], dict(sample_item))
            item_ids_by_external[sample_item["external_id"]] = item["id"]
        for sample_evaluation in SAMPLE_EVALUATIONS:
            scores = {
                criterion_ids[name]: score
                for name, score in sample_evaluation["scores"].items()
            }
            repo.upsert_evaluation(
                conn,
                item_ids_by_external[sample_evaluation["external_id"]],
                sample_evaluation["evaluator"],
                sample_evaluation["preference"],
                sample_evaluation["notes"],
                scores,
            )
    return {"created": True, "project": get_project_or_404(db, project["id"])}
