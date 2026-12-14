"""实体定义加载与校验。

`app/entities.json` 由 sean 脚手架从项目蓝图生成，是唯一的表结构来源。
不要手工新增实体：先改 docs/project/blueprint.json，再重新生成。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,31}$")
FIELD_TYPES = {"text", "integer", "number", "boolean", "date"}
RESERVED_FIELDS = {"id", "created_at"}


class SchemaError(ValueError):
    """实体定义不合法。"""


def validate_entities(raw: list) -> list[dict]:
    if not isinstance(raw, list) or not raw:
        raise SchemaError("entities 必须是非空数组")
    entities: list[dict] = []
    seen: set[str] = set()
    for entity in raw:
        if not isinstance(entity, dict):
            raise SchemaError("实体必须是对象")
        name = entity.get("name", "")
        if not NAME_RE.match(name):
            raise SchemaError(f"实体名不合法：{name!r}（小写字母开头，允许数字和下划线）")
        if name in seen:
            raise SchemaError(f"实体重复：{name}")
        seen.add(name)
        entities.append({
            "name": name,
            "label": entity.get("label") or name,
            "fields": _validate_fields(name, entity.get("fields")),
        })
    return entities


def _validate_fields(entity: str, raw: object) -> list[dict]:
    if not isinstance(raw, list) or not raw:
        raise SchemaError(f"实体 {entity} 至少需要一个字段")
    fields: list[dict] = []
    seen: set[str] = set()
    for field in raw:
        if not isinstance(field, dict):
            raise SchemaError(f"实体 {entity} 的字段必须是对象")
        name = field.get("name", "")
        if not NAME_RE.match(name) or name in RESERVED_FIELDS:
            raise SchemaError(f"实体 {entity} 的字段名不合法或为保留字：{name!r}")
        if name in seen:
            raise SchemaError(f"实体 {entity} 字段重复：{name}")
        if field.get("type") not in FIELD_TYPES:
            raise SchemaError(f"实体 {entity} 字段 {name} 类型不支持：{field.get('type')!r}")
        seen.add(name)
        fields.append({
            "name": name,
            "label": field.get("label") or name,
            "type": field["type"],
            "required": bool(field.get("required")),
            "unique": bool(field.get("unique")),
        })
    return fields


def load_entities(path: str | Path) -> list[dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    raw = data.get("entities") if isinstance(data, dict) else data
    return validate_entities(raw)


def entity_map(entities: list[dict]) -> dict[str, dict]:
    return {entity["name"]: entity for entity in entities}
