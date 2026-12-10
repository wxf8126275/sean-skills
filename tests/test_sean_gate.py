#!/usr/bin/env python3
"""sean_gate.py 需求门禁判定单测。

运行：python3 tests/test_sean_gate.py
"""

import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import sean_gate  # noqa: E402


GOOD_BODY = """\
## Behaviors

- **R-01** 用户可用账号+密码登录
- **R-02** 连续错 3 次锁定 5 分钟

## Acceptance Criteria

- [ ] 正确密码可登录 → verifiable by test_login_ok （R-01）
- [ ] 错 3 次后锁定 → verifiable by test_lock （R-02）
"""


def make_doc(frozen: bool = True, confirmed: str = "alice", frozen_at: str = "2026-12-10T10:00:00",
             body: str = GOOD_BODY) -> str:
    head = [
        "# 需求：demo",
        "",
        f"> **状态**：DRAFT",
        "> **创建日期**：2026-12-10",
        f"> **定型**：{'FROZEN' if frozen else 'DRAFT'}",
        f"> **确认人**：{confirmed}",
        f"> **定型时间**：{frozen_at}",
        "",
        "---",
        "",
    ]
    return "\n".join(head) + body


class GateCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "docs" / "requirements").mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def run_gate(self, text: str, feature: str = "demo") -> dict:
        path = self.root / "docs" / "requirements" / f"2026-12-10-{feature}.md"
        path.write_text(text, encoding="utf-8")
        return sean_gate.check(self.root, feature, path)

    def codes(self, res: dict) -> list[str]:
        return [e["code"] for e in res["errors"]] + [w["code"] for w in res["warnings"]]


class TestPass(GateCase):
    def test_frozen_complete_pass(self):
        res = self.run_gate(make_doc())
        self.assertEqual(res["verdict"], "PASS")
        self.assertEqual(res["items"]["total"], 2)
        self.assertTrue(res["items"]["contiguous"])
        self.assertEqual(res["criteria"]["verified"], 2)
        self.assertTrue(res["frozen"])


class TestWarn(GateCase):
    def test_draft_warns_but_not_fail(self):
        res = self.run_gate(make_doc(frozen=False))
        self.assertEqual(res["verdict"], "WARN")
        self.assertIn("W1", self.codes(res))

    def test_single_digit_id_warns(self):
        body = GOOD_BODY.replace("R-01", "R-1").replace("R-02", "R-2")
        res = self.run_gate(make_doc(body=body))
        self.assertIn("W2", self.codes(res))


class TestErrors(GateCase):
    def test_missing_file(self):
        res = sean_gate.check(self.root, "nope", None)
        self.assertEqual(res["verdict"], "FAIL")
        self.assertIn("E1", self.codes(res))

    def test_no_rid(self):
        body = textwrap.dedent("""\
            ## Behaviors

            - 用户可登录
            - 支持锁定

            ## Acceptance Criteria

            - [ ] 可登录 → verifiable by manual （R-01）
            """)
        res = self.run_gate(make_doc(body=body))
        self.assertIn("E3", self.codes(res))

    def test_duplicate_rid(self):
        body = textwrap.dedent("""\
            ## Behaviors

            - **R-01** 甲
            - **R-01** 乙

            ## Acceptance Criteria

            - [ ] 甲 → verifiable by test （R-01）
            """)
        res = self.run_gate(make_doc(body=body))
        self.assertIn("E4", self.codes(res))
        self.assertEqual(res["items"]["duplicated"], ["R-01"])

    def test_gap_rid(self):
        body = textwrap.dedent("""\
            ## Behaviors

            - **R-01** 甲
            - **R-03** 丙

            ## Acceptance Criteria

            - [ ] 甲 → verifiable by test （R-01）
            """)
        res = self.run_gate(make_doc(body=body))
        self.assertIn("E4", self.codes(res))
        self.assertEqual(res["items"]["gaps"], ["R-02"])

    def test_criteria_missing_verifiable(self):
        body = textwrap.dedent("""\
            ## Behaviors

            - **R-01** 甲

            ## Acceptance Criteria

            - [ ] 甲能工作
            """)
        res = self.run_gate(make_doc(body=body))
        self.assertIn("E6", self.codes(res))
        self.assertEqual(res["criteria"]["verified"], 0)

    def test_frozen_without_confirmer(self):
        res = self.run_gate(make_doc(confirmed=""))
        self.assertIn("E7", self.codes(res))

    def test_frozen_without_time(self):
        res = self.run_gate(make_doc(frozen_at=""))
        self.assertIn("E7", self.codes(res))

    def test_empty_behaviors(self):
        body = textwrap.dedent("""\
            ## Behaviors

            ## Acceptance Criteria

            - [ ] 甲 → verifiable by test
            """)
        res = self.run_gate(make_doc(body=body))
        self.assertIn("E2", self.codes(res))

    def test_missing_acceptance_section(self):
        body = textwrap.dedent("""\
            ## Behaviors

            - **R-01** 甲
            """)
        res = self.run_gate(make_doc(body=body))
        self.assertIn("E5", self.codes(res))


class TestLocate(GateCase):
    def test_glob_finds_latest(self):
        p = self.root / "docs" / "requirements" / "2026-12-10-demo.md"
        p.write_text(make_doc(), encoding="utf-8")
        found = sean_gate.locate_requirement(self.root, "demo", None)
        self.assertEqual(found, p)

    def test_state_requirement_used(self):
        p = self.root / "docs" / "requirements" / "2026-12-10-demo.md"
        p.write_text(make_doc(), encoding="utf-8")
        feats = self.root / "docs" / ".sean" / "features"
        feats.mkdir(parents=True)
        (feats / "demo.json").write_text(
            '{"requirement": "docs/requirements/2026-12-10-demo.md"}', encoding="utf-8"
        )
        found = sean_gate.locate_requirement(self.root, "demo", None)
        self.assertEqual(found, p)


class TestExitCode(GateCase):
    def test_exit_zero_on_warn(self):
        p = self.root / "docs" / "requirements" / "2026-12-10-demo.md"
        p.write_text(make_doc(frozen=False), encoding="utf-8")
        self.assertEqual(sean_gate.main(["demo", "--project-root", str(self.root), "--quiet"]), 0)

    def test_exit_one_on_error(self):
        p = self.root / "docs" / "requirements" / "2026-12-10-demo.md"
        p.write_text(make_doc(body="## Behaviors\n\n- 甲\n\n## Acceptance Criteria\n\n- [ ] 甲\n"),
                     encoding="utf-8")
        self.assertEqual(sean_gate.main(["demo", "--project-root", str(self.root), "--quiet"]), 1)


GOOD_SPEC = """\
# 方案：demo

## 方案条目

- **S-01** 登录页（/login）：账号密码表单 + 错误提示 + 锁定倒计时
- **S-02** 成绩页（/grades）：本人成绩列表

## 追溯矩阵

| 需求 | 方案条目 | 覆盖说明 |
|---|---|---|
| R-01 | S-01 | 登录 |
| R-02 | S-01, S-02 | 锁定与成绩 |

## 页面清单

| 页面 | 原型文件 | 覆盖方案 |
|---|---|---|
| 登录 | prototype/demo/login.html | S-01 |
| 成绩 | prototype/demo/grades.html | S-02 |
"""


class TestDesign(GateCase):
    def seed(self, spec: str = GOOD_SPEC, with_proto: bool = True,
             allow_no_proto: bool = False) -> dict:
        req_p = self.root / "docs" / "requirements" / "2026-12-10-demo.md"
        req_p.write_text(make_doc(), encoding="utf-8")
        spec_p = self.root / "docs" / "specs" / "2026-12-10-demo.md"
        spec_p.parent.mkdir(parents=True, exist_ok=True)
        spec_p.write_text(spec, encoding="utf-8")
        if with_proto:
            pd = self.root / "prototype" / "demo"
            pd.mkdir(parents=True, exist_ok=True)
            (pd / "login.html").write_text("<html></html>", encoding="utf-8")
            (pd / "grades.html").write_text("<html></html>", encoding="utf-8")
        return sean_gate.run_stage(self.root, "demo", "design",
                                   allow_no_prototype=allow_no_proto)

    def test_complete_pass(self):
        res = self.seed()
        self.assertEqual(res["verdict"], "PASS")
        self.assertEqual(res["design"]["items"]["total"], 2)
        self.assertEqual(res["design"]["trace"]["uncovered"], [])
        self.assertEqual(len(res["design"]["prototype"]["files"]), 2)

    def test_missing_spec(self):
        res = self.seed(spec="")
        (self.root / "docs" / "specs" / "2026-12-10-demo.md").unlink()
        res = sean_gate.run_stage(self.root, "demo", "design")
        self.assertIn("D1", self.codes(res))

    def test_uncovered_requirement(self):
        spec = GOOD_SPEC.replace("| R-02 | S-01, S-02 | 锁定与成绩 |\n", "")
        res = self.seed(spec=spec)
        self.assertIn("D5", self.codes(res))
        self.assertEqual(res["design"]["trace"]["uncovered"], ["R-02"])

    def test_dangling_sid(self):
        spec = GOOD_SPEC.replace("| R-02 | S-01, S-02 | 锁定与成绩 |",
                                 "| R-02 | S-09 | 锁定 |")
        res = self.seed(spec=spec)
        self.assertIn("D6", self.codes(res))
        self.assertIn("S-09", res["design"]["trace"]["dangling"])

    def test_missing_prototype_is_error(self):
        res = self.seed(with_proto=False)
        self.assertIn("D7", self.codes(res))
        self.assertEqual(res["verdict"], "FAIL")

    def test_missing_prototype_downgraded(self):
        res = self.seed(with_proto=False, allow_no_proto=True)
        self.assertIn("D7", [w["code"] for w in res["warnings"]])
        self.assertEqual(res["verdict"], "WARN")

    def test_sid_gap(self):
        spec = GOOD_SPEC.replace("S-02", "S-03")
        res = self.seed(spec=spec)
        self.assertIn("D3", self.codes(res))
        self.assertEqual(res["design"]["items"]["gaps"], ["S-02"])

    def test_no_trace_section(self):
        spec = "# 方案\n\n## 方案条目\n\n- **S-01** 登录\n"
        res = self.seed(spec=spec)
        self.assertIn("D4", self.codes(res))


if __name__ == "__main__":
    unittest.main(verbosity=2)
