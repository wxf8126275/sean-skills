"""汇总多条需求：编号重排、来源映射、重新汇总时编号稳定。"""

import re
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import sean_gate  # noqa: E402
import sean_group  # noqa: E402

REQ = """\
# 需求：{name}

> **状态**：IN_PROGRESS
> **创建日期**：{today}
> **定型**：FROZEN
> **确认人**：张三
> **定型时间**：{today}T10:00:00

## Problem

解决 {name} 的问题。

## Behaviors

{behaviors}

## Acceptance Criteria

{criteria}

## Context

- **Non-goals**: {name} 不做导出

## 变更记录
"""


def behaviors(rows):
    return "\n".join(f"- **{rid}** {desc}" for rid, desc in rows)


def criteria(rows):
    return "\n".join(f"- [ ] 验证 {desc} → verifiable by test （{rid}）"
                     for rid, desc in rows)


class GroupCase(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "docs" / "requirements").mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def write_req(self, name, rows):
        today = date.today().isoformat()
        text = REQ.format(name=name, today=today,
                          behaviors=behaviors(rows), criteria=criteria(rows))
        (self.root / "docs" / "requirements" / f"{today}-{name}.md").write_text(
            text, encoding="utf-8")

    def run_group(self, *extra):
        return sean_group.main(
            ["portal", "--from", "login,search", "--project-root", str(self.root),
             "--no-state", *extra])

    def portal(self) -> Path:
        return (self.root / "docs" / "requirements" /
                f"{date.today().isoformat()}-portal.md")

    def ids(self, text=None) -> list[str]:
        body = (text if text is not None else
                self.portal().read_text(encoding="utf-8"))
        sec = sean_gate.split_sections(body)["behaviors"]
        return re.findall(r"R-\d{2}", sec)

    def test_merges_and_renumbers(self):
        self.write_req("login", [("R-01", "登录"), ("R-02", "锁定")])
        self.write_req("search", [("R-01", "搜索")])
        self.assertEqual(self.run_group(), 0)

        text = self.portal().read_text(encoding="utf-8")
        self.assertEqual(self.ids(), ["R-01", "R-02", "R-03"])
        # 来源映射必须能指回去
        self.assertIn("| R-03 | search | R-01 |", text)
        # 验收标准的引用要改写，不能残留 search 自己的 R-01
        ac = sean_gate.split_sections(text)["acceptance criteria"]
        self.assertIn("R-03", ac)

    def test_regroup_keeps_numbers_and_records_void(self):
        self.write_req("login", [("R-01", "登录"), ("R-02", "锁定")])
        self.write_req("search", [("R-01", "搜索")])
        self.assertEqual(self.run_group(), 0)

        # 源需求：删掉「锁定」，新增「审计」
        self.write_req("login", [("R-01", "登录"), ("R-03", "审计")])
        self.write_req("search", [("R-01", "搜索")])
        self.assertEqual(self.run_group("--force"), 0)

        text = self.portal().read_text(encoding="utf-8")
        self.assertEqual(self.ids(), ["R-01", "R-03", "R-04"])
        # 作废的 R-02 留空号，且变更记录里声明了
        self.assertIn("R-02", sean_gate.split_sections(text)["变更记录"])
        res = sean_gate.run_stage(self.root, "portal", "requirement")
        self.assertNotIn("E8", [e["code"] for e in res["errors"]])
        # 空号本身会带一条 W4（已声明作废），不是 FAIL
        self.assertIn(res["verdict"], ("PASS", "WARN"))

    def test_regroup_across_days_keeps_numbers(self):
        """隔天重新汇总：必须覆盖旧汇总文件，编号沿用，不能按新日期另起一份。"""
        self.write_req("login", [("R-01", "登录"), ("R-02", "锁定")])
        self.write_req("search", [("R-01", "搜索")])
        old = (self.root / "docs" / "requirements" / "2026-01-01-portal.md")
        old.write_text(
            "# 需求：portal\n\n## 来源映射\n\n"
            "| 本文件 | 来源需求 | 来源编号 | 条目 |\n|---|---|---|---|\n"
            "| R-01 | login | R-01 | 登录 |\n"
            "| R-02 | login | R-02 | 锁定 |\n"
            "| R-03 | search | R-01 | 搜索 |\n",
            encoding="utf-8")

        self.assertEqual(self.run_group("--force"), 0)

        text = old.read_text(encoding="utf-8")
        self.assertIn("| R-02 | login | R-02 |", text)
        self.assertIn("| R-03 | search | R-01 |", text)
        self.assertNotIn("R-04", text)
        # 不能另建一份今天的汇总文件
        self.assertFalse(self.portal().exists())

    def test_missing_source_is_rejected(self):
        self.write_req("login", [("R-01", "登录")])
        code = sean_group.main(
            ["portal", "--from", "login,ghost", "--project-root", str(self.root),
             "--no-state"])
        self.assertEqual(code, 2)

    def test_existing_without_force_is_rejected(self):
        self.write_req("login", [("R-01", "登录")])
        self.write_req("search", [("R-01", "搜索")])
        self.assertEqual(self.run_group(), 0)
        self.assertEqual(self.run_group(), 2)

    def run_args(self, *argv):
        return sean_group.main([*argv, "--project-root", str(self.root), "--no-state"])

    def summary_sources(self) -> str:
        text = self.portal().read_text(encoding="utf-8")
        m = re.search(r"^> \*\*汇总自\*\*：(.+)$", text, re.M)
        return m.group(1).strip() if m else ""

    def test_all_scans_every_source(self):
        """--all：扫全部需求文件，不手打 --from。"""
        self.write_req("login", [("R-01", "登录")])
        self.write_req("search", [("R-01", "搜索")])
        self.write_req("billing", [("R-01", "出账")])
        self.assertEqual(self.run_args("portal", "--all"), 0)
        self.assertEqual(self.ids(), ["R-01", "R-02", "R-03"])
        self.assertEqual(self.summary_sources(), "billing, login, search")

    def test_all_skips_the_summary_itself(self):
        """--all 重跑时不能把汇总文件当成源需求再纳进来。"""
        self.write_req("login", [("R-01", "登录")])
        self.assertEqual(self.run_args("portal", "--all"), 0)
        self.assertEqual(self.run_args("portal", "--all", "--force"), 0)
        self.assertEqual(self.summary_sources(), "login")
        self.assertEqual(self.ids(), ["R-01"])

    def test_omit_from_reuses_previous_list(self):
        """省略 --from：沿用上次清单，编号不变。"""
        self.write_req("login", [("R-01", "登录"), ("R-02", "锁定")])
        self.write_req("search", [("R-01", "搜索")])
        self.assertEqual(self.run_group(), 0)
        self.assertEqual(self.run_args("portal", "--force"), 0)
        self.assertEqual(self.ids(), ["R-01", "R-02", "R-03"])
        self.assertEqual(self.summary_sources(), "login, search")

    def test_add_appends_new_source(self):
        """--add：在旧清单上追加一条，老编号不动，新条目接在末尾。"""
        self.write_req("login", [("R-01", "登录")])
        self.write_req("search", [("R-01", "搜索")])
        self.assertEqual(self.run_group(), 0)
        self.write_req("billing", [("R-01", "出账")])
        self.assertEqual(self.run_args("portal", "--add", "billing", "--force"), 0)
        self.assertEqual(self.ids(), ["R-01", "R-02", "R-03"])
        self.assertEqual(self.summary_sources(), "login, search, billing")

    def test_omit_from_without_previous_fails(self):
        """没有汇总文件可沿用时，必须给 --from 或 --all。"""
        self.write_req("login", [("R-01", "登录")])
        self.assertEqual(self.run_args("portal", "--force"), 2)

    def test_add_without_previous_fails(self):
        """首次汇总用 --add 无处追加。"""
        self.write_req("login", [("R-01", "登录")])
        self.assertEqual(self.run_args("portal", "--add", "login"), 2)

    def test_all_conflicts_with_from(self):
        self.write_req("login", [("R-01", "登录")])
        self.assertEqual(self.run_args("portal", "--all", "--from", "login"), 2)

    def test_leftover_hint_when_reusing_list(self):
        """复用旧清单时，目录里新出现但未纳入的需求要提示，避免静默漏掉。"""
        import io
        from contextlib import redirect_stdout

        self.write_req("login", [("R-01", "登录")])
        self.assertEqual(self.run_args("portal", "--all"), 0)
        self.write_req("later", [("R-01", "后加的需求")])

        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(self.run_args("portal", "--force"), 0)
        out = buf.getvalue()
        self.assertIn("未纳入的需求: later", out)
        self.assertIn("--add later", out)
        self.assertEqual(self.summary_sources(), "login")

    def test_large_summary_collapses_mapping_output(self):
        """需求多时默认不刷屏：只给摘要，--verbose 才打全量映射。"""
        import io
        from contextlib import redirect_stdout

        for i in range(1, 16):
            self.write_req(f"mod{i:02d}", [("R-01", f"行为 {i}")])

        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(self.run_args("portal", "--all"), 0)
        out = buf.getvalue()
        self.assertIn("共 15 条 R", out)
        self.assertIn("--verbose 可打印", out)
        self.assertNotIn("← mod01 R-01", out)

        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(self.run_args("portal", "--force", "--verbose"), 0)
        self.assertIn("← mod01 R-01", buf.getvalue())

    def test_grouped_requirement_passes_gate(self):
        self.write_req("login", [("R-01", "登录")])
        self.write_req("search", [("R-01", "搜索")])
        self.assertEqual(self.run_group(), 0)
        res = sean_gate.run_stage(self.root, "portal", "requirement")
        self.assertEqual(res["verdict"], "PASS", res["errors"])


if __name__ == "__main__":
    unittest.main()
