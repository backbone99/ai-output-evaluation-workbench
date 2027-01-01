"""HTTP server built on the Python standard library only.

``http.server.ThreadingHTTPServer`` serves two things:
- the REST API under ``/api/...`` (delegated to :class:`app.api.Router`);
- the static frontend from the ``static/`` directory next to this package.

No third-party packages, no build step: ``python3 -m app`` is enough.
"""

from __future__ import annotations

import mimetypes
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from .api import Router
from .db import DEFAULT_DB_PATH, Database

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
MAX_BODY_BYTES = 10 * 1024 * 1024  # 10 MiB, generous for bulk imports


class WorkbenchHandler(BaseHTTPRequestHandler):
    """Request handler; the router/database are attached by ``make_server``."""

    router: Router  # set on the subclass created in make_server
    server_version = "EvaluationWorkbench/1.0"

    # -- plumbing -----------------------------------------------------------

    def log_message(self, format: str, *args) -> None:  # noqa: A002 - stdlib name
        # Keep stdout readable: one line per request, no timestamps spam.
        print(f"{self.command} {self.path} -> {args[1] if len(args) > 1 else ''}")

    def _read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return b""
        if length > MAX_BODY_BYTES:
            raise ValueError("Request body too large.")
        return self.rfile.read(length)

    def _send(self, status: int, headers: dict[str, str], body: bytes) -> None:
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_json_error(self, status: int, message: str) -> None:
        import json

        body = json.dumps(
            {"error": {"code": "http_error", "message": message}}
        ).encode("utf-8")
        self._send(status, {"Content-Type": "application/json; charset=utf-8"}, body)

    # -- routing ------------------------------------------------------------

    def _handle(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        try:
            if path == "/api" or path.startswith("/api/"):
                raw_path = path + (f"?{parsed.query}" if parsed.query else "")
                status, headers, body = self.router.dispatch(
                    self.command, raw_path, self._read_body()
                )
                self._send(status, headers, body)
                return
            if self.command in ("GET", "HEAD"):
                self._serve_static(path)
                return
            self._send_json_error(405, f"Method {self.command} is not allowed here.")
        except ValueError as exc:
            self._send_json_error(413, str(exc))
        except BrokenPipeError:
            pass
        except Exception as exc:  # pragma: no cover - last-resort guard
            print(f"Unhandled error: {exc!r}")
            try:
                self._send_json_error(500, "Internal server error.")
            except Exception:
                pass

    def _serve_static(self, path: str) -> None:
        relative = "index.html" if path in ("", "/") else path.lstrip("/")
        candidate = (STATIC_DIR / relative).resolve()
        # Path-traversal guard: the resolved file must stay inside static/.
        if STATIC_DIR.resolve() not in candidate.parents and candidate != STATIC_DIR.resolve():
            self._send_json_error(404, "Not found.")
            return
        if not candidate.is_file():
            self._send_json_error(404, "Not found.")
            return
        content_type, _ = mimetypes.guess_type(candidate.name)
        if candidate.suffix in (".html", ".css", ".js"):
            content_type = {
                ".html": "text/html; charset=utf-8",
                ".css": "text/css; charset=utf-8",
                ".js": "text/javascript; charset=utf-8",
            }[candidate.suffix]
        body = candidate.read_bytes()
        self._send(
            200,
            {
                "Content-Type": content_type or "application/octet-stream",
                "Cache-Control": "no-cache",
            },
            body,
        )

    do_GET = _handle
    do_HEAD = _handle
    do_POST = _handle
    do_PUT = _handle
    do_PATCH = _handle
    do_DELETE = _handle


def make_server(host: str, port: int, db: Database) -> ThreadingHTTPServer:
    router = Router(db)

    class Handler(WorkbenchHandler):
        pass

    Handler.router = router
    return ThreadingHTTPServer((host, port), Handler)


def main() -> None:
    host = os.environ.get("WORKBENCH_HOST", "127.0.0.1")
    port = int(os.environ.get("WORKBENCH_PORT", "8000"))
    db = Database(DEFAULT_DB_PATH)
    server = make_server(host, port, db)
    print(f"AI Output Evaluation Workbench listening on http://{host}:{port}")
    print(f"Database: {db.path} (schema v{db.schema_version()})")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
