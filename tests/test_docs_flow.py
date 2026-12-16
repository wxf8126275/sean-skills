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

    def test_quick_start_uses_build_from_review_to_feedback(self):
        text = self.read('README.md')
        examples = [line for line in text.splitlines() if line.startswith('sean build')]
        self.assertGreaterEqual(len(examples), 5)
        for term in ('Android', '方案通过', '原型通过', '查看进度', '修复'):
            self.assertTrue(any(term in line for line in examples), term)

    def test_only_build_is_advertised(self):
        for path in ('README.md', 'SKILL.md', 'references/cmd-build.md', 'docs/workflow.md'):
            text = self.read(path)
            removed = re.findall(r'(?i)sean (?:start|group|design|proto|plan|run|init|adjust|enhance|bug|redesign)\b', text)
            self.assertEqual(removed, [], path)
            self.assertTrue('已有' in text and '接入' in text, path)
        self.assertIn('version: "6.4.0"', self.read('SKILL.md'))

    def test_cross_role_journeys_are_documented_end_to_end(self):
        for path in ('SKILL.md', 'README.md', 'references/cmd-build.md',
                     'references/navigation.md', 'docs/workflow.md', 'docs/design.md'):
            doc = self.read(path)
            self.assertTrue('journeys' in doc or '业务旅程' in doc, path)
        schema = self.read('schemas/project-blueprint.schema.json')
        self.assertIn('"journeys"', schema)

    def test_interaction_design_and_real_controls_are_documented(self):
        guide = self.read('references/navigation.md')
        for term in ('inline', 'modal', 'drawer', 'page', 'confirm', 'interactions', 'walkthrough',
                     '未保存', '焦点', '重复提交', '失败', '取消', 'behavior_cases', 'demo_cases'):
            self.assertIn(term, guide, term)
        for path in ('SKILL.md', 'references/cmd-build.md'):
            doc = self.read(path)
            for term in ('interactions', 'walkthrough', '实际业务控件'):
                self.assertIn(term, doc, f'{path} 缺少 {term}')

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

    def test_build_documents_supported_profiles_and_evidence(self) -> None:
        for path in ("SKILL.md", "README.md", "references/cmd-build.md", "docs/workflow.md"):
            doc = self.read(path)
            for word in ("sean build", "Android", "Web"):
                self.assertTrue(word in doc, f"{path} 未提到 {word}")
        for path in ("README.md", "references/cmd-build.md"):
            doc = self.read(path)
            for word in ("web-fullstack", "android-java", "--example android-todo", "tests/acceptance.js",
                         "tests/Acceptance.java", "DELIVERED", "BUILT", "UNTESTED"):
                self.assertTrue(word in doc, f"{path} 缺少 {word}")

    def test_generated_web_docs_cover_browser_checks(self) -> None:
        for name in ("README", "AGENTS"):
            doc = self.read(f"profiles/web-fullstack/scaffold/{name}.md.tmpl")
            for word in ("python3 tests/browser_check.py", "tests/acceptance.js", "SEAN_BROWSER"):
                self.assertTrue(word in doc, f"{name} 缺少 {word}")

    def test_unpacked_project_explains_how_to_resume(self) -> None:
        for profile in ("web-fullstack", "android-java"):
            doc = self.read(f"profiles/{profile}/scaffold/README.md.tmpl")
            self.assertIn("sean_build.py", doc)
            self.assertIn("--resume", doc)
            self.assertIn("docs/.sean/delivery.zip", doc)

    def test_host_routes_project_reviews_and_iteration_commands(self):
        guide = self.read('references/cmd-build.md')
        for arg in ('--collab', '--version', '--by', '--allow-case', '--current', '--execute', '--resume',
                    '--auto', '--strict', 'adjust', 'enhance', 'redesign', 'approve', 'rollback',
                    'sean_build_command --change', '--inspect', '--adopt', 'delivery.checks', 'depends_on',
                    'HANDOFF.md', 'progress', '代码评审', '首次接入'):
            self.assertTrue(arg in guide, arg)
        for profile in ('web-fullstack', 'android-java'):
            for name in ('AGENTS', 'README'):
                doc = self.read(f'profiles/{profile}/scaffold/{name}.md.tmpl')
                self.assertTrue('sean build' in doc, profile)
                self.assertFalse('sean adjust' in doc, profile)

    def test_existing_example_uses_project_contract(self):
        import json
        import sys
        sys.path.insert(0, str(ROOT / 'scripts'))
        self.addCleanup(sys.path.pop, 0)
        import sean_project
        data = json.loads(self.read('references/existing-blueprint.json'))
        self.assertEqual(data['profile'], 'existing')
        self.assertFalse(sean_project.validate_blueprint(ROOT, data))

    def test_build_restore_boundaries_are_documented(self):
        guide = self.read('references/cmd-build.md')
        self.assertIn('纯方案恢复不生成源码', guide)
        self.assertIn('状态查询只展示现有资料', guide)
        for profile in ('web-fullstack', 'android-java'):
            readme = self.read(f'profiles/{profile}/scaffold/README.md.tmpl')
            self.assertIn('混有不完整源码的工程会被拒绝恢复', readme)

    def test_spec_template_has_no_orphan_sections(self) -> None:
        """模板里的每一节都必须有消费者（gate / reference / 下游命令）。

        「已知缺口」「交互约束」曾长期存在于模板却无人读取：AI 老老实实填满，
        读者以为它们是规格的一部分。零消费者的节不是无害的，它会制造假的完整性。
        """
        spec = self.read("templates/spec.md")
        consumers = "\n".join(
            [self.read(p) for p in
             ["SKILL.md", "references/cmd-design.md", "references/cmd-plan.md",
              "references/cmd-review.md", "references/cmd-proto.md", "references/cmd-change.md"]]
            + [p.read_text(encoding="utf-8") for p in (ROOT / "scripts").glob("*.py")])
        headings = re.findall(r"^## (.+)$", spec, re.M)
        self.assertTrue(headings, "模板里没有 ## 节")
        for h in headings:
            self.assertIn(h, consumers, f"模板节「{h}」在 SKILL/references/scripts 中无任何消费者")


if __name__ == "__main__":
    unittest.main()
