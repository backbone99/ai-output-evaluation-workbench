"""REST JSON API routing.

``dispatch`` is deliberately decoupled from ``http.server``: it takes a
method, path, query mapping, and raw body, and returns
``(status, headers, body_bytes)``.  The HTTP handler in ``server.py`` is a
thin adapter around it, and the test suite can exercise the full API
in-process against a temporary database without opening a socket.

Conventions:
- Success responses are JSON objects (or a file download for export).
- Errors are ``{"error": {"code": ..., "message": ..., "fields": {...}}}``
  with a matching HTTP status: 400 validation, 404 not found, 409 conflict,
  405 method not allowed, 500 unexpected.
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Optional
from urllib.parse import parse_qs

from . import services
from .db import Database
from .validation import (
    ValidationError,
    parse_csv_import,
    parse_json_import,
    validate_criterion,
    validate_evaluation,
    validate_item,
    validate_project,
)

Response = tuple[int, dict[str, str], bytes]


def _json_response(status: int, payload: Any) -> Response:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return status, {"Content-Type": "application/json; charset=utf-8"}, body


def _error_response(
    status: int, code: str, message: str, fields: Optional[dict] = None
) -> Response:
    error: dict[str, Any] = {"code": code, "message": message}
    if fields:
        error["fields"] = fields
    return _json_response(status, {"error": error})


def _parse_json_body(body: bytes) -> Any:
    if not body:
        return {}
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValidationError({"body": "Request body must be valid JSON."}) from exc


def _pagination(query: dict[str, list[str]]) -> tuple[int, int]:
    def _int_param(name: str, default: int, minimum: int, maximum: int) -> int:
        raw = query.get(name, [None])[0]
        if raw is None:
            return default
        try:
            value = int(raw)
        except ValueError:
            raise ValidationError({name: "Must be an integer."})
        return max(minimum, min(value, maximum))

    limit = _int_param("limit", 500, 1, 1000)
    offset = _int_param("offset", 0, 0, 1_000_000)
    return limit, offset


def _truthy(query: dict[str, list[str]], name: str) -> bool:
    raw = query.get(name, [""])[0]
    return raw.lower() in ("1", "true", "yes")


class Router:
    """Minimal regex router: patterns like ``/api/projects/(?P<id>\\d+)``."""

    def __init__(self, db: Database):
        self.db = db
        self.routes: list[tuple[str, re.Pattern, Callable]] = []
        self._register_routes()

    def add(self, method: str, pattern: str, handler: Callable) -> None:
        self.routes.append((method, re.compile(f"^{pattern}$"), handler))

    def _register_routes(self) -> None:
        self.add("GET", r"/api/health", self.health)
        self.add("POST", r"/api/sample-data", self.load_sample_data)

        self.add("GET", r"/api/projects", self.list_projects)
        self.add("POST", r"/api/projects", self.create_project)
        self.add("GET", r"/api/projects/(?P<project_id>\d+)", self.get_project)
        self.add("PUT", r"/api/projects/(?P<project_id>\d+)", self.replace_project)
        self.add("PATCH", r"/api/projects/(?P<project_id>\d+)", self.update_project)
        self.add("DELETE", r"/api/projects/(?P<project_id>\d+)", self.delete_project)

        self.add("GET", r"/api/projects/(?P<project_id>\d+)/criteria", self.list_criteria)
        self.add("POST", r"/api/projects/(?P<project_id>\d+)/criteria", self.add_criterion)
        self.add("PUT", r"/api/criteria/(?P<criterion_id>\d+)", self.replace_criterion)
        self.add("PATCH", r"/api/criteria/(?P<criterion_id>\d+)", self.update_criterion)
        self.add("DELETE", r"/api/criteria/(?P<criterion_id>\d+)", self.delete_criterion)

        self.add("GET", r"/api/projects/(?P<project_id>\d+)/items", self.list_items)
        self.add("POST", r"/api/projects/(?P<project_id>\d+)/items", self.add_item)
        self.add(
            "POST",
            r"/api/projects/(?P<project_id>\d+)/items/import",
            self.import_items,
        )
        self.add("GET", r"/api/items/(?P<item_id>\d+)", self.get_item)
        self.add("PUT", r"/api/items/(?P<item_id>\d+)", self.replace_item)
        self.add("PATCH", r"/api/items/(?P<item_id>\d+)", self.update_item)
        self.add("DELETE", r"/api/items/(?P<item_id>\d+)", self.delete_item)

        self.add("GET", r"/api/items/(?P<item_id>\d+)/evaluations", self.list_evaluations)
        self.add("POST", r"/api/items/(?P<item_id>\d+)/evaluations", self.submit_evaluation)
        self.add("DELETE", r"/api/evaluations/(?P<evaluation_id>\d+)", self.delete_evaluation)

        self.add("GET", r"/api/projects/(?P<project_id>\d+)/stats", self.project_stats)
        self.add("GET", r"/api/projects/(?P<project_id>\d+)/export", self.export_project)

    # -- dispatch -----------------------------------------------------------

    def dispatch(
        self, method: str, raw_path: str, body: bytes = b""
    ) -> Response:
        path, _, query_string = raw_path.partition("?")
        query = parse_qs(query_string)
        path_matched = False
        try:
            for route_method, pattern, handler in self.routes:
                match = pattern.match(path)
                if not match:
                    continue
                path_matched = True
                if route_method != method:
                    continue
                params = {key: int(value) for key, value in match.groupdict().items()}
                return handler(query=query, body=body, **params)
            if path_matched:
                return _error_response(
                    405, "method_not_allowed", f"Method {method} is not allowed for {path}."
                )
            return _error_response(404, "not_found", f"No route matches {method} {path}.")
        except ValidationError as exc:
            return _error_response(400, "validation_error", exc.message, exc.fields)
        except services.NotFoundError as exc:
            return _error_response(404, "not_found", str(exc))
        except services.ConflictError as exc:
            return _error_response(409, "conflict", str(exc))

    # -- handlers -----------------------------------------------------------

    def health(self, *, query, body) -> Response:
        return _json_response(
            200,
            {
                "status": "ok",
                "service": "ai-output-evaluation-workbench",
                "schema_version": self.db.schema_version(),
            },
        )

    def load_sample_data(self, *, query, body) -> Response:
        result = services.load_sample_data(self.db)
        return _json_response(201 if result["created"] else 200, result)

    def list_projects(self, *, query, body) -> Response:
        return _json_response(200, {"projects": services.list_projects(self.db)})

    def create_project(self, *, query, body) -> Response:
        fields = validate_project(_parse_json_body(body))
        project = services.create_project(self.db, fields)
        return _json_response(201, {"project": project})

    def get_project(self, *, query, body, project_id: int) -> Response:
        return _json_response(
            200, {"project": services.get_project_or_404(self.db, project_id)}
        )

    def replace_project(self, *, query, body, project_id: int) -> Response:
        fields = validate_project(_parse_json_body(body))
        return _json_response(
            200, {"project": services.update_project(self.db, project_id, fields)}
        )

    def update_project(self, *, query, body, project_id: int) -> Response:
        fields = validate_project(_parse_json_body(body), partial=True)
        return _json_response(
            200, {"project": services.update_project(self.db, project_id, fields)}
        )

    def delete_project(self, *, query, body, project_id: int) -> Response:
        services.delete_project(self.db, project_id)
        return _json_response(200, {"deleted": True, "project_id": project_id})

    def list_criteria(self, *, query, body, project_id: int) -> Response:
        return _json_response(
            200, {"criteria": services.list_criteria(self.db, project_id)}
        )

    def add_criterion(self, *, query, body, project_id: int) -> Response:
        fields = validate_criterion(_parse_json_body(body))
        criterion = services.add_criterion(self.db, project_id, fields)
        return _json_response(201, {"criterion": criterion})

    def replace_criterion(self, *, query, body, criterion_id: int) -> Response:
        fields = validate_criterion(_parse_json_body(body))
        return _json_response(
            200, {"criterion": services.update_criterion(self.db, criterion_id, fields)}
        )

    def update_criterion(self, *, query, body, criterion_id: int) -> Response:
        fields = validate_criterion(_parse_json_body(body), partial=True)
        return _json_response(
            200, {"criterion": services.update_criterion(self.db, criterion_id, fields)}
        )

    def delete_criterion(self, *, query, body, criterion_id: int) -> Response:
        services.delete_criterion(self.db, criterion_id)
        return _json_response(200, {"deleted": True, "criterion_id": criterion_id})

    def list_items(self, *, query, body, project_id: int) -> Response:
        limit, offset = _pagination(query)
        result = services.list_items(
            self.db,
            project_id,
            only_unevaluated=_truthy(query, "unevaluated"),
            limit=limit,
            offset=offset,
        )
        return _json_response(200, result)

    def add_item(self, *, query, body, project_id: int) -> Response:
        fields = validate_item(_parse_json_body(body))
        item = services.add_item(self.db, project_id, fields)
        return _json_response(201, {"item": item})

    def import_items(self, *, query, body, project_id: int) -> Response:
        payload = _parse_json_body(body)
        if not isinstance(payload, dict):
            raise ValidationError({"body": "Expected a JSON object."})
        import_format = str(payload.get("format", "")).strip().lower()
        if "items" in payload and import_format in ("", "json"):
            valid_rows, row_errors = parse_json_import(payload["items"])
        elif import_format == "json":
            valid_rows, row_errors = parse_json_import(payload.get("content"))
        elif import_format == "csv":
            valid_rows, row_errors = parse_csv_import(payload.get("content"))
        else:
            raise ValidationError(
                {
                    "format": (
                        "Use format 'json' or 'csv' with a 'content' string, "
                        "or provide an 'items' list directly."
                    )
                }
            )
        result = services.import_items(self.db, project_id, valid_rows, row_errors)
        status = 201 if result["imported"] else 400
        if status == 400:
            return _error_response(
                400,
                "validation_error",
                "No rows could be imported.",
                {"errors": result["errors"]},  # type: ignore[dict-item]
            )
        return _json_response(status, result)

    def get_item(self, *, query, body, item_id: int) -> Response:
        return _json_response(200, {"item": services.get_item_or_404(self.db, item_id)})

    def replace_item(self, *, query, body, item_id: int) -> Response:
        fields = validate_item(_parse_json_body(body))
        return _json_response(
            200, {"item": services.update_item(self.db, item_id, fields)}
        )

    def update_item(self, *, query, body, item_id: int) -> Response:
        fields = validate_item(_parse_json_body(body), partial=True)
        return _json_response(
            200, {"item": services.update_item(self.db, item_id, fields)}
        )

    def delete_item(self, *, query, body, item_id: int) -> Response:
        services.delete_item(self.db, item_id)
        return _json_response(200, {"deleted": True, "item_id": item_id})

    def list_evaluations(self, *, query, body, item_id: int) -> Response:
        return _json_response(
            200, {"evaluations": services.list_evaluations(self.db, item_id)}
        )

    def submit_evaluation(self, *, query, body, item_id: int) -> Response:
        fields = validate_evaluation(_parse_json_body(body))
        evaluation, created = services.submit_evaluation(self.db, item_id, fields)
        # JSON object keys must be strings; scores come back keyed by str(id).
        evaluation = dict(evaluation)
        evaluation["scores"] = {
            str(criterion_id): score
            for criterion_id, score in evaluation["scores"].items()
        }
        return _json_response(
            201 if created else 200,
            {"evaluation": evaluation, "created": created},
        )

    def delete_evaluation(self, *, query, body, evaluation_id: int) -> Response:
        services.delete_evaluation(self.db, evaluation_id)
        return _json_response(200, {"deleted": True, "evaluation_id": evaluation_id})

    def project_stats(self, *, query, body, project_id: int) -> Response:
        return _json_response(200, services.project_stats(self.db, project_id))

    def export_project(self, *, query, body, project_id: int) -> Response:
        export_format = query.get("format", ["csv"])[0].strip().lower()
        if export_format == "csv":
            content = services.export_csv(self.db, project_id)
            headers = {
                "Content-Type": "text/csv; charset=utf-8",
                "Content-Disposition": (
                    f'attachment; filename="project-{project_id}-evaluations.csv"'
                ),
            }
            return 200, headers, content.encode("utf-8")
        if export_format == "json":
            content = services.export_json(self.db, project_id)
            headers = {
                "Content-Type": "application/json; charset=utf-8",
                "Content-Disposition": (
                    f'attachment; filename="project-{project_id}-evaluations.json"'
                ),
            }
            return 200, headers, content.encode("utf-8")
        raise ValidationError({"format": "Export format must be 'csv' or 'json'."})
