# Contributing

Thanks for your interest in improving the AI Output Evaluation Workbench.

## Ground rules

- **Zero runtime dependencies.** The app must keep running with nothing but
  Python 3.10+ standard library. Please do not add pip packages, CDNs, or
  build steps. Vanilla HTML/CSS/JS only on the frontend.
- **Tests for behaviour changes.** Statistics, validation, import parsing,
  and API behaviour are covered by the `unittest` suite in `tests/`. Add or
  update tests with every functional change.
- **No personal data or secrets** in code, sample data, or tests.

## Development setup

```bash
git clone <your-fork-url>
cd ai-output-evaluation-workbench
python3 -m app            # http://127.0.0.1:8000
```

Useful environment variables: `WORKBENCH_HOST`, `WORKBENCH_PORT`,
`WORKBENCH_DB` (path to the SQLite file).

## Running tests

```bash
python3 -m unittest discover -s tests -v
```

All tests must pass before a pull request is merged. The API tests run
against a temporary database, so they never touch your local data.

## Project layout

- `app/` — backend package (server, API router, services, repositories,
  validation, statistics, sample data). All SQL lives in
  `app/repositories.py`; business rules live in `app/services.py`.
- `static/` — frontend (`index.html`, `app.js`, `styles.css`).
- `tests/` — unit and end-to-end API tests.

## Pull requests

1. Keep changes focused: one feature or fix per pull request.
2. Describe what changed and how you verified it (test output is welcome).
3. Match the existing code style: type hints, docstrings on public
   functions, and `escapeHtml()` for every value rendered in the frontend.

## Reporting issues

Please include your Python version, how you ran the app (directly or via
Docker), and the exact steps that reproduce the problem.
