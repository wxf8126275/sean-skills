#!/usr/bin/env python3
"""数据层单测：建表、校验、增删改查、持久化。

运行：python3 -m unittest discover -s tests -p "test_*.py" -q
"""

from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import db  # noqa: E402
from app.schema import SchemaError, validate_entities  # noqa: E402

ENTITIES = validate_entities([{
    "name": "booking",
    "label": "预约",
    "fields": [
        {"name": "pet_name", "label": "宠物名", "type": "text", "required": True},
        {"name": "phone", "label": "电话", "type": "text", "required": True, "unique": True},
        {"name": "appointment_date", "label": "预约日期", "type": "date", "required": True},
        {"name": "visits", "label": "到店次数", "type": "integer", "required": False},
        {"name": "vaccinated", "label": "已免疫", "type": "boolean", "required": False},
    ],
}])


def valid_payload() -> dict:
    return {
        "pet_name": "豆豆",
        "phone": "13800000000",
        "appointment_date": "2026-12-31",
        "visits": 0,
        "vaccinated": True,
    }


class DbCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "app.db"
        self.conn = db.connect(self.db_path)
        db.init_db(self.conn, ENTITIES)
        self.entity = ENTITIES[0]

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()


class TestCreate(DbCase):
    def test_create_returns_record_and_persists(self):
        created = db.create(self.conn, self.entity, valid_payload())
        self.assertEqual(created["pet_name"], "豆豆")
        self.assertEqual(created["vaccinated"], 1)
        self.assertTrue(created["id"])

        other = db.connect(self.db_path)
        try:
            items = db.list_items(other, self.entity)
        finally:
            other.close()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["phone"], "13800000000")

    def test_missing_required_field(self):
        payload = valid_payload()
        payload.pop("phone")
        with self.assertRaisesRegex(db.ValidationError, "电话"):
            db.create(self.conn, self.entity, payload)

    def test_blank_required_text_rejected(self):
        payload = valid_payload()
        payload["pet_name"] = "   "
        with self.assertRaisesRegex(db.ValidationError, "不能为空"):
            db.create(self.conn, self.entity, payload)

    def test_unknown_field_rejected(self):
        payload = valid_payload()
        payload["admin"] = True
        with self.assertRaisesRegex(db.ValidationError, "未知字段"):
            db.create(self.conn, self.entity, payload)

    def test_integer_type_enforced(self):
        payload = valid_payload()
        payload["visits"] = "很多"
        with self.assertRaisesRegex(db.ValidationError, "整数"):
            db.create(self.conn, self.entity, payload)

    def test_date_type_enforced(self):
        payload = valid_payload()
        payload["appointment_date"] = "2026-13-01"
        with self.assertRaisesRegex(db.ValidationError, "日期"):
            db.create(self.conn, self.entity, payload)

    def test_unique_constraint(self):
        db.create(self.conn, self.entity, valid_payload())
        with self.assertRaises(sqlite3.IntegrityError):
            db.create(self.conn, self.entity, valid_payload())


class TestUpdateDelete(DbCase):
    def test_partial_update(self):
        created = db.create(self.conn, self.entity, valid_payload())
        updated = db.update(self.conn, self.entity, created["id"], {"visits": 3})
        self.assertEqual(updated["visits"], 3)
        self.assertEqual(updated["pet_name"], "豆豆")

    def test_update_missing_record(self):
        self.assertIsNone(db.update(self.conn, self.entity, 999, {"visits": 3}))

    def test_delete(self):
        created = db.create(self.conn, self.entity, valid_payload())
        self.assertTrue(db.delete(self.conn, self.entity, created["id"]))
        self.assertFalse(db.delete(self.conn, self.entity, created["id"]))
        self.assertEqual(db.list_items(self.conn, self.entity), [])


class TestSchemaValidation(unittest.TestCase):
    def test_reserved_field_rejected(self):
        with self.assertRaisesRegex(SchemaError, "保留"):
            validate_entities([{"name": "thing", "fields": [
                {"name": "id", "type": "text", "required": True}]}])

    def test_unknown_type_rejected(self):
        with self.assertRaisesRegex(SchemaError, "类型"):
            validate_entities([{"name": "thing", "fields": [
                {"name": "amount", "type": "jsonb", "required": True}]}])


if __name__ == "__main__":
    unittest.main()
