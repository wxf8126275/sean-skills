"""零依赖 HTTP 服务：静态前端 + JSON API + SQLite 持久化。

启动：
    python3 -m app.server --port 8000
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import traceback
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from app import db
from app.schema import entity_map, load_entities

MAX_BODY = 1024 * 1024
STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC_FILES = {
    "index.html": "text/html; charset=utf-8",
    "app.js": "application/javascript; charset=utf-8",
    "style.css": "text/css; charset=utf-8",
}


class HttpError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class App:
    def __init__(self, db_path: str, entities_path: str):
        self.db_path = db_path
        self.entities = load_entities(entities_path)
        self.by_name = entity_map(self.entities)
        conn = db.connect(db_path)
        try:
            db.init_db(conn, self.entities)
        finally:
            conn.close()


def make_handler(api: App):
    class Handler(BaseHTTPRequestHandler):
        server_version = "sean-web/1.0"

        def do_GET(self) -> None:  # noqa: N802
            self._dispatch("GET")

        def do_POST(self) -> None:  # noqa: N802
            self._dispatch("POST")

        def do_PATCH(self) -> None:  # noqa: N802
            self._dispatch("PATCH")

        def do_DELETE(self) -> None:  # noqa: N802
            self._dispatch("DELETE")

        def _dispatch(self, method: str) -> None:
            path = urlparse(self.path).path.rstrip("/") or "/"
            try:
                self._route(method, path)
            except HttpError as exc:
                self._json(exc.status, {"error": exc.message})
            except db.ValidationError as exc:
                self._json(400, {"error": str(exc)})
            except sqlite3.IntegrityError:
                self._json(409, {"error": "记录冲突：唯一字段已存在"})
            except Exception:  # 兜底：不向客户端泄露堆栈
                traceback.print_exc(file=sys.stderr)
                self._json(500, {"error": "服务器内部错误"})

        def _route(self, method: str, path: str) -> None:
            if path == "/healthz":
                self._require(method, "GET")
                return self._json(200, {"status": "ok",
                                        "entities": [e["name"] for e in api.entities]})
            if path == "/":
                self._require(method, "GET")
                return self._static("index.html")
            if path.startswith("/static/"):
                self._require(method, "GET")
                return self._static(path[len("/static/"):])
            if path == "/api/meta":
                self._require(method, "GET")
                return self._json(200, {"entities": api.entities})
            if path.startswith("/api/"):
                return self._api(method, path[len("/api/"):].split("/"))
            raise HttpError(404, "页面不存在")

        def _api(self, method: str, parts: list[str]) -> None:
            entity = api.by_name.get(parts[0])
            if entity is None:
                raise HttpError(404, f"未知实体：{parts[0]}")
            if len(parts) == 1:
                if method == "GET":
                    with self._db() as conn:
                        return self._json(200, {"items": db.list_items(conn, entity)})
                if method == "POST":
                    with self._db() as conn:
                        return self._json(201, db.create(conn, entity, self._body()))
                raise HttpError(405, f"{method} 不支持")
            if len(parts) == 2 and parts[1].isdigit():
                item_id = int(parts[1])
                with self._db() as conn:
                    if method == "GET":
                        item = db.get(conn, entity, item_id)
                        if item is None:
                            raise HttpError(404, "记录不存在")
                        return self._json(200, item)
                    if method == "PATCH":
                        item = db.update(conn, entity, item_id, self._body())
                        if item is None:
                            raise HttpError(404, "记录不存在")
                        return self._json(200, item)
                    if method == "DELETE":
                        if not db.delete(conn, entity, item_id):
                            raise HttpError(404, "记录不存在")
                        return self._json(204, None)
                raise HttpError(405, f"{method} 不支持")
            raise HttpError(404, "接口不存在")

        @contextmanager
        def _db(self):
            conn = db.connect(api.db_path)
            try:
                yield conn
            finally:
                conn.close()

        def _body(self):
            ctype = self.headers.get("Content-Type", "")
            if "application/json" not in ctype:
                raise HttpError(415, "Content-Type 必须是 application/json")
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError as exc:
                raise HttpError(400, "Content-Length 不合法") from exc
            if length <= 0:
                raise HttpError(400, "请求体为空")
            if length > MAX_BODY:
                raise HttpError(413, "请求体过大")
            try:
                return json.loads(self.rfile.read(length))
            except json.JSONDecodeError as exc:
                raise HttpError(400, f"JSON 解析失败：{exc.msg}") from exc

        def _require(self, method: str, expected: str) -> None:
            if method != expected:
                raise HttpError(405, f"{method} 不支持")

        def _static(self, name: str) -> None:
            if name not in STATIC_FILES:
                raise HttpError(404, "静态文件不存在")
            body = (STATIC_DIR / name).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", STATIC_FILES[name])
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, payload) -> None:
            if payload is None:
                self.send_response(status)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

    return Handler


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="app.server", description="零依赖 Web 服务")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--db", default="data/app.db")
    parser.add_argument("--entities", default="app/entities.json")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    api = App(args.db, args.entities)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(api))
    server.daemon_threads = True
    print(f"Serving http://{args.host}:{args.port}  (db={args.db})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
