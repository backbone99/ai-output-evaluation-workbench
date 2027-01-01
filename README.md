# AI Output Evaluation Workbench

A lightweight, dependency-free web application for evaluating AI model
outputs: rubric scoring (1–5), pairwise A/B comparison, inter-rater
agreement statistics (percent agreement and Cohen's kappa), bulk import,
and CSV/JSON export.

It is built for the way human evaluation actually happens in practice —
a rater reads a prompt and one or two model outputs, scores them against a
rubric, optionally picks the better output, and leaves a note explaining
why. The workbench stores every judgement in a local SQLite database and
turns them into the numbers an AI analyst needs: per-criterion means and
distributions, pairwise win rates, completion progress, and agreement
between evaluators.

**Zero dependencies.** The backend is Python 3 standard library only
(`http.server` + `sqlite3`); the frontend is vanilla HTML/CSS/JavaScript.
No `pip install`, no build step, no API keys, no external services. If you
have Python 3.10+, you can run it.

## Features

- **Projects** — organise evaluation work into projects, each with its own
  rubric and item set. New projects start with four default criteria:
  Accuracy, Relevance, Fluency, and Safety.
- **Evaluation items** — each item holds a prompt, output A, and an
  optional output B for pairwise comparison, plus optional source/model
  and external ID metadata.
- **Bulk import** — import items from JSON or CSV with per-row validation:
  invalid rows are reported with their row number and skipped, valid rows
  are imported. Common column aliases (`question`, `response`, `model`, …)
  are recognised.
- **Rubric scoring** — custom criteria per project, scored 1–5, with
  evaluator name and free-text notes. Re-submitting as the same evaluator
  updates the previous judgement instead of duplicating it.
- **Pairwise preference** — when an item has output B, raters also record
  A, B, or tie.
- **Statistics** — per-criterion count, mean, median, standard deviation,
  and score distribution; pairwise win/tie rates; completion progress;
  per-evaluator activity; and inter-rater agreement (percent agreement,
  Cohen's kappa, mean absolute score difference) for every pair of
  evaluators who judged common items.
- **Export** — download all results as CSV (one row per evaluation ×
  criterion, ready for spreadsheet or pandas analysis) or structured JSON.
  Unevaluated items are included so exports never silently drop data.
- **Sample dataset** — one click loads twelve invented Indonesian and
  English prompt/output pairs with pre-filled sample evaluations, so the
  statistics page is meaningful immediately. Loading is idempotent.
- **REST API** — everything the UI does is available under `/api/...` with
  proper status codes and structured JSON errors, so the workbench can be
  scripted or integrated into an evaluation pipeline.
- **Safety basics** — input validation on every payload, HTML escaping of
  all rendered prompt/output text (XSS-safe), parameterised SQL, and a
  path-traversal guard on static file serving.

## Quickstart

### Run directly with Python

```bash
git clone <repository-url>
cd ai-output-evaluation-workbench
python3 -m app
```

Then open <http://127.0.0.1:8000> in your browser and click
**Load sample data** to explore.

Configuration via environment variables:

| Variable         | Default        | Purpose                              |
| ---------------- | -------------- | ------------------------------------ |
| `WORKBENCH_HOST` | `127.0.0.1`    | Interface to bind                    |
| `WORKBENCH_PORT` | `8000`         | Port to listen on                    |
| `WORKBENCH_DB`   | `workbench.db` | Path to the SQLite database file     |

Example:

```bash
WORKBENCH_PORT=9000 WORKBENCH_DB=./data/evals.db python3 -m app
```

### Run with Docker

```bash
docker build -t ai-output-evaluation-workbench .
docker run --rm -p 8000:8000 -v workbench-data:/data ai-output-evaluation-workbench
```

Or with Compose:

```bash
docker compose up --build
```

The image is based on `python:3.12-slim`, runs as a non-root user, stores
the database on the `/data` volume, and defines a healthcheck against
`/api/health`. Because there are no dependencies to install, the build is
just copying the source tree.

## How evaluation works

1. **Create a project** and adjust the rubric criteria if needed.
2. **Add items** one by one, or bulk-import them from JSON/CSV.
3. **Evaluate**: enter your evaluator name (top of the page), score each
   criterion 1–5, pick a pairwise preference when output B exists, add a
   note, and submit. Use the "Only unevaluated" filter to work through a
   queue.
4. **Review statistics**: criterion summaries, win rates, progress, and —
   once a second evaluator has judged the same items — inter-rater
   agreement. Low kappa with high percent agreement usually means the
   rubric or the sample is too skewed; the mean absolute difference helps
   tell "off by one" apart from real disagreement.
5. **Export** CSV or JSON for reporting or further analysis.

### Import formats

JSON — a list of objects (or `{"items": [...]}`):

```json
[
  {
    "prompt": "What is the capital of Australia?",
    "output_a": "The capital of Australia is Canberra.",
    "output_b": "The capital of Australia is Sydney.",
    "source": "model-x",
    "external_id": "qa-001"
  }
]
```

CSV — with a header row:

```csv
prompt,output_a,output_b,source,external_id
"What is 2+2, exactly?","It is 4, of course.",Four.,model-x,math-001
```

Required fields are `prompt` and `output_a`; the rest are optional.

## API reference

All request and response bodies are JSON unless noted. Errors look like
`{"error": {"code": "validation_error", "message": "...", "fields": {...}}}`.

| Method | Endpoint | Description |
| ------ | -------- | ----------- |
| GET | `/api/health` | Service status and schema version |
| POST | `/api/sample-data` | Load the bundled sample dataset (idempotent) |
| GET | `/api/projects` | List projects with item/evaluation counts |
| POST | `/api/projects` | Create a project (seeds default rubric) |
| GET | `/api/projects/{id}` | Get a project with its criteria |
| PUT / PATCH | `/api/projects/{id}` | Replace / partially update a project |
| DELETE | `/api/projects/{id}` | Delete a project and all its data |
| GET | `/api/projects/{id}/criteria` | List rubric criteria |
| POST | `/api/projects/{id}/criteria` | Add a criterion |
| PUT / PATCH | `/api/criteria/{id}` | Update a criterion |
| DELETE | `/api/criteria/{id}` | Delete a criterion and its scores |
| GET | `/api/projects/{id}/items` | List items (`?unevaluated=1`, `?limit=`, `?offset=`) |
| POST | `/api/projects/{id}/items` | Add one item |
| POST | `/api/projects/{id}/items/import` | Bulk import (`{"format": "json"\|"csv", "content": "..."}` or `{"items": [...]}`) |
| GET | `/api/items/{id}` | Get an item with its evaluations |
| PUT / PATCH | `/api/items/{id}` | Update an item |
| DELETE | `/api/items/{id}` | Delete an item and its evaluations |
| GET | `/api/items/{id}/evaluations` | List evaluations for an item |
| POST | `/api/items/{id}/evaluations` | Submit/update an evaluation (upsert per evaluator) |
| DELETE | `/api/evaluations/{id}` | Delete an evaluation |
| GET | `/api/projects/{id}/stats` | Full statistics report for a project |
| GET | `/api/projects/{id}/export?format=csv\|json` | Download results as a file |

Example — submit an evaluation:

```bash
curl -X POST http://127.0.0.1:8000/api/items/1/evaluations \
  -H 'Content-Type: application/json' \
  -d '{
        "evaluator": "rater-1",
        "preference": "A",
        "notes": "A is correct; B names the wrong city.",
        "scores": {"1": 5, "2": 5, "3": 4, "4": 5}
      }'
```

Score keys are criterion IDs from `GET /api/projects/{id}/criteria`.

## Architecture

```
ai-output-evaluation-workbench/
├── app/
│   ├── __main__.py      # python3 -m app entry point
│   ├── server.py        # ThreadingHTTPServer, static files, routing adapter
│   ├── api.py           # REST router: request parsing, status codes, JSON errors
│   ├── services.py      # Business rules: defaults, cross-entity checks, stats assembly, export
│   ├── repositories.py  # All SQL (parameterised), returns plain dicts
│   ├── db.py            # SQLite connection handling, schema, migrations
│   ├── validation.py    # Payload validation + JSON/CSV import parsing
│   ├── stats.py         # Pure statistics: means, win rates, Cohen's kappa, agreement
│   └── sample_data.py   # Bundled Indonesian/English sample dataset
├── static/
│   ├── index.html       # Single-page UI shell
│   ├── app.js           # Vanilla JS frontend (fetch API, escaped rendering)
│   └── styles.css
├── tests/
│   ├── test_stats.py            # Statistics vs hand-computed values
│   ├── test_validation_import.py# Validation + import parsing
│   └── test_api.py              # End-to-end API tests on a temp database
├── Dockerfile
├── docker-compose.yml
├── CONTRIBUTING.md
└── LICENSE
```

Design choices worth noting:

- **Layered backend.** The HTTP handler is a thin adapter; the router is
  testable in-process without sockets; services own business rules;
  repositories own SQL; statistics and validation are pure functions.
- **SQLite with migrations.** Schema version is tracked in the database and
  upgraded in place. Foreign keys with `ON DELETE CASCADE` keep deletes
  consistent, and `UNIQUE(item_id, evaluator)` makes evaluation submission
  a safe upsert.
- **No build step.** The frontend is served as-is, which keeps the whole
  project runnable from a bare checkout — including inside the Docker
  image, where there is nothing to install.

## Running the tests

```bash
python3 -m unittest discover -s tests -v
```

The suite covers statistics math (including Cohen's kappa edge cases such
as perfect agreement, chance-level agreement, and the single-label case),
import parsing and validation, and the full API end to end against a
temporary database: project/criterion/item CRUD, bulk import with partial
errors, evaluation upserts and cross-project guards, statistics assembly,
CSV/JSON export shape, sample-data idempotency, and cascade deletes.

## Sample data

The bundled dataset is invented example data (no real model outputs, no
personal data): twelve prompt/output pairs in Indonesian and English —
translation, arithmetic, safety, geography, pantun, haiku — some with a
second output for pairwise comparison, plus pre-filled evaluations from
two sample raters so agreement statistics work out of the box.

## About the author

Built by **Muhammad Latif Qolbi**, an AI-assisted web and mobile app
builder and AI analyst from Indonesia. This project was developed with AI
tools as part of that workflow — the same evaluate-the-output discipline
the workbench itself is designed to support: generate, check quality
against a rubric, and ship only what passes.

## License

MIT — see [LICENSE](LICENSE).
