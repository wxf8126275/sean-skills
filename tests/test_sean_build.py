import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from test_sean_project import sample_blueprint
from web_fixture import BOOKING_CASE, BROWSER

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
SDK = Path(os.getenv("ANDROID_HOME") or os.getenv("ANDROID_SDK_ROOT") or "~/Android/Sdk").expanduser()
JDK = all(shutil.which(name) for name in ("java", "javac"))


class BuildCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "项目 with spaces"

    def cli(self, *args, script="sean_build.py", expected=0, stdin=None):
        command = [sys.executable, str(SCRIPTS / script), "--project-root", str(self.root), *args]
        result = subprocess.run(command, text=True, input=stdin, capture_output=True, timeout=60)
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, expected, output[-1600:])
        self.assertNotIn("Traceback", output)
        return output

    def project(self):
        return json.loads((self.root / "docs/.sean/project.json").read_text(encoding="utf-8"))

    def unpack(self):
        directory = self.root.parent / "解压工程"
        with zipfile.ZipFile(self.root / "docs/.sean/delivery.zip") as bundle:
            bundle.extractall(directory)
        self.assertFalse((directory / "docs/.sean").exists())
        return directory

    def test_cli_wont_touch_existing_project_or_unrelated_resume(self):
        self.root.mkdir()
        source = self.root / "index.html"
        source.write_text("原有工程", encoding="utf-8")
        self.assertIn("非空", self.cli("做一个待办清单网站", expected=1))
        self.cli("--resume", expected=1)
        self.assertEqual(list(self.root.iterdir()), [source])
        self.assertEqual(source.read_text(encoding="utf-8"), "原有工程")

    def test_unknown_or_extended_request_does_not_imply_success(self):
        for description in ("做一个待办清单网站，带实时同步", "开发一个 iOS APP", "做个游戏商城"):
            output = self.cli(description, expected=1)
            self.assertIn("--blueprint", output)
            self.assertFalse(self.root.exists())

    def test_build_change_and_resume_do_not_initialize_a_new_or_unmanaged_project(self):
        for args in ((), ("继续",), ("--change", "adjust", "做一个待办清单网站"),
                     ("--example", "todo", "--major"), ("查看进度",)):
            self.cli(*args, expected=1)
            self.assertFalse(self.root.exists())
        self.root.mkdir()
        source = self.root / "app.py"
        source.write_bytes(b"existing")
        self.cli("增加预算管理功能", expected=1)
        self.cli("修复保存失败", "--change", "bug", expected=1)
        self.assertEqual(list(self.root.iterdir()), [source])
        self.assertEqual(source.read_bytes(), b"existing")

    def test_build_finds_project_from_working_subdirectory_but_honors_explicit_target(self):
        self.cli("--example", "todo", "--collab")
        nested = self.root / "docs/project"
        command = [sys.executable, str(SCRIPTS / "sean_build.py"), "增加分类统计"]
        result = subprocess.run(command, cwd=nested, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.project()["workflow"]["changes"][0]["stage"], "plan")
        result = subprocess.run(command + ["--project-root", "."], cwd=nested, capture_output=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.project()["snapshots"]), 1)
        self.assertFalse((nested / "docs").exists())

    def test_scaffold_only_uses_one_project_store_and_preserves_source(self):
        output = self.cli("做一个待办清单网站", "--auto", "--scaffold-only")
        self.assertIn("SCAFFOLDED", output)
        self.assertIsNone(self.project()["verification"])
        self.assertFalse((self.root / 'docs/.sean/state.json').exists())
        self.assertEqual(self.project()['workflow']['mode'], 'auto')
        for path in ("docs/.sean/project.json", "docs/team/onboarding.md", "docs/team/conventions.md",
                     "docs/project/blueprint.md", "tests/acceptance.js", "app/static/app.js"):
            self.assertTrue((self.root / path).is_file(), path)
        self.cli("--example", "pet-booking", expected=1)
        source = self.root / "app/server.py"
        source.write_text("def invalid(", encoding="utf-8")
        result = self.cli("--resume", expected=1)
        self.assertIn("static", result)
        self.assertEqual(self.project()["status"], "BLOCKED")
        self.assertEqual(source.read_text(encoding="utf-8"), "def invalid(")
        self.cli("deliver", script="sean_project.py", expected=1)

    def test_host_can_supply_arbitrary_blueprint_and_business_checks_are_required(self):
        data = sample_blueprint()
        data["name"] = "dog-salon"
        data["title"] = "狗狗沙龙"
        self.cli("--blueprint", "-", "--auto", "--scaffold-only", stdin=json.dumps(data))
        html = (self.root / "app/static/index.html").read_text(encoding="utf-8")
        self.assertIn("狗狗沙龙", html)
        result = self.cli("verify", script="sean_project.py", expected=1)
        self.assertIn("acceptance.js", result)
        self.assertEqual(self.project()["status"], "BLOCKED")
        self.cli("deliver", script="sean_project.py", expected=1)

    def test_bad_blueprint_does_not_create_target(self):
        self.assertIn("缺少", self.cli("--blueprint", "-", stdin="{}", expected=1))
        self.assertFalse(self.root.exists())

    def test_adopt_existing_project_imports_state_without_scaffolding_or_overwriting(self):
        data = sample_blueprint()
        self.root.mkdir(parents=True)
        source = self.root / "server.py"
        source.write_text("original source\n", encoding="utf-8")
        ignore = self.root / ".gitignore"
        ignore.write_text("custom ignore\n", encoding="utf-8")
        self.cli('--blueprint', '-', '--adopt', stdin=json.dumps(data), expected=1)
        self.assertFalse((self.root / 'docs').exists())
        data.update(profile='existing', delivery={
            'start_command': 'python3 server.py', 'artifacts': ['server.py'],
            'checks': [{'cmd': ['python3', '-m', 'unittest'], 'success': 'Ran 2 tests',
                        'cases': [case['id'] for case in data['acceptance']]}]})
        output = self.cli("--blueprint", "-", "--adopt", "--collab",
                          stdin=json.dumps(data))
        self.assertIn("blueprint.md", output)
        self.assertEqual(source.read_text(encoding="utf-8"), "original source\n")
        self.assertEqual(ignore.read_text(encoding="utf-8"), "custom ignore\n")
        project = self.project()
        self.assertTrue(project["build"]["adopted"])
        self.assertTrue(project["build"]["prepared"])
        self.assertFalse(project.get("scaffold"))
        self.assertEqual(project["workflow"]["entry"], "adopted")
        self.assertEqual(project["workflow"]["stages"], ["plan"])
        self.assertFalse((self.root / "app").exists())

    def test_adopt_requires_a_complete_blueprint_and_preserves_unmanaged_project_on_failure(self):
        self.root.mkdir(parents=True)
        source = self.root / "README.md"
        source.write_text("existing project", encoding="utf-8")
        output = self.cli("--adopt", "--collab", expected=1)
        self.assertIn("blueprint", output)
        self.assertEqual(source.read_text(encoding="utf-8"), "existing project")
        self.assertFalse((self.root / "docs").exists())

    def test_render_only_syncs_web_entities_when_requested_and_leaves_db_alone(self):
        self.cli("--example", "todo", "--scaffold-only")
        model = self.root / "app/entities.json"
        source = self.root / "docs/project/blueprint.json"
        db = self.root / "data/app.db"
        db.parent.mkdir()
        db.write_bytes(b"existing data")
        before = model.read_bytes()
        data = json.loads(source.read_text(encoding="utf-8"))
        data["data"]["entities"][0]["fields"].append(
            {"name": "due_date", "label": "到期日", "type": "date", "required": False})
        source.write_text(json.dumps(data), encoding="utf-8")
        self.cli("render", script="sean_project.py")
        self.assertEqual(model.read_bytes(), before)
        self.assertIn("--sync-entities", self.cli("--resume", expected=1))
        result = self.cli("render", "--sync-entities", script="sean_project.py")
        self.assertIn("迁移", result)
        self.assertEqual(json.loads(model.read_text(encoding="utf-8")), data["data"])
        self.assertEqual(db.read_bytes(), b"existing data")
        self.assertIn("到期日", source.with_suffix(".md").read_text(encoding="utf-8"))

    def test_model_sync_rejects_links_and_wrong_profile(self):
        self.cli("--example", "todo", "--scaffold-only")
        model = self.root / "app/entities.json"
        outside = self.root.parent / "unrelated.json"
        model.rename(outside)
        model.symlink_to(outside)
        self.assertIn("符号链接", self.cli("render", "--sync-entities", script="sean_project.py", expected=1))
        self.assertTrue(model.is_symlink())
        self.root = self.root.parent / "android"
        self.cli("--example", "android-todo", "--scaffold-only")
        self.assertIn("web-fullstack", self.cli("render", "--sync-entities", script="sean_project.py", expected=1))
        self.assertFalse((self.root / "app/entities.json").exists())

    def test_resume_ignores_blueprint_without_existing_project_files(self):
        path = self.root / "docs/project/blueprint.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(sample_blueprint()), encoding="utf-8")
        self.cli("--resume", expected=1)
        self.assertFalse((self.root / "docs/.sean").exists())
        self.assertFalse((self.root / "app").exists())

    def test_restoring_checkout_never_regenerates_source_or_tests(self):
        self.cli("--example", "todo", "--scaffold-only")
        shutil.rmtree(self.root / "docs/.sean")
        src = self.root / "app/server.py"
        src.write_text("def incomplete(", encoding="utf-8")
        tests = self.root / "tests/acceptance.js"
        tests.unlink()
        self.assertIn("static", self.cli("--resume", expected=1))
        self.assertEqual(self.project()["status"], "BLOCKED")
        self.assertEqual(src.read_text(encoding="utf-8"), "def incomplete(")
        self.assertFalse(tests.exists())
        self.assertFalse((self.root / "docs/.sean/delivery.zip").exists())

    def test_android_missing_jdk_preserves_scaffold(self):
        with patch.dict(os.environ, {"PATH": ""}):
            self.cli("--example", "android-todo", "--scaffold-only")
            output = self.cli("--resume", expected=1)
        self.assertIn("JDK", output)
        self.assertIn("javac", output)
        self.assertIn("--resume", output)
        self.assertEqual(self.project()["status"], "BLOCKED")
        self.assertTrue((self.root / "app/src/MainActivity.java").is_file())

    @unittest.skipUnless(JDK, "需先运行本地 JVM 用例")
    def test_android_scaffold_and_missing_sdk_are_separate(self):
        self.cli("做一个安卓待办清单APP", "--auto", "--scaffold-only")
        self.assertEqual(self.project()["profile"], "android-java")
        self.assertFalse((self.root / "app/server.py").exists())
        self.assertTrue((self.root / "app/AndroidManifest.xml").is_file())
        with patch.dict(os.environ, {"ANDROID_HOME": str(self.root / "missing-sdk")}):
            self.assertIn("Android SDK", self.cli("--resume", expected=1))
        self.assertEqual(self.project()["status"], "BLOCKED")
        self.cli("deliver", script="sean_project.py", expected=1)

    @unittest.skipUnless(JDK and shutil.which("keytool") and (SDK / "platforms/android-35/android.jar").is_file()
                         and all((SDK / "build-tools/35.0.0" / name).is_file()
                                 for name in ("aapt2", "d8", "zipalign", "apksigner")), "需要 Android SDK 和 JDK")
    def test_android_debug_apk_signature_and_stale_binary(self):
        output = self.cli("--example", "android-todo")
        self.assertIn("BUILT", output)
        self.assertNotIn("DELIVERED", output)
        self.assertNotIn("127.0.0.1", output)
        project = self.project()
        self.assertEqual(project["status"], "BUILT")
        self.assertEqual(project["device_status"], "UNTESTED")
        self.assertEqual(project["verification"]["steps"][0]["cases"], ["A1", "A2", "A3"])
        apk = self.root / "docs/.sean/app-debug.apk"
        with zipfile.ZipFile(apk) as archive:
            self.assertIn("classes.dex", archive.namelist())
        with zipfile.ZipFile(self.root / "docs/.sean/delivery.zip") as bundle:
            self.assertIn("app-debug.apk", bundle.namelist())
            self.assertIn("app/src/MainActivity.java", bundle.namelist())
            self.assertFalse(any(name.endswith((".jks", ".p12")) for name in bundle.namelist()))
            self.assertIn("未验收", bundle.read("DELIVERY.md").decode())
        extracted = self.unpack()
        self.assertEqual((extracted / "app-debug.apk").read_bytes(), apk.read_bytes())
        apk.write_bytes(b"changed")
        self.assertIn("APK", self.cli("deliver", script="sean_project.py", expected=1))
        self.root = extracted
        self.assertIn("BUILT", self.cli("--resume"))
        self.assertIn("*.p12", (self.root / ".gitignore").read_text(encoding="utf-8"))
        self.assertEqual(self.project()["device_status"], "UNTESTED")
        self.assertTrue((self.root / "docs/.sean/app-debug.apk").is_file())

    @unittest.skipUnless(BROWSER, "浏览器集成测试需要 Chrome 或 Chromium")
    def test_web_archive_can_be_verified_without_original_project_state(self):
        self.cli("--example", "pet-booking")
        self.root = self.unpack()
        self.assertIn("DELIVERED", self.cli("--resume"))
        self.assertIn("data/", (self.root / ".gitignore").read_text(encoding="utf-8"))
        self.assertEqual(self.project()["verification"]["steps"][-1]["cases"], ["A1", "A2", "A3"])
        self.assertFalse((self.root / "docs/.sean/state.json").exists())
        self.assertFalse((self.root / "data/app.db").exists())

    def test_missing_browser_blocks_delivery_and_reports_recovery(self):
        with patch.dict(os.environ, {"SEAN_BROWSER": "no-such-sean-browser"}):
            output = self.cli("--example", "todo", expected=1)
        self.assertIn("SEAN_BROWSER", output)
        self.assertIn("--resume", output)
        self.assertEqual(self.project()["status"], "BLOCKED")
        self.assertFalse((self.root / "docs/.sean/delivery.zip").exists())

    def test_single_page_scaffold_reports_unavailable_browser(self):
        with patch.dict(os.environ, {"SEAN_BROWSER": "no-such-sean-browser"}):
            output = self.cli("--example", "todo", "--scaffold-only")
        self.assertIn("原型未走查", output)
        self.assertIn("SEAN_BROWSER", output)

    @unittest.skipUnless(BROWSER, "浏览器集成测试需要 Chrome 或 Chromium")
    def test_custom_blueprint_end_to_end_with_packaged_assets(self):
        data = sample_blueprint()
        data["delivery"]["artifacts"] = ["app/static/prices.json"]
        self.cli("--blueprint", "-", "--auto", "--scaffold-only", stdin=json.dumps(data))
        (self.root / "app/static/prices.json").write_text('{"basic": 35}', encoding="utf-8")
        (self.root / "app/.env").write_text("local only", encoding="utf-8")
        (self.root / "tests/acceptance.js").write_text(BOOKING_CASE, encoding="utf-8")
        self.assertIn("DELIVERED", self.cli("--resume"))
        artifact = self.root / "docs/.sean/delivery.zip"
        with zipfile.ZipFile(artifact) as bundle:
            self.assertIn("app/static/prices.json", bundle.namelist())
            self.assertNotIn("app/.env", bundle.namelist())
        artifact.write_bytes(b"broken")
        self.assertIn("交付包", self.cli("status", script="sean_project.py"))

    @unittest.skipUnless(BROWSER, "浏览器集成测试需要 Chrome 或 Chromium")
    def test_empty_directory_through_browser_delivery_and_resume(self):
        output = self.cli("做一个待办清单网站", "--auto")
        self.assertIn("DELIVERED", output)
        self.assertIn("python3 -m app.server", output)
        project = self.project()
        self.assertEqual(project["status"], "DELIVERED")
        self.assertEqual([item["id"] for item in project["verification"]["steps"]],
                         ["static", "unit", "e2e", "browser"])
        artifact = self.root / "docs/.sean/delivery.zip"
        with zipfile.ZipFile(artifact) as bundle:
            self.assertIn("app/server.py", bundle.namelist())
            self.assertIn("DELIVERY.md", bundle.namelist())
            self.assertIn('A1', bundle.read('HANDOFF.md').decode())
            self.assertFalse(any(name.endswith(".db") for name in bundle.namelist()))
        source = self.root / "app/static/app.js"
        original = source.read_text(encoding="utf-8")
        source.write_text("throw new Error('unavailable')", encoding="utf-8")
        self.cli("deliver", script="sean_project.py", expected=1)
        self.assertIn("browser", self.cli("--resume", expected=1))
        self.assertEqual(self.project()["status"], "BLOCKED")
        source.write_text(original, encoding="utf-8")
        self.assertIn("DELIVERED", self.cli("--resume"))

    @unittest.skipUnless(BROWSER, "浏览器集成测试需要 Chrome 或 Chromium")
    def test_real_booking_workflow_covers_all_blueprint_cases(self):
        self.cli("做一个宠物预约网站，用户可以预约，管理员处理预约", "--auto")
        project = self.project()
        self.assertEqual(project["status"], "DELIVERED")
        browser = project["verification"]["steps"][-1]
        self.assertEqual(browser["id"], "browser")
        self.assertEqual(browser["cases"], ["A1", "A2", "A3"])
        cases = self.root / "tests/acceptance.js"
        cases.write_text("window.scenarios = {};", encoding="utf-8")
        self.assertIn("A1", self.cli("--resume", expected=1))
