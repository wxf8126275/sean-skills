#!/usr/bin/env python3
"""项目蓝图、状态与交付门禁单测。

运行：python3 tests/test_sean_project.py
"""

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import sean_project  # noqa: E402


def sample_blueprint() -> dict:
    return {
        "schema_version": 1,
        "name": "pet-booking",
        "title": "宠物预约",
        "type": "web",
        "profile": "web-fullstack",
        "summary": "宠物主人可以预约美容服务，管理员处理预约。",
        "goals": ["用户在线提交预约", "管理员查看并更新预约状态"],
        "roles": [
            {"id": "user", "name": "宠物主人", "description": "提交预约"},
            {"id": "admin", "name": "管理员", "description": "处理预约"},
        ],
        "pages": [
            {"id": "booking", "name": "预约页", "purpose": "提交预约", "roles": ["user"]},
            {"id": "admin", "name": "预约管理", "purpose": "查看与更新状态", "roles": ["admin"]},
        ],
        "flows": [
            {
                "id": "create-booking",
                "name": "创建预约",
                "actor": "user",
                "page": "booking",
                "steps": ["填写预约信息", "提交表单", "看到预约记录"],
                "acceptance": "提交后列表出现该预约",
            }
        ],
        "data": {
            "entities": [
                {
                    "name": "booking",
                    "label": "预约",
                    "fields": [
                        {"name": "pet_name", "label": "宠物名", "type": "text", "required": True},
                        {"name": "owner_phone", "label": "联系电话", "type": "text", "required": True},
                        {"name": "appointment_date", "label": "预约日期", "type": "date", "required": True},
                        {"name": "status", "label": "状态", "type": "text", "required": True},
                    ],
                }
            ]
        },
        "scope": {"in": ["预约创建与查看"], "out": ["在线支付"]},
        "acceptance": [
            {
                "id": "A1",
                "flow": "create-booking",
                "given": "用户在预约页",
                "when": "提交有效预约",
                "then": "列表出现该预约",
            }
        ],
        "delivery": {
            "start_command": "python3 -m app.server --port 8000",
            "health_url": "/healthz",
            "artifacts": ["data/app.db"],
        },
    }


class ProjectCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def import_sample(self, data: dict | None = None) -> list[str]:
        return sean_project.import_blueprint(self.root, copy.deepcopy(data or sample_blueprint()))

    def project(self) -> dict:
        return sean_project.load_project(self.root)


class TestBlueprintValidation(ProjectCase):
    def test_valid_blueprint_passes(self):
        self.assertEqual(self.import_sample(), [])
        self.assertTrue((self.root / "docs/project/blueprint.json").is_file())

    def test_missing_acceptance_fails(self):
        data = sample_blueprint()
        data.pop("acceptance")
        errors = self.import_sample(data)
        self.assertTrue(any("acceptance" in e for e in errors), errors)
        self.assertFalse((self.root / "docs/project/blueprint.json").exists())

    def test_unknown_flow_actor_fails(self):
        data = sample_blueprint()
        data["flows"][0]["actor"] = "ghost"
        errors = self.import_sample(data)
        self.assertTrue(any("actor" in e and "ghost" in e for e in errors), errors)

    def test_flow_page_must_exist(self):
        data = sample_blueprint()
        data["flows"][0]["page"] = "missing-page"
        errors = self.import_sample(data)
        self.assertTrue(any("missing-page" in e for e in errors), errors)

    def test_duplicate_page_ids_fail(self):
        data = sample_blueprint()
        data["pages"].append(copy.deepcopy(data["pages"][0]))
        errors = self.import_sample(data)
        self.assertTrue(any("重复" in e and "booking" in e for e in errors), errors)

    def test_unknown_profile_fails(self):
        data = sample_blueprint()
        data["profile"] = "no-such-profile"
        errors = self.import_sample(data)
        self.assertTrue(any("no-such-profile" in e for e in errors), errors)

    def test_unknown_field_type_fails(self):
        data = sample_blueprint()
        data["data"]["entities"][0]["fields"][0]["type"] = "jsonb"
        errors = self.import_sample(data)
        self.assertTrue(any("jsonb" in e for e in errors), errors)

    def test_acceptance_must_reference_flow(self):
        data = sample_blueprint()
        data["acceptance"][0]["flow"] = "nope"
        errors = self.import_sample(data)
        self.assertTrue(any("nope" in e for e in errors), errors)

    def test_scope_out_cannot_be_empty(self):
        data = sample_blueprint()
        data["scope"]["out"] = []
        errors = self.import_sample(data)
        self.assertTrue(any("scope.out" in e for e in errors), errors)

    def test_reserved_field_name_fails(self):
        data = sample_blueprint()
        data["data"]["entities"][0]["fields"][0]["name"] = "id"
        errors = self.import_sample(data)
        self.assertTrue(any("保留" in e for e in errors), errors)

    def test_import_is_atomic_on_error(self):
        data = sample_blueprint()
        data["pages"] = []
        self.assertTrue(self.import_sample(data))
        self.assertFalse(sean_project.project_paths(self.root).project.exists())


class TestProjectLifecycle(ProjectCase):
    def test_init_creates_skeleton_state_and_markdown(self):
        project, errors = sean_project.create_project(
            self.root, "pet-booking", "宠物预约", "web-fullstack"
        )
        self.assertEqual(errors, [])
        paths = sean_project.project_paths(self.root)
        self.assertTrue(paths.blueprint.exists())
        self.assertTrue(paths.blueprint_md.exists())
        self.assertEqual(project["status"], "DRAFT")
        self.assertEqual(sean_project.status(self.root)["status"], "DRAFT")

    def test_init_rejects_invalid_name(self):
        project, errors = sean_project.create_project(
            self.root, "Bad Name", "宠物预约", "web-fullstack"
        )
        self.assertEqual(project, {})
        self.assertTrue(any("项目名" in e for e in errors), errors)
        self.assertFalse(sean_project.project_paths(self.root).blueprint.exists())

    def test_render_contains_sections(self):
        self.import_sample()
        text = (self.root / "docs/project/blueprint.md").read_text(encoding="utf-8")
        for heading in ("## 目标", "## 角色", "## 页面", "## 核心流程", "## 数据模型", "## 首版范围", "## 验收场景", "## 交付"):
            self.assertIn(heading, text)
        self.assertIn("create-booking", text)

    def test_fingerprint_ignores_state_and_db(self):
        self.import_sample()
        before = sean_project.fingerprint(self.root)
        (self.root / "docs/.sean/project.json").write_text("{}", encoding="utf-8")
        (self.root / "data").mkdir(exist_ok=True)
        (self.root / "data/app.db").write_bytes(b"sqlite")
        self.assertEqual(sean_project.fingerprint(self.root), before)

    def test_fingerprint_changes_on_source(self):
        self.import_sample()
        before = sean_project.fingerprint(self.root)
        (self.root / "app").mkdir()
        (self.root / "app/server.py").write_text("print('hi')\n", encoding="utf-8")
        self.assertNotEqual(sean_project.fingerprint(self.root), before)

    def test_deliver_requires_passing_evidence(self):
        self.import_sample()
        res = sean_project.deliver(self.root)
        self.assertFalse(res["ok"])
        self.assertTrue(any("验收" in e for e in res["errors"]), res["errors"])

    def test_deliver_rejects_stale_evidence(self):
        self.import_sample()
        self._mark_verified()
        (self.root / "app").mkdir()
        (self.root / "app/server.py").write_text("print('changed')\n", encoding="utf-8")
        res = sean_project.deliver(self.root)
        self.assertFalse(res["ok"])
        self.assertTrue(any("过期" in e or "变化" in e for e in res["errors"]), res["errors"])

    def test_deliver_success_and_status(self):
        self.import_sample()
        self._package_inputs()
        self._mark_verified()
        res = sean_project.deliver(self.root)
        self.assertTrue(res["ok"], res)
        project = self.project()
        self.assertEqual(project["status"], "DELIVERED")
        self.assertTrue(project["delivered_at"])
        self.assertFalse(sean_project.status(self.root)["stale"])

    def test_deliver_requires_verified_status(self):
        self.import_sample()
        self._mark_verified()
        project = self.project()
        project["status"] = "DRAFT"
        sean_project.save_project(self.root, project)
        res = sean_project.deliver(self.root)
        self.assertFalse(res["ok"])
        self.assertTrue(any("不可交付" in e for e in res["errors"]), res["errors"])

    def test_status_marks_stale_after_change(self):
        self.import_sample()
        self._mark_verified()
        (self.root / "app").mkdir()
        (self.root / "app/server.py").write_text("print('x')\n", encoding="utf-8")
        st = sean_project.status(self.root)
        self.assertTrue(st["stale"])
        self.assertTrue(st["verification"]["fingerprint"] != st["fingerprint"])

    def test_import_blueprint_revokes_delivered(self):
        self.import_sample()
        self._package_inputs()
        self._mark_verified()
        self.assertTrue(sean_project.deliver(self.root)["ok"])
        self.import_sample()
        self.assertEqual(self.project()["status"], "DRAFT")

    def _package_inputs(self) -> None:
        for directory in ("app", "tests", "tools"):
            (self.root / directory).mkdir()
        for name in ("README.md", "AGENTS.md", "app/server.py", "tests/test_db.py", "tools/check_static.py"):
            (self.root / name).touch()

    def _mark_verified(self) -> None:
        project = self.project()
        project["status"] = "VERIFIED"
        project["verification"] = {
            "run_at": "2026-12-14T00:00:00+00:00",
            "status": "pass",
            "complete": True,
            "profile": "web-fullstack",
            "git_head": None,
            "fingerprint": sean_project.fingerprint(self.root),
            "steps": [
                {"id": step["id"], "cmd": " ".join(step["cmd"]), "exit": 0, "required": True,
                 "duration_s": 0.1, "output_tail": "OK"}
                for step in sean_project.load_profile("web-fullstack")["verify"]
            ],
        }
        project["verification"]["steps"][-1]["cases"] = ["A1"]
        sean_project.save_project(self.root, project)


if __name__ == "__main__":
    unittest.main()
