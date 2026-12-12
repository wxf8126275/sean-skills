"""文档与实现一致性：文档里写的流程，必须与脚本实际支持的一致。

这组测试存在的理由：流程改过之后，最容易腐烂的不是代码，是文档里残留的
「下一步 sean signoff」——它不会报错，只会在下一个人照做时失败。
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REMOVED = ("sean signoff", "sean accept", "sean deliver",
           "design-signoff", "cmd-signoff", "cmd-accept", "cmd-deliver")


class DocFlowCase(unittest.TestCase):

    def read(self, rel: str) -> str:
        return (ROOT / rel).read_text(encoding="utf-8")

    def quick_start(self) -> str:
        text = self.read("README.md")
        blocks = re.findall(r"```bash\n(.*?)```", text, re.S)
        self.assertTrue(blocks, "README 里没有 bash 块")
        for block in blocks:
            if "sean init" in block:
                return block
        self.fail("README 里找不到含 sean init 的快速开始块")

    def test_quick_start_order(self) -> None:
        """快速开始必须是 需求 → 汇总 → 方案 → 拆解 → 执行。"""
        lines = [ln.strip() for ln in self.quick_start().splitlines()]
        order = ["sean start", "sean group", "sean design", "sean plan", "sean run"]
        positions = []
        for cmd in order:
            hits = [i for i, ln in enumerate(lines) if ln.startswith(cmd)]
            self.assertTrue(hits, f"快速开始缺少 {cmd}")
            positions.append(hits[0])
        self.assertEqual(positions, sorted(positions), "快速开始里的命令顺序不对")

    def test_quick_start_drops_removed_commands(self) -> None:
        b = self.quick_start().lower()
        for gone in ("sean signoff", "sean accept", "sean deliver"):
            self.assertNotIn(gone, b, f"快速开始仍提到已移除的 {gone}")

    def test_no_dangling_command_references(self) -> None:
        """任何文档不得再引导用户执行已删除的命令。"""
        for path in list(ROOT.glob("*.md")) + list(ROOT.glob("references/*.md")):
            text = path.read_text(encoding="utf-8").lower()
            for gone in REMOVED:
                self.assertNotIn(gone, text, f"{path.name} 仍引用 {gone}")

    def test_routing_table_files_exist(self) -> None:
        """路由表指向的 reference 必须真实存在。"""
        text = self.read("SKILL.md")
        for ref in set(re.findall(r"`(cmd-[a-z-]+\.md)`", text)):
            self.assertTrue((ROOT / "references" / ref).exists(),
                            f"SKILL.md 指向不存在的 references/{ref}")

    def test_plan_declares_requirement_prerequisite(self) -> None:
        p = self.read("references/cmd-plan.md")
        self.assertIn("--stage requirement", p)
        self.assertIn("产品方案不是前置条件", p)

    def test_design_prototype_is_opt_in(self) -> None:
        """默认不出原型：原型必须是显式 --prototype 才启用。"""
        d = self.read("references/cmd-design.md")
        self.assertIn("--prototype", d)
        self.assertIn("默认不出原型", d)
        self.assertIn("DRAFT", d)

    def test_group_documented(self) -> None:
        g = self.read("references/cmd-group.md")
        self.assertIn("--from", g)
        self.assertIn("编号", g)
        self.assertIn("生成物", g)


if __name__ == "__main__":
    unittest.main()
