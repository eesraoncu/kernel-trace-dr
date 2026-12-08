"""Kernel Trace Doctor web UI: timeline of the trace with the problem highlighted, and a
question box answered by the local model.

    python -m interfaces.web              # http://127.0.0.1:8765
    python -m interfaces.web --port 9000

Standard library only. Listens on 127.0.0.1 by default: the UI can run programs on the
QNX target (capture), so do not expose it to a network. Traces are addressed by their name
in traces/ only, never by a path.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from capture import CaptureError

from .. import service

STATIC = Path(__file__).resolve().parent / "static"


class BadRequest(Exception):
    pass


def _trace(name: str | None) -> str:
    known = {t["name"] for t in service.list_traces()}
    if not name or name not in known:
        raise BadRequest(f"unknown trace: {name!r}")
    return name


def _program(name: str | None) -> str:
    if not name or not all(c.isalnum() or c in "_-." for c in name) or name.startswith("."):
        raise BadRequest(f"bad program name: {name!r}")
    return name


def handle_get(path: str, q: dict) -> object:
    one = lambda k, d=None: q.get(k, [d])[0]  # noqa: E731
    if path == "/api/traces":
        return service.list_traces()
    if path == "/api/status":
        return service.target_status()
    if path == "/api/analyze":
        return service.analyze(_trace(one("trace")))
    if path == "/api/timeline":
        return service.timeline(_trace(one("trace")))
    if path == "/api/events":
        ids = [int(x) for x in (one("ids", "") or "").split(",") if x.strip().isdigit()]
        return service.events(_trace(one("trace")), ids)
    raise FileNotFoundError(path)


def handle_post(path: str, body: dict) -> object:
    if path == "/api/explain":
        return service.explain(_trace(body.get("trace")), body.get("finding"), body.get("lang", "en"),
                               use_llm=body.get("llm", True))
    if path == "/api/ask":
        question = str(body.get("question", "")).strip()[:500]
        if not question:
            raise BadRequest("empty question")
        return service.ask(_trace(body.get("trace")), question, body.get("lang", "en"))
    if path == "/api/compare":
        return service.compare(_trace(body.get("before")), _trace(body.get("after")))
    if path == "/api/capture":
        mode = body.get("mode", "self")
        if mode not in ("self", "duration"):
            raise BadRequest("mode must be self or duration")
        res = service.capture(_program(body.get("program")), mode=mode,
                              seconds=min(float(body.get("seconds", 1.0)), 30.0))
        res["name"] = Path(res["kev"]).stem
        return res
    raise FileNotFoundError(path)


class Handler(BaseHTTPRequestHandler):
    server_version = "ktd-web/1.0"

    def log_message(self, fmt, *args):  # quieter console
        if "/api/" in (args[0] if args else ""):
            super().log_message(fmt, *args)

    def _send(self, code: int, payload: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(payload)

    def _json(self, code: int, obj) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _api(self, fn) -> None:
        try:
            self._json(200, fn())
        except BadRequest as exc:
            self._json(400, {"error": str(exc)})
        except FileNotFoundError as exc:
            self._json(404, {"error": f"not found: {exc}"})
        except CaptureError as exc:
            self._json(502, {"error": f"QNX target: {exc}"})
        except Exception as exc:  # noqa: BLE001 - report, keep serving
            traceback.print_exc()
            self._json(500, {"error": f"{type(exc).__name__}: {exc}"})

    def do_GET(self):  # noqa: N802
        url = urlparse(self.path)
        if url.path.startswith("/api/"):
            return self._api(lambda: handle_get(url.path, parse_qs(url.query)))
        name = "index.html" if url.path in ("/", "") else url.path.lstrip("/")
        file = (STATIC / name).resolve()
        if STATIC not in file.parents or not file.is_file():
            return self._send(404, b"not found", "text/plain")
        ctype = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        self._send(200, file.read_bytes(), ctype)

    def do_POST(self):  # noqa: N802
        url = urlparse(self.path)
        if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            return self._json(415, {"error": "send application/json"})
        length = min(int(self.headers.get("Content-Length") or 0), 64 * 1024)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._json(400, {"error": "invalid JSON"})
        self._api(lambda: handle_post(url.path, body if isinstance(body, dict) else {}))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m interfaces.web", description=__doc__.splitlines()[0])
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args(argv)
    httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Kernel Trace Doctor web UI: http://{args.host}:{args.port}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
