"""Input validation and bulk-import parsing.

Every payload that reaches the database passes through this module.  The
validators raise :class:`ValidationError` carrying a ``fields`` mapping of
field name -> human readable problem, which the API layer serialises into a
JSON error response.  Nothing in here touches the database or the network,
so the whole module is trivially unit-testable.
"""

from __future__ import annotations

import csv
import io
import json
from typing import Any

MAX_NAME_LENGTH = 200
MAX_DESCRIPTION_LENGTH = 5000
MAX_TEXT_LENGTH = 20000
MAX_EVALUATOR_LENGTH = 120
MAX_NOTES_LENGTH = 5000
MAX_IMPORT_ROWS = 1000

PREFERENCES = ("A", "B", "tie")


class ValidationError(Exception):
    """Raised when user input fails validation.

    ``fields`` maps the offending field name to a short explanation.  The
    API layer returns it verbatim so a UI can highlight the exact inputs.
    """

    def __init__(self, fields: dict[str, str], message: str = "Validation failed"):
        super().__init__(message)
        self.fields = fields
        self.message = message


def _require_object(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValidationError({"body": "Expected a JSON object."})
    return payload


def _clean_string(
    payload: dict[str, Any],
    field: str,
    errors: dict[str, str],
    *,
    required: bool = False,
    max_length: int = MAX_TEXT_LENGTH,
    default: str | None = None,
) -> str | None:
    value = payload.get(field, default)
    if value is None:
        if required:
            errors[field] = "This field is required."
        return None
    if not isinstance(value, str):
        errors[field] = "Must be a string."
        return None
    value = value.strip()
    if required and not value:
        errors[field] = "This field must not be empty."
        return None
    if len(value) > max_length:
        errors[field] = f"Must be at most {max_length} characters."
        return None
    return value if value else (None if not required else value)


def validate_project(payload: Any, *, partial: bool = False) -> dict[str, Any]:
    """Validate a project create/update payload.

    With ``partial=True`` (PATCH semantics) absent fields are left out of the
    result instead of being treated as required.
    """
    payload = _require_object(payload)
    errors: dict[str, str] = {}
    result: dict[str, Any] = {}

    if not partial or "name" in payload:
        name = _clean_string(
            payload, "name", errors, required=True, max_length=MAX_NAME_LENGTH
        )
        if name is not None:
            result["name"] = name
    if not partial or "description" in payload:
        description = _clean_string(
            payload,
            "description",
            errors,
            required=False,
            max_length=MAX_DESCRIPTION_LENGTH,
            default="",
        )
        result["description"] = description or ""

    if errors:
        raise ValidationError(errors)
    if partial and not result:
        raise ValidationError({"body": "No updatable fields provided."})
    return result


def validate_criterion(payload: Any, *, partial: bool = False) -> dict[str, Any]:
    """Validate a rubric criterion payload (name + optional description)."""
    payload = _require_object(payload)
    errors: dict[str, str] = {}
    result: dict[str, Any] = {}

    if not partial or "name" in payload:
        name = _clean_string(
            payload, "name", errors, required=True, max_length=MAX_NAME_LENGTH
        )
        if name is not None:
            result["name"] = name
    if not partial or "description" in payload:
        description = _clean_string(
            payload,
            "description",
            errors,
            required=False,
            max_length=MAX_DESCRIPTION_LENGTH,
            default="",
        )
        result["description"] = description or ""
    if "sort_order" in payload:
        sort_order = payload["sort_order"]
        if isinstance(sort_order, bool) or not isinstance(sort_order, int):
            errors["sort_order"] = "Must be an integer."
        elif sort_order < 0 or sort_order > 10000:
            errors["sort_order"] = "Must be between 0 and 10000."
        else:
            result["sort_order"] = sort_order

    if errors:
        raise ValidationError(errors)
    if partial and not result:
        raise ValidationError({"body": "No updatable fields provided."})
    return result


def validate_item(payload: Any, *, partial: bool = False) -> dict[str, Any]:
    """Validate an evaluation item.

    An item is one prompt plus the model output(s) being judged:
    ``prompt`` and ``output_a`` are required, ``output_b`` is optional and
    only needed for pairwise (A/B) comparison.
    """
    payload = _require_object(payload)
    errors: dict[str, str] = {}
    result: dict[str, Any] = {}

    for field in ("prompt", "output_a"):
        if not partial or field in payload:
            value = _clean_string(payload, field, errors, required=True)
            if value is not None:
                result[field] = value
    if not partial or "output_b" in payload:
        result["output_b"] = _clean_string(payload, "output_b", errors)
    if not partial or "source" in payload:
        result["source"] = _clean_string(
            payload, "source", errors, max_length=MAX_NAME_LENGTH
        )
    if not partial or "external_id" in payload:
        result["external_id"] = _clean_string(
            payload, "external_id", errors, max_length=MAX_NAME_LENGTH
        )

    if errors:
        raise ValidationError(errors)
    if partial and not result:
        raise ValidationError({"body": "No updatable fields provided."})
    return result


def _validate_scores(raw: Any, errors: dict[str, str]) -> dict[int, int]:
    """Normalise scores given either as a mapping or as a list of objects.

    Accepted shapes::

        {"12": 4, "13": 5}
        [{"criterion_id": 12, "score": 4}, {"criterion_id": 13, "score": 5}]

    Returns a ``{criterion_id: score}`` dict with integer keys/values.
    """
    scores: dict[int, int] = {}
    if raw is None:
        return scores
    pairs: list[tuple[Any, Any]] = []
    if isinstance(raw, dict):
        pairs = list(raw.items())
    elif isinstance(raw, list):
        for entry in raw:
            if not isinstance(entry, dict) or "criterion_id" not in entry:
                errors["scores"] = (
                    "Each score must be an object with criterion_id and score."
                )
                return scores
            pairs.append((entry.get("criterion_id"), entry.get("score")))
    else:
        errors["scores"] = "Must be an object or a list of score objects."
        return scores

    for criterion_id, score in pairs:
        try:
            criterion_id_int = int(criterion_id)
        except (TypeError, ValueError):
            errors["scores"] = f"Invalid criterion_id: {criterion_id!r}."
            return scores
        if isinstance(score, bool) or not isinstance(score, int):
            # Accept numeric strings/floats that are whole numbers, e.g. "4".
            try:
                as_float = float(score)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                errors["scores"] = f"Score for criterion {criterion_id_int} must be an integer 1-5."
                return scores
            if not as_float.is_integer():
                errors["scores"] = f"Score for criterion {criterion_id_int} must be an integer 1-5."
                return scores
            score = int(as_float)
        if score < 1 or score > 5:
            errors["scores"] = (
                f"Score for criterion {criterion_id_int} must be between 1 and 5."
            )
            return scores
        if criterion_id_int in scores:
            errors["scores"] = f"Duplicate score for criterion {criterion_id_int}."
            return scores
        scores[criterion_id_int] = score
    return scores


def validate_evaluation(payload: Any) -> dict[str, Any]:
    """Validate an evaluation submission.

    An evaluation must contain at least one signal: one or more criterion
    scores, a pairwise preference, or both.  ``preference`` is one of
    ``"A"``, ``"B"`` or ``"tie"`` (case-insensitive on input).
    """
    payload = _require_object(payload)
    errors: dict[str, str] = {}

    evaluator = _clean_string(
        payload,
        "evaluator",
        errors,
        required=True,
        max_length=MAX_EVALUATOR_LENGTH,
    )

    preference = payload.get("preference")
    if preference is not None:
        if not isinstance(preference, str):
            errors["preference"] = "Must be one of: A, B, tie."
            preference = None
        else:
            normalised = preference.strip()
            if normalised.lower() == "tie":
                preference = "tie"
            elif normalised.upper() in ("A", "B"):
                preference = normalised.upper()
            elif normalised == "":
                preference = None
            else:
                errors["preference"] = "Must be one of: A, B, tie."
                preference = None

    notes = _clean_string(
        payload, "notes", errors, max_length=MAX_NOTES_LENGTH, default=""
    )
    scores = _validate_scores(payload.get("scores"), errors)

    if not errors and not scores and preference is None:
        errors["scores"] = (
            "Provide at least one criterion score or a pairwise preference."
        )
    if errors:
        raise ValidationError(errors)
    return {
        "evaluator": evaluator,
        "preference": preference,
        "notes": notes or "",
        "scores": scores,
    }


# ---------------------------------------------------------------------------
# Bulk import parsing
# ---------------------------------------------------------------------------

# Column aliases accepted in CSV headers / JSON keys, so exports from other
# tools can be imported without renaming columns by hand.
_FIELD_ALIASES = {
    "prompt": ("prompt", "question", "input", "instruction"),
    "output_a": ("output_a", "outputa", "response_a", "answer_a", "output", "response"),
    "output_b": ("output_b", "outputb", "response_b", "answer_b"),
    "source": ("source", "model", "dataset"),
    "external_id": ("external_id", "id", "item_id"),
}


def _normalise_row(raw: dict[str, Any]) -> dict[str, Any]:
    lowered = {str(key).strip().lower(): value for key, value in raw.items()}
    row: dict[str, Any] = {}
    for field, aliases in _FIELD_ALIASES.items():
        for alias in aliases:
            if alias in lowered and lowered[alias] not in (None, ""):
                value = lowered[alias]
                row[field] = value if isinstance(value, str) else str(value)
                break
    return row


def _validate_import_rows(
    raw_rows: list[Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Validate parsed import rows; returns (valid_rows, errors).

    Errors are reported per row (1-based, matching what a user sees in a
    spreadsheet or editor) so a partially broken file still imports its good
    rows instead of failing wholesale.
    """
    valid: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    if len(raw_rows) > MAX_IMPORT_ROWS:
        raise ValidationError(
            {"content": f"Import is limited to {MAX_IMPORT_ROWS} rows per request."}
        )
    for index, raw in enumerate(raw_rows, start=1):
        if not isinstance(raw, dict):
            errors.append({"row": index, "error": "Row must be an object."})
            continue
        try:
            valid.append(validate_item(_normalise_row(raw)))
        except ValidationError as exc:
            errors.append({"row": index, "error": exc.fields})
    return valid, errors


def parse_json_import(content: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse a JSON import payload.

    Accepts either an already-decoded list / ``{"items": [...]}`` object, or
    a raw JSON string containing one of those shapes.
    """
    data = content
    if isinstance(content, str):
        try:
            data = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ValidationError(
                {"content": f"Invalid JSON: {exc.msg} (line {exc.lineno})."}
            ) from exc
    if isinstance(data, dict) and "items" in data:
        data = data["items"]
    if not isinstance(data, list):
        raise ValidationError(
            {"content": "JSON import must be a list of items or an object with an 'items' list."}
        )
    if not data:
        raise ValidationError({"content": "Import contains no rows."})
    return _validate_import_rows(data)


def parse_csv_import(content: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse CSV text with a header row.

    Required columns: ``prompt`` and ``output_a`` (aliases such as
    ``question`` / ``response`` are accepted).  ``output_b``, ``source`` and
    ``external_id`` are optional.
    """
    if not isinstance(content, str) or not content.strip():
        raise ValidationError({"content": "CSV import content must not be empty."})
    reader = csv.DictReader(io.StringIO(content))
    if reader.fieldnames is None:
        raise ValidationError({"content": "CSV import must start with a header row."})
    headers = {name.strip().lower() for name in reader.fieldnames if name}
    missing = []
    for field in ("prompt", "output_a"):
        if not any(alias in headers for alias in _FIELD_ALIASES[field]):
            missing.append(field)
    if missing:
        raise ValidationError(
            {
                "content": "CSV is missing required column(s): "
                + ", ".join(missing)
                + ". Expected a header row like: prompt,output_a,output_b"
            }
        )
    rows = [row for row in reader if any((value or "").strip() for value in row.values())]
    if not rows:
        raise ValidationError({"content": "CSV import contains no data rows."})
    return _validate_import_rows(rows)
