import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import sean_project
import sean_scaffold
import sean_verify
from test_sean_project import sample_blueprint
from web_fixture import BROWSER, write_booking_case


class DeliveryCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "project"
        self.data = sample_blueprint()
        self.assertEqual(sean_project.import_blueprint(self.root, self.data), [])

    def test_init_cannot_reset_existing_blueprint(self):
        _, errors = sean_project.create_project(self.root, "other", "另一个", "web-fullstack")
        self.assertTrue(errors)
        self.assertEqual(sean_project.load_blueprint(self.root), self.data)

    def test_type_and_delivery_must_match_profile(self):
        self.data["type"] = "app"
        self.data["delivery"]["health_url"] = "/missing"
        self.data["delivery"]["start_command"] = "unverified"
        errors = " ".join(sean_project.validate_blueprint(self.root, self.data))
        for key in ("type", "health_url", "start_command"):
            self.assertIn(key, errors)

    def test_actor_must_have_access_and_each_flow_needs_a_case(self):
        self.data["flows"].append({**self.data["flows"][0], "id": "process", "actor": "admin"})
        errors = " ".join(sean_project.validate_blueprint(self.root, self.data))
        self.assertIn("actor", errors)
        self.assertIn("acceptance", errors)

    def test_force_does_not_write_through_link(self):
        outside = self.root.parent / "outside"
        outside.mkdir()
        (self.root / "app").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(sean_scaffold.ScaffoldError):
            sean_scaffold.scaffold(self.root, force=True)
        self.assertEqual(list(outside.iterdir()), [])

    @unittest.skipUnless(BROWSER, "需要 Chrome 或 Chromium")
    def test_delivery_checks_actual_step_list_and_commands(self):
        sean_scaffold.scaffold(self.root)
        write_booking_case(self.root)
        result = sean_verify.verify(self.root)
        self.assertTrue(result["ok"])
        project = result["project"]
        steps = project["verification"]["steps"]
        for invalid in ([], steps[1:], steps + steps, [{**steps[0], "cmd": "echo OK"}, *steps[1:]],
                        [{**steps[0], "required": False, "exit": 1}, *steps[1:]]):
            project["verification"]["steps"] = invalid
            sean_project.save_project(self.root, project)
            self.assertFalse(sean_project.deliver(self.root)["ok"], invalid)

    def test_manual_scaffold_needs_business_acceptance(self):
        sean_scaffold.scaffold(self.root)
        result = sean_verify.verify(self.root)
        self.assertFalse(result["ok"])
        self.assertEqual(result["verification"]["failed"], ["browser"])
        self.assertFalse(sean_project.deliver(self.root)["ok"])

    def test_delivery_rejects_missing_declared_artifact(self):
        self.data["delivery"]["artifacts"] = ["app/rules.py"]
        self.assertEqual(sean_project.import_blueprint(self.root, self.data), [])
        sean_scaffold.scaffold(self.root)
        result = sean_verify.verify(self.root)
        self.assertFalse(result["ok"])
        self.assertIn("app/rules.py", result["project"]["blocked_reason"])

    def test_invalid_artifact_paths_rejected(self):
        for invalid in ["../private", "/outside", "docs/.sean/project.json", ".env", "app/.env"]:
            self.data["delivery"]["artifacts"] = [invalid]
            self.assertTrue(sean_project.validate_blueprint(self.root, self.data), invalid)

    def test_missing_tests_and_empty_smoke_cannot_pass(self):
        sean_scaffold.scaffold(self.root)
        for relative, step in (("tests/test_db.py", "unit"), ("tests/e2e_smoke.py", "e2e")):
            path = self.root / relative
            original = path.read_bytes()
            path.write_text("pass\n", encoding="utf-8")
            result = sean_verify.verify(self.root)
            self.assertFalse(result["ok"], step)
            self.assertIn(step, result["verification"]["failed"])
            path.write_bytes(original)

    def test_mutation_during_verify_blocks_pass(self):
        sean_scaffold.scaffold(self.root)
        original = sean_verify.run_step

        def change_source(root, step):
            result = original(root, step)
            (root / "app/new.py").touch()
            return result

        with patch.object(sean_verify, "run_step", change_source):
            result = sean_verify.verify(self.root)
        self.assertFalse(result["ok"])
        self.assertIn("验收期间代码变化", result["verification"]["failed"])
        self.assertEqual(result["project"]["status"], "BLOCKED")

    @unittest.skipUnless(BROWSER, "需要 Chrome 或 Chromium")
    def test_invalid_blueprint_revokes_previous_delivery(self):
        sean_scaffold.scaffold(self.root)
        write_booking_case(self.root)
        self.assertTrue(sean_verify.verify(self.root)["ok"])
        self.assertTrue(sean_project.deliver(self.root)["ok"])
        sean_project.project_paths(self.root).blueprint.write_text("{", encoding="utf-8")
        result = sean_verify.verify(self.root)
        self.assertFalse(result["ok"])
        project = sean_project.load_project(self.root)
        self.assertEqual(project["status"], "BLOCKED")
        self.assertIsNone(project["delivered_at"])
        self.assertIsNone(project["verification"])
        self.assertFalse(sean_project.deliver(self.root)["ok"])

    def test_profile_override_cannot_switch_to_unverified_steps(self):
        result = sean_verify.verify(self.root, "different")
        self.assertFalse(result["ok"])
        self.assertIn("profile", result["errors"][0])

    @unittest.skipUnless(BROWSER, "需要 Chrome 或 Chromium")
    def test_every_entity_is_exercised_even_with_optional_fields(self):
        extra = {"name": "notes", "label": "备注", "fields": [
            {"name": "checked", "label": "完成", "type": "boolean", "required": False}]}
        self.data["data"]["entities"].insert(0, extra)
        self.assertEqual(sean_project.import_blueprint(self.root, self.data), [])
        sean_scaffold.scaffold(self.root)
        write_booking_case(self.root)
        result = sean_verify.verify(self.root)
        self.assertTrue(result["ok"], result["verification"]["steps"][-1]["output_tail"])
        smoke = next(step for step in result["verification"]["steps"] if step["id"] == "e2e")
        for entity in ("notes", "booking"):
            self.assertIn(entity, smoke["output_tail"])

    def test_command_timeout_missing_executable_and_filtered_environment(self):
        missing = sean_verify.run_step(self.root, {"cmd": ["no-such-sean-program"]})
        self.assertEqual(missing["exit"], 127)
        timeout = sean_verify.run_step(self.root, {
            "cmd": [sys.executable, "-c", "import time; time.sleep(10)"], "timeout": 1})
        self.assertEqual(timeout["exit"], 124)
        with patch.dict(os.environ, {"SEAN_PRIVATE_TEST": "private-value"}):
            result = sean_verify.run_step(self.root, {"cmd": [sys.executable, "-c",
                "import json, os; print(json.dumps(os.getenv('SEAN_PRIVATE_TEST')))"]})
        self.assertIsNone(json.loads(result["output_tail"]))
