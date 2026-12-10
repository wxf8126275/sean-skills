import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
sys.path.insert(0, str(HERE))

import sean_accept  # noqa: E402
from test_sean_gate import GOOD_SPEC, make_doc  # noqa: E402


class AcceptCase(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        req = self.root / "docs" / "requirements" / "2026-12-10-demo.md"
        req.parent.mkdir(parents=True)
        req.write_text(make_doc(), encoding="utf-8")
        spec = self.root / "docs" / "specs" / "2026-12-10-demo.md"
        spec.parent.mkdir(parents=True, exist_ok=True)
        spec.write_text(GOOD_SPEC, encoding="utf-8")

    def tearDown(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def write_state(self, **override) -> None:
        feat = {
            "name": "demo",
            "tasks": [{"id": 1, "status": "done", "tests_passed": 5, "tests_total": 5}],
            "bugs": [],
            "findings": [],
        }
        feat.update(override)
        p = self.root / "docs" / ".sean" / "features" / "demo.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(feat), encoding="utf-8")

    def run_accept(self) -> dict:
        return sean_accept.check_objective(self.root, "demo")

    def status_of(self, res: dict, code: str) -> str:
        return next(c["status"] for c in res["checks"] if c["code"] == code)

    # ---- 正常路径

    def test_all_green(self):
        self.write_state()
        res = self.run_accept()
        self.assertEqual(res["verdict"], "READY_FOR_UAT")
        for code in ("A1", "A2", "A3", "A4", "A5", "A6"):
            self.assertEqual(self.status_of(res, code), "PASS", code)

    def test_no_prototype_warns_not_blocks(self):
        self.write_state()
        res = self.run_accept()
        self.assertEqual(self.status_of(res, "A7"), "WARN")
        self.assertEqual(res["verdict"], "READY_FOR_UAT")

    def test_no_state_skips(self):
        res = self.run_accept()
        self.assertEqual(self.status_of(res, "A3"), "SKIP")
        self.assertEqual(self.status_of(res, "A4"), "SKIP")
        self.assertEqual(res["verdict"], "READY_FOR_UAT")

    # ---- 阻断项

    def test_uncovered_requirement_blocks(self):
        self.write_state()
        spec = self.root / "docs" / "specs" / "2026-12-10-demo.md"
        spec.write_text(GOOD_SPEC.replace("| R-02 | S-01, S-02 | 锁定与成绩 |\n", ""),
                        encoding="utf-8")
        res = self.run_accept()
        self.assertEqual(self.status_of(res, "A2"), "FAIL")
        self.assertEqual(res["verdict"], "NOT_READY")

    def test_unfinished_task_blocks(self):
        self.write_state(tasks=[{"id": 1, "status": "pending"}])
        res = self.run_accept()
        self.assertEqual(self.status_of(res, "A3"), "FAIL")
        self.assertIn("T1(pending)", res["checks"][2]["detail"])

    def test_failed_tests_block(self):
        self.write_state(tasks=[{"id": 1, "status": "done", "tests_passed": 3, "tests_total": 5}])
        res = self.run_accept()
        self.assertEqual(self.status_of(res, "A4"), "FAIL")
        self.assertIn("3/5", res["checks"][3]["detail"])

    def test_no_tests_block(self):
        self.write_state(tasks=[{"id": 1, "status": "done"}])
        res = self.run_accept()
        self.assertEqual(self.status_of(res, "A4"), "FAIL")

    def test_open_bug_blocks(self):
        self.write_state(bugs=[{"id": "B001", "status": "open"}])
        res = self.run_accept()
        self.assertEqual(self.status_of(res, "A5"), "FAIL")

    def test_high_finding_blocks(self):
        self.write_state(findings=[{"id": "F001", "severity": "high", "status": "open"}])
        res = self.run_accept()
        self.assertEqual(self.status_of(res, "A6"), "FAIL")

    def test_low_finding_warns(self):
        self.write_state(findings=[{"id": "F001", "severity": "low", "status": "open"}])
        res = self.run_accept()
        self.assertEqual(self.status_of(res, "A6"), "WARN")
        self.assertEqual(res["verdict"], "READY_FOR_UAT")

    def test_unfrozen_requirement_blocks(self):
        self.write_state()
        req = self.root / "docs" / "requirements" / "2026-12-10-demo.md"
        req.write_text(make_doc(frozen=False), encoding="utf-8")
        res = self.run_accept()
        self.assertEqual(self.status_of(res, "A1"), "FAIL")

    # ---- 输出内容

    def test_manual_steps_extracted(self):
        self.write_state()
        res = self.run_accept()
        # 默认 GOOD_BODY 的验收标准都是 verifiable by test → 无手工步骤
        self.assertEqual(res["manual"], [])

    def test_render_has_human_section(self):
        self.write_state()
        out = sean_accept.render(self.run_accept())
        self.assertIn("逐条确认需求", out)
        self.assertIn("是你要的吗", out)
        self.assertIn("R-01", out)
        self.assertIn("- [ ] **验收通过**", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
