"""SQLite 数据访问层。

所有写入都经过 `validate_record`：类型、必填、未知字段在进入 SQL 前被拒绝。
表名与列名来自已校验的实体定义，值一律走参数绑定。
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

SQL_TYPES = {"text": "TEXT", "integer": "INTEGER", "number": "REAL",
             "boolean": "INTEGER", "date": "TEXT"}
MAX_TEXT = 2000


class ValidationError(ValueError):
    """用户输入不合法。"""


def connect(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection, entities: list[dict]) -> None:
    for entity in entities:
        columns = ['"id" INTEGER PRIMARY KEY AUTOINCREMENT',
                   '"created_at" TEXT NOT NULL']
        for field in entity["fields"]:
            column = f'"{field["name"]}" {SQL_TYPES[field["type"]]}'
            if field["required"]:
                column += " NOT NULL"
            if field["unique"]:
                column += " UNIQUE"
            columns.append(column)
        conn.execute(
            f'CREATE TABLE IF NOT EXISTS "{entity["name"]}" ({", ".join(columns)})'
        )
    conn.commit()


def _coerce(field: dict, value: object) -> object:
    name, label, ftype = field["name"], field["label"], field["type"]
    if ftype == "text":
        if not isinstance(value, str):
            raise ValidationError(f"{label}（{name}）必须是文本")
        value = value.strip()
        if len(value) > MAX_TEXT:
            raise ValidationError(f"{label}（{name}）不能超过 {MAX_TEXT} 字")
        if field["required"] and value == "":
            raise ValidationError(f"{label}（{name}）不能为空")
        return value
    if ftype == "integer":
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValidationError(f"{label}（{name}）必须是整数")
        return value
    if ftype == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValidationError(f"{label}（{name}）必须是数字")
        return value
    if ftype == "boolean":
        if not isinstance(value, bool):
            raise ValidationError(f"{label}（{name}）必须是布尔值")
        return int(value)
    if ftype == "date":
        if not isinstance(value, str):
            raise ValidationError(f"{label}（{name}）必须是 YYYY-MM-DD 日期")
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError as exc:
            raise ValidationError(f"{label}（{name}）不是有效日期：{value}") from exc
    raise ValidationError(f"未知字段类型：{ftype}")


def validate_record(entity: dict, payload: object, partial: bool = False) -> dict:
    if not isinstance(payload, dict):
        raise ValidationError("请求体必须是 JSON 对象")
    known = {field["name"] for field in entity["fields"]}
    unknown = sorted(set(payload) - known)
    if unknown:
        raise ValidationError(f"未知字段：{', '.join(unknown)}")
    values: dict = {}
    for field in entity["fields"]:
        if field["name"] in payload:
            values[field["name"]] = _coerce(field, payload[field["name"]])
        elif field["required"] and not partial:
            raise ValidationError(f"缺少必填字段：{field['label']}（{field['name']}）")
    if partial and not values:
        raise ValidationError("没有可更新的字段")
    return values


def _row_to_dict(row: sqlite3.Row) -> dict:
    return {key: row[key] for key in row.keys()}


def create(conn: sqlite3.Connection, entity: dict, payload: object) -> dict:
    values = validate_record(entity, payload)
    values["created_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    columns = ", ".join(f'"{name}"' for name in values)
    placeholders = ", ".join("?" for _ in values)
    cursor = conn.execute(
        f'INSERT INTO "{entity["name"]}" ({columns}) VALUES ({placeholders})', list(values.values()),
    )
    conn.commit()
    return get(conn, entity, cursor.lastrowid)


def list_items(conn: sqlite3.Connection, entity: dict) -> list[dict]:
    rows = conn.execute(f'SELECT * FROM "{entity["name"]}" ORDER BY "id" DESC').fetchall()
    return [_row_to_dict(row) for row in rows]


def get(conn: sqlite3.Connection, entity: dict, item_id: int) -> dict | None:
    row = conn.execute(
        f'SELECT * FROM "{entity["name"]}" WHERE "id" = ?', (item_id,)
    ).fetchone()
    return _row_to_dict(row) if row else None


def update(conn: sqlite3.Connection, entity: dict, item_id: int, payload: object) -> dict | None:
    values = validate_record(entity, payload, partial=True)
    assignments = ", ".join(f'"{name}" = ?' for name in values)
    cursor = conn.execute(
        f'UPDATE "{entity["name"]}" SET {assignments} WHERE "id" = ?',
        [*values.values(), item_id],
    )
    conn.commit()
    return get(conn, entity, item_id) if cursor.rowcount else None


def delete(conn: sqlite3.Connection, entity: dict, item_id: int) -> bool:
    cursor = conn.execute(f'DELETE FROM "{entity["name"]}" WHERE "id" = ?', (item_id,))
    conn.commit()
    return bool(cursor.rowcount)
