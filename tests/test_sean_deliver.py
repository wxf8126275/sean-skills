import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
sys.path.insert(0, str(HERE))

import sean_deliver  # noqa: E402
from test_sean_gate import GOOD_SPEC, make_doc  # noqa: E402

ACCEPT_TEMPLATE = """# 验收单：demo

> **客观项结论**：**{verdict}**

## 二、逐条确认需求（只有你能判）

| 编号 | 需求 | 是你要的吗 |
|---|---|---|
| R-01 | 登录 | [ ] 是 &nbsp; [ ] 否 |

## 五、结论

- [{mark}] **验收通过** —— 可以交付
- [ ] **不通过**，原因：______________________
"""


class DeliverCase(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        req = self.root / "docs" / "requirements" / "2026-12-10-demo.md"
        req.parent.mkdir(parents=True)
        req.write_text(make_doc(), encoding="utf-8")
        spec = self.root / "docs" / "specs" / "2026-12-10-demo.md"
        spec.parent.mkdir(parents=True, exist_ok=True)
        spec.write_text(GOOD_SPEC, encoding="utf-8")

        state = self.root / "docs" / ".sean" / "features" / "demo.json"
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text(json.dumps({
            "name": "demo",
            "tasks": [{"id": 1, "status": "done", "tests_passed": 5, "tests_total": 5}],
            "bugs": [],
            "findings": [],
        }), encoding="utf-8")

    def tearDown(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def write_acceptance(self, mark: str = " ", verdict: str = "READY_FOR_UAT") -> Path:
        p = self.root / "docs" / "acceptance" / "2026-12-10-demo.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(ACCEPT_TEMPLATE.format(mark=mark, verdict=verdict), encoding="utf-8")
        return p

    def build(self) -> dict:
        return sean_deliver.build(self.root, "demo")

    def run_cli(self, *extra: str) -> int:
        return sean_deliver.main(["demo", "--project-root", str(self.root), *extra])

    # ---- 门禁

    def test_no_acceptance_refuses_write(self):
        res = self.build()
        self.assertEqual(res["verdict"], "NOT_ACCEPTED")
        self.assertFalse(res["accepted"])
        self.assertNotEqual(self.run_cli("--write"), 0)
        self.assertFalse((self.root / "docs" / "deliveries").exists())

    def test_unsigned_acceptance_refuses_write(self):
        self.write_acceptance(mark=" ")
        self.assertNotEqual(self.run_cli("--write"), 0)

    def test_signed_acceptance_allows_write(self):
        self.write_acceptance(mark="x")
        self.assertEqual(self.run_cli("--write"), 0)
        out = self.root / "docs" / "deliveries" / f"{sean_deliver.build(self.root, 'demo')['date']}-demo.md"
        self.assertTrue(out.exists())
        self.assertIn("已签字通过", out.read_text(encoding="utf-8"))

    def test_force_preview_without_signature(self):
        self.assertEqual(self.run_cli("--write", "--force"), 0)
        self.assertTrue((self.root / "docs" / "deliveries").is_dir())

    def test_blocker_overrides_signature(self):
        self.write_acceptance(mark="x")
        state = self.root / "docs" / ".sean" / "features" / "demo.json"
        state.write_text(json.dumps({
            "tasks": [{"id": 1, "status": "done", "tests_passed": 3, "tests_total": 5}],
            "bugs": [], "findings": [],
        }), encoding="utf-8")
        res = self.build()
        self.assertEqual(res["verdict"], "NOT_ACCEPTED")
        self.assertEqual(len(res["blockers"]), 1)

    # ---- 内容

    def test_trace_rendered(self):
        self.write_acceptance(mark="x")
        out = sean_deliver.render(self.build())
        self.assertIn("| R-01 | 用户可用账号+密码登录 | S-01 |", out)
        self.assertIn("| R-02 | 连续错 3 次锁定 5 分钟 | S-01, S-02 |", out)

    def test_spec_items_rendered(self):
        self.write_acceptance(mark="x")
        out = sean_deliver.render(self.build())
        self.assertIn("**S-01** 登录页", out)

    def test_ai_todos_present(self):
        self.write_acceptance(mark="x")
        out = sean_deliver.render(self.build())
        self.assertEqual(out.count(sean_deliver.TODO), 3)
        self.assertIn("怎么运行", out)
        self.assertIn("已知限制", out)
        self.assertIn("后续建议", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
