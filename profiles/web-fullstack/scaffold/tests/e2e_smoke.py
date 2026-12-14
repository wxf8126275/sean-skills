#!/usr/bin/env python3
"""真实进程端到端：启动服务 → HTTP 写入 → 重启 → 数据仍在 → 非法输入被拒。

本步骤测试 HTTP 接口和持久化，页面操作由 browser_check.py 验证。
运行：python3 tests/e2e_smoke.py
"""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
START_TIMEOUT = 10


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def call(base: str, method: str, path: str, payload=None):
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(base + path, data=data, method=method)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            body = response.read()
            return response.status, _decode(response.headers.get("Content-Type", ""), body)
    except urllib.error.HTTPError as exc:
        return exc.code, _decode(exc.headers.get("Content-Type", ""), exc.read())


def _decode(content_type: str, body: bytes):
    if not body:
        return None
    if "json" in content_type:
        return json.loads(body)
    return body.decode("utf-8", "replace")


def start_server(port: int, db_path: Path, log_path: Path):
    log = log_path.open("wb")
    proc = subprocess.Popen(
        [sys.executable, "-m", "app.server", "--port", str(port), "--db", str(db_path)],
        cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
    )
    return proc, log


def stop_server(proc, log) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
    log.close()


def wait_until_ready(base: str, proc, log_path: Path) -> None:
    deadline = time.time() + START_TIMEOUT
    while time.time() < deadline:
        if proc.poll() is not None:
            tail = log_path.read_text(encoding="utf-8", errors="replace")[-2000:]
            raise SystemExit(f"服务提前退出 ({proc.returncode})：\n{tail}")
        try:
            status, _ = call(base, "GET", "/healthz")
            if status == 200:
                return
        except (urllib.error.URLError, OSError):
            time.sleep(0.1)
    raise SystemExit("服务启动超时")


def payload_for(entity: dict) -> dict:
    payload = {}
    for field in entity["fields"]:
        if field["type"] == "text":
            payload[field["name"]] = field["label"] + "-测试"
        elif field["type"] == "integer":
            payload[field["name"]] = 3
        elif field["type"] == "number":
            payload[field["name"]] = 1.5
        elif field["type"] == "boolean":
            payload[field["name"]] = True
        elif field["type"] == "date":
            payload[field["name"]] = "2026-12-31"
    return payload


def check(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit("E2E FAIL: " + message)


@contextmanager
def running_server(directory: Path):
    log_path = directory / "server.log"
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    proc, log = start_server(port, directory / "app.db", log_path)
    try:
        wait_until_ready(base, proc, log_path)
        yield base
    finally:
        stop_server(proc, log)


def exercise(base: str, entity: dict) -> tuple[str, dict]:
    path = f"/api/{entity['name']}"
    payload = payload_for(entity)
    status, created = call(base, "POST", path, payload)
    check(status == 201, f"{path} 创建失败 {status} {created}")
    status, listing = call(base, "GET", path)
    check(status == 200 and created in listing["items"], f"{path} 创建后列表中没有记录")
    detail = f"{path}/{created['id']}"
    field = entity["fields"][0]
    changed = {"text": "已更新", "integer": 5, "number": 2.5, "date": "2027-02-02", "boolean": False}
    value = changed[field["type"]]
    status, updated = call(base, "PATCH", detail, {field["name"]: value})
    check(status == 200 and updated[field["name"]] == value, f"{detail} 更新失败")
    status, error = call(base, "POST", path, {"id": 123})
    check(status == 400 and "error" in error, f"{path} 未拒绝非法字段")
    status, response = call(base, "POST", path, {})
    if any(item["required"] for item in entity["fields"]):
        check(status == 400 and "error" in response, f"{path} 未拒绝缺少必填字段的记录")
    else:
        check(status == 201, f"{path} 无必填字段时应能保存空记录")
    return detail, updated


def main() -> int:
    entities = json.loads((ROOT / "app/entities.json").read_text(encoding="utf-8"))["entities"]
    check(bool(entities), "entities.json 为空")
    with tempfile.TemporaryDirectory() as tmp:
        with running_server(Path(tmp)) as base:
            for path in ("/", "/static/app.js", "/static/style.css"):
                status, body = call(base, "GET", path)
                check(status == 200 and body, f"{path} 资源不可用")
            status, meta = call(base, "GET", "/api/meta")
            check(status == 200 and [item["name"] for item in meta["entities"]] ==
                  [item["name"] for item in entities], "meta 不正确")
            records = [exercise(base, entity) for entity in entities]
        with running_server(Path(tmp)) as base:
            for detail, record in records:
                check(call(base, "GET", detail) == (200, record), f"{detail} 重启后数据丢失")
                check(call(base, "DELETE", detail)[0] == 204, f"{detail} 删除失败")
                check(call(base, "GET", detail)[0] == 404, f"{detail} 删除后仍可读取")
    print("E2E OK:", ", ".join(entity["name"] for entity in entities))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
