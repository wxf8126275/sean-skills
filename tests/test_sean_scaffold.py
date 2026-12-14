#!/usr/bin/env python3
"""脚手架、验收与黄金路径（空目录 → 可运行网站 → 交付）测试。

运行：python3 tests/test_sean_scaffold.py
"""

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "scripts"))

import sean_project  # noqa: E402
import sean_scaffold  # noqa: E402
import sean_verify  # noqa: E402
from test_sean_project import sample_blueprint  # noqa: E402
from web_fixture import BROWSER, write_booking_case


class ScaffoldCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        sean_project.create_project(self.root, "pet-booking", "宠物预约", "web-fullstack")
        errors = sean_project.import_blueprint(self.root, copy.deepcopy(sample_blueprint()))
        self.assertEqual(errors, [])

    def tearDown(self):
        self.tmp.cleanup()

    def read(self, rel: str) -> str:
        return (self.root / rel).read_text(encoding="utf-8")


class TestScaffold(ScaffoldCase):
    def test_creates_runnable_project(self):
        result = sean_scaffold.scaffold(self.root)
        self.assertGreater(result["files"], 8)
        for rel in ("app/server.py", "app/db.py", "app/schema.py", "app/entities.json",
                    "app/static/index.html", "tests/test_db.py", "tests/e2e_smoke.py",
                    "tools/check_static.py", "README.md", "AGENTS.md", ".gitignore"):
            self.assertTrue((self.root / rel).is_file(), rel)
        entities = json.loads(self.read("app/entities.json"))
        self.assertEqual(entities["entities"][0]["name"], "booking")
        self.assertEqual(sean_project.load_project(self.root)["status"], "SCAFFOLDED")

    def test_refuses_non_empty_directory(self):
        (self.root / "notes.txt").write_text("mine", encoding="utf-8")
        with self.assertRaisesRegex(sean_scaffold.ScaffoldError, "非空"):
            sean_scaffold.scaffold(self.root)
        self.assertFalse((self.root / "app/server.py").exists())

    def test_force_never_overwrites_existing_files(self):
        sean_scaffold.scaffold(self.root)
        (self.root / "app/db.py").write_text("# my business code\n", encoding="utf-8")
        result = sean_scaffold.scaffold(self.root, force=True)
        self.assertEqual(result["files"], 0)
        self.assertIn("app/db.py", result["skipped"])
        self.assertEqual(self.read("app/db.py"), "# my business code\n")

    def test_html_values_are_escaped(self):
        data = copy.deepcopy(sample_blueprint())
        data["title"] = "宠物 <预约>"
        self.assertEqual(sean_project.import_blueprint(self.root, data), [])
        sean_scaffold.scaffold(self.root)
        html = self.read("app/static/index.html")
        self.assertIn("宠物 &lt;预约&gt;", html)
        self.assertNotIn("<title>宠物 <预约></title>", html)

    def test_refuses_invalid_blueprint(self):
        other = Path(self.tmp.name) / "empty"
        other.mkdir()
        sean_project.create_project(other, "x-project", "空项目", "web-fullstack")
        with self.assertRaisesRegex(sean_scaffold.ScaffoldError, "蓝图未通过校验"):
            sean_scaffold.scaffold(other)


class TestGoldenPath(ScaffoldCase):
    def test_environment_requirement_check(self):
        self.assertEqual(sean_verify._requires_errors({"requires": ["python>=3.0"]}), [])
        self.assertTrue(sean_verify._requires_errors({"requires": ["python>=99.0"]}))

    def test_verify_without_scaffold_fails_static(self):
        res = sean_verify.verify(self.root)
        self.assertFalse(res["ok"])
        self.assertIn("static", res["verification"]["failed"])

    @unittest.skipUnless(BROWSER, "需要 Chrome 或 Chromium")
    def test_empty_dir_to_delivered_site(self):
        sean_scaffold.scaffold(self.root)
        write_booking_case(self.root)
        res = sean_verify.verify(self.root)
        self.assertTrue(res["ok"], res.get("verification"))
        verification = res["verification"]
        self.assertTrue(verification["complete"])
        self.assertEqual([step["exit"] for step in verification["steps"]], [0, 0, 0, 0])
        self.assertEqual(verification["steps"][-1]["cases"], ["A1"])
        self.assertTrue(verification["fingerprint"].startswith("sha256:"))

        delivery = sean_project.deliver(self.root)
        self.assertTrue(delivery["ok"], delivery)
        info = sean_project.status(self.root)
        self.assertEqual(info["status"], "DELIVERED")
        self.assertFalse(info["stale"])

        (self.root / "app/server.py").write_text(
            self.read("app/server.py") + "\n# changed after delivery\n", encoding="utf-8"
        )
        self.assertTrue(sean_project.status(self.root)["stale"])
        self.assertFalse(sean_project.deliver(self.root)["ok"])

    def test_verify_failure_blocks_delivery(self):
        sean_scaffold.scaffold(self.root)
        (self.root / "app/server.py").write_text("def broken(\n", encoding="utf-8")
        res = sean_verify.verify(self.root)
        self.assertFalse(res["ok"])
        verification = res["verification"]
        self.assertIn("static", verification["failed"])
        self.assertTrue(any(s["output_tail"] for s in verification["steps"]))
        project = sean_project.load_project(self.root)
        self.assertEqual(project["status"], "BLOCKED")
        self.assertIn("验收失败", project["blocked_reason"])
        self.assertFalse(sean_project.deliver(self.root)["ok"])

    def test_blueprint_entity_drift_blocks_verify(self):
        sean_scaffold.scaffold(self.root)
        data = copy.deepcopy(sample_blueprint())
        data["data"]["entities"][0]["fields"][0]["label"] = "宠物昵称"
        self.assertEqual(sean_project.import_blueprint(self.root, data), [])
        res = sean_verify.verify(self.root)
        self.assertFalse(res["ok"])
        self.assertIn("不一致", res["errors"][0])
        self.assertEqual(sean_project.load_project(self.root)["status"], "BLOCKED")

    def test_partial_evidence_cannot_deliver(self):
        project = sean_project.load_project(self.root)
        project["status"] = "VERIFIED"
        project["verification"] = {
            "run_at": "2026-12-14T00:00:00+00:00",
            "status": "pass",
            "complete": False,
            "fingerprint": sean_project.fingerprint(self.root),
            "steps": [],
        }
        sean_project.save_project(self.root, project)
        res = sean_project.deliver(self.root)
        self.assertFalse(res["ok"])
        self.assertTrue(any("不完整" in e for e in res["errors"]), res["errors"])


if __name__ == "__main__":
    unittest.main()
