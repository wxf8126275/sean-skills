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
        self.assertIn("E8", self.codes(res))
        self.assertEqual(res["items"]["gaps"], ["R-02"])

    def test_gap_rid_declared_in_change_log_is_allowed(self):
        """删除需求条目后留空号是合法的——只要在变更记录里声明作废。"""
        body = textwrap.dedent("""\
            ## Behaviors

            - **R-01** 甲
            - **R-03** 丙

            ## Acceptance Criteria

            - [ ] 甲 → verifiable by test （R-01）

            ## 变更记录

            - 2026-12-11 / 张三 / R-02 作废 / 客户取消锁定 / 影响 S-02
            """)
        res = self.run_gate(make_doc(body=body))
        self.assertNotIn("E8", self.codes(res))
        self.assertIn("W4", self.codes(res))
        self.assertNotEqual(res["verdict"], "FAIL")

    def test_change_log_malformed(self):
        """变更记录必须可追溯：日期 / 谁 / 改了什么 / 为什么 / 影响哪些 R。"""
        body = textwrap.dedent("""\
            ## Behaviors

            - **R-01** 甲

            ## Acceptance Criteria

            - [ ] 甲 → verifiable by test （R-01）

            ## 变更记录

            - 改了下锁定时间
            """)
        res = self.run_gate(make_doc(body=body))
        self.assertIn("E9", self.codes(res))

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


DRAFT_HEADER = """\
> **状态**：DRAFT
> **确认人**：
> **确认时间**：
"""

GOOD_SPEC = """\
# 方案：demo

""" + DRAFT_HEADER + """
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

## 页面规格

### 登录页 `prototype/demo/login.html`

- **路径**：/login
- **字段**：账号 input、密码 password、登录按钮
- **动作**：登录成功跳 grades.html；失败显示错误条
- **空态**：—

### 成绩页 `prototype/demo/grades.html`

- **路径**：/grades
- **字段**：成绩表格（课程 / 分数 / 排名）
- **动作**：点击行展开明细
- **空态**：暂无成绩

## 规则与边界用例

| 用例 | 输入 | 期望结果 | 对应规则 |
|---|---|---|---|
| G-01 | 连续失败 5 次 | 账号锁定 300 秒 | S-01 |

## 假设

| 编号 | 假设内容 | 依据 | 若不成立的影响 | 阻塞 |
|---|---|---|---|---|
| A-01 | 锁定时长固定 300 秒 | 需求未给配置项 | 需增加配置字段 | S-01 |

## 开放问题

| 编号 | 问题 | 建议默认值 | 待谁定 |
|---|---|---|---|
| Q-01 | 锁定是否按角色区分 | 不区分 | 产品 |

## 最可能错的地方

| 编号 | 我可能错在哪 | 若成立，要改哪些 |
|---|---|---|
| W-01 | 锁定时长我按 300 秒固定 | S-01 |

## 非目标

不做移动端适配。
"""


def drop_sections(spec: str, *names: str) -> str:
    """删掉指定的 `##` 节，保留其余各节。

    用 `split("## X")[0]` 截取会把 X 之后的节一并砍掉，
    于是测试失败的原因可能来自完全不相关的门禁（例如假定 D14 缺节只 warn）。
    """
    kept: list[str] = []
    skipping = False
    for line in spec.splitlines():
        if line.startswith("## "):
            skipping = line[3:].strip() in names
        if not skipping:
            kept.append(line)
    return "\n".join(kept) + "\n"


def make_thick_page(title: str = "登录", rows: int = 6, bindings: int = 2,
                    inputs: int = 0, fill: int = 140) -> str:
    """生成一页够厚的原型：用于验证 D9/D10/D11 的合格线。"""
    trs = "\n".join(f'<tr><td>行{i}</td><td>值{i}</td></tr>' for i in range(rows))
    ins = "\n".join(f'<input name="f{i}" placeholder="字段{i}">' for i in range(inputs))
    filler = "\n".join(f'<p class="note">说明文本 {i}</p>' for i in range(fill))
    btns = "\n".join(f'<button id="b{i}">按钮{i}</button>' for i in range(bindings))
    binds = "\n".join(
        f"document.getElementById('b{i}').addEventListener('click',function(){{}});"
        for i in range(bindings))
    return (f'<!DOCTYPE html>\n<html><head><style>body{{margin:0}}</style></head>\n'
            f'<body>\n<h1>{title}</h1>\n<table>{trs}</table>\n{ins}\n{filler}\n'
            f'{btns}\n<script>\n{binds}\n</script>\n</body></html>\n')


class TestDesign(GateCase):
    def seed(self, spec: str = GOOD_SPEC, with_proto: bool = True,
             allow_no_proto: bool = False, page: str | None = None) -> dict:
        req_p = self.root / "docs" / "requirements" / "2026-12-10-demo.md"
        req_p.write_text(make_doc(), encoding="utf-8")
        spec_p = self.root / "docs" / "specs" / "2026-12-10-demo.md"
        spec_p.parent.mkdir(parents=True, exist_ok=True)
        spec_p.write_text(spec, encoding="utf-8")
        if with_proto:
            pd = self.root / "prototype" / "demo"
            pd.mkdir(parents=True, exist_ok=True)
            body = page if page is not None else make_thick_page()
            (pd / "login.html").write_text(body, encoding="utf-8")
            (pd / "grades.html").write_text(make_thick_page("成绩"), encoding="utf-8")
        return sean_gate.run_stage(self.root, "demo", "design",
                                   allow_no_prototype=allow_no_proto)

    def test_complete_pass(self):
        res = self.seed()
        self.assertEqual(res["verdict"], "PASS")
        self.assertEqual(res["design"]["items"]["total"], 2)
        self.assertEqual(res["design"]["trace"]["uncovered"], [])
        self.assertEqual(len(res["design"]["prototype"]["files"]), 2)

    def test_thin_prototype_is_error(self):
        """骨架页（行数不足）必须被拦住——ztools-kaoshi4 的命门。"""
        res = self.seed(page="<html><body><h1>登录</h1><button>走</button></body></html>")
        self.assertIn("D9", self.codes(res))

    def test_no_data_density_is_error(self):
        """没有表格行/表单/列表的页面=空壳。"""
        page = make_thick_page(rows=0, inputs=0, bindings=3)
        res = self.seed(page=page)
        self.assertIn("D10", self.codes(res))

    def test_no_interaction_is_error(self):
        """按钮没有事件绑定=点了没反应。"""
        page = make_thick_page(bindings=0, rows=6)
        res = self.seed(page=page)
        self.assertIn("D11", self.codes(res))

    def test_no_prototype_is_allowed(self):
        """原型是可选项：不出原型时缺原型/缺页面规格降级为 warn，不阻断。"""
        spec = drop_sections(GOOD_SPEC, "页面规格")
        res = self.seed(spec=spec, with_proto=False, allow_no_proto=True)
        self.assertIn("D8", [w["code"] for w in res["warnings"]])
        self.assertNotIn("D8", [e["code"] for e in res["errors"]])
        self.assertNotEqual(res["verdict"], "FAIL", self.codes(res))

    def test_missing_page_spec_is_error(self):
        """缺「页面规格」节：原型只能靠猜。"""
        spec = drop_sections(GOOD_SPEC, "页面规格")
        res = self.seed(spec=spec)
        self.assertIn("D8", self.codes(res))

    def test_page_spec_without_fields_is_error(self):
        """页面规格里没写字段清单。"""
        spec = GOOD_SPEC.replace("- **字段**：账号 input、密码 password、登录按钮",
                                 "- 账号密码登录")
        res = self.seed(spec=spec)
        self.assertIn("D8", self.codes(res))

    def test_page_listed_without_spec_is_error(self):
        """清单登记了页面但没写规格——ztools-kaoshi「32 个页面规格」实际缺 3 页的同类问题。"""
        spec = GOOD_SPEC.replace(
            "| 成绩 | prototype/demo/grades.html | S-02 |",
            "| 成绩 | prototype/demo/grades.html | S-02 |\n"
            "| 设置 | prototype/demo/settings.html | S-02 |")
        res = self.seed(spec=spec)
        self.assertIn("D12", self.codes(res))

    def test_spec_without_page_list_entry_is_error(self):
        """有规格块但清单没登记：覆盖统计会漏掉它。"""
        spec = GOOD_SPEC.replace(
            "### 成绩页 `prototype/demo/grades.html`",
            "### 设置页 `prototype/demo/settings.html`\n\n"
            "- **字段**：开关\n- **动作**：切换后保存\n\n"
            "### 成绩页 `prototype/demo/grades.html`")
        res = self.seed(spec=spec, with_proto=True)
        self.assertIn("D12", self.codes(res))

    def test_page_list_consistency_still_checked_without_prototype(self):
        """默认不出原型时，清单 ↔ 规格 比对仍生效：两者都在文档里，与画不画原型无关。"""
        spec = GOOD_SPEC.replace(
            "| 成绩 | prototype/demo/grades.html | S-02 |",
            "| 成绩 | prototype/demo/grades.html | S-02 |\n"
            "| 设置 | prototype/demo/settings.html | S-02 |")
        res = self.seed(spec=spec, with_proto=False, allow_no_proto=True)
        self.assertIn("D12", self.codes(res))

    def test_missing_page_list_is_error(self):
        """删掉「页面清单」节不能关掉 D12：锚点缺失本身就是缺陷。"""
        spec = drop_sections(GOOD_SPEC, "页面清单")
        res = self.seed(spec=spec)
        self.assertIn("D12", [e["code"] for e in res["errors"]])

    def test_missing_assumptions_is_error(self):
        """缺「假设」节是 error：AI 拍板的决定不写下来，评审无从推翻。"""
        spec = drop_sections(GOOD_SPEC, "假设")
        res = self.seed(spec=spec)
        self.assertIn("D14", [e["code"] for e in res["errors"]])

    def test_missing_open_questions_is_error(self):
        """缺「开放问题」节是 error：待定项会被当成既成事实。"""
        spec = drop_sections(GOOD_SPEC, "开放问题")
        res = self.seed(spec=spec)
        self.assertIn("D14", [e["code"] for e in res["errors"]])

    def test_missing_weak_points_is_warn(self):
        """缺自曝弱点节只能告警：不写不罚，写了就必须写对。"""
        spec = drop_sections(GOOD_SPEC, "最可能错的地方")
        res = self.seed(spec=spec)
        self.assertIn("D13", self.codes(res))
        self.assertEqual(res["verdict"], "WARN")

    def review_seed(self, spec: str, with_review: bool) -> dict:
        """seed 一份方案，可选地同时落一份评审报告（用于 D16 的因果对照）。"""
        (self.root / "docs" / "requirements" / "2026-12-10-demo.md").write_text(
            make_doc(), encoding="utf-8")
        spec_p = self.root / "docs" / "specs" / "2026-12-10-demo.md"
        spec_p.parent.mkdir(parents=True, exist_ok=True)
        spec_p.write_text(spec, encoding="utf-8")
        pd = self.root / "prototype" / "demo"
        pd.mkdir(parents=True, exist_ok=True)
        (pd / "login.html").write_text(make_thick_page(), encoding="utf-8")
        (pd / "grades.html").write_text(make_thick_page("成绩"), encoding="utf-8")
        if with_review:
            rp = self.root / "docs" / "reviews" / "2026-12-10-demo-design-review.md"
            rp.parent.mkdir(parents=True, exist_ok=True)
            rp.write_text(GOOD_REVIEW, encoding="utf-8")
        return sean_gate.run_stage(self.root, "demo", "design", allow_no_prototype=False)

    def test_reviewed_without_review_report_is_error(self):
        """状态自签：写了 REVIEWED 却没有评审报告，只能是作者自己改的。"""
        res = self.review_seed(GOOD_SPEC.replace("**状态**：DRAFT", "**状态**：REVIEWED"),
                               with_review=False)
        self.assertIn("D16", [e["code"] for e in res["errors"]])

    def test_reviewed_with_review_report_passes(self):
        """有评审报告时 REVIEWED 合法——D16 拦的是「无来源的状态」。"""
        res = self.review_seed(GOOD_SPEC.replace("**状态**：DRAFT", "**状态**：REVIEWED"),
                               with_review=True)
        self.assertNotIn("D16", self.codes(res))

    def test_draft_without_review_report_passes(self):
        """DRAFT 阶段没有评审报告是正常态，不该报 D16。"""
        res = self.review_seed(GOOD_SPEC, with_review=False)
        self.assertNotIn("D16", self.codes(res))

    def test_weak_point_without_impact_is_error(self):
        """弱点不指认受影响编号，就是凑数。"""
        spec = GOOD_SPEC.replace("| W-01 | 锁定时长我按 300 秒固定 | S-01 |",
                                 "| W-01 | 锁定时长我按 300 秒固定 | 应该是这样 |")
        res = self.seed(spec=spec)
        self.assertIn("D13", self.codes(res))

    def test_assumption_without_blocking_is_error(self):
        """假设不写明阻塞哪些 S，评审者无法判断严重度。"""
        spec = GOOD_SPEC.replace("| A-01 | 锁定时长固定 300 秒 | 需求未给配置项 | 需增加配置字段 | S-01 |",
                                 "| A-01 | 锁定时长固定 300 秒 | 需求未给配置项 | 需增加配置字段 | 待定 |")
        res = self.seed(spec=spec)
        self.assertIn("D14", self.codes(res))

    def test_open_question_without_default_is_error(self):
        """开放问题没给建议默认值，评审只能写「建议确认」。"""
        spec = GOOD_SPEC.replace("| Q-01 | 锁定是否按角色区分 | 不区分 | 产品 |",
                                 "| Q-01 | 锁定是否按角色区分 | 待确认 | 产品 |")
        res = self.seed(spec=spec)
        self.assertIn("D14", self.codes(res))

    def test_vague_wording_is_warn(self):
        """契约层写「尽量」，AI 会自行脑补。"""
        spec = GOOD_SPEC.replace("失败显示错误条", "失败尽量友好地提示")
        res = self.seed(spec=spec)
        self.assertIn("D15", self.codes(res))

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


GOOD_REVIEW = """\
# 方案评审：demo

> **被评审**：`docs/specs/2026-12-10-demo.md`
> **评审时间**：2026-12-11T09:00:00
> **评审方式**：静态文本评审（不运行原型）
> **结论**：**REJECT**

## 1. 评审能力声明

### 1.1 我实际做了什么

- 全量阅读方案，按 2 条 R / 2 条 S / 2 个页面逐条核对
- 跑机械门禁 `--stage design` → PASS

### 1.2 我明确没做什么

- 未运行任何原型：不含交互可用性结论

### 1.3 核验通过的部分

| 项 | 核验方式 | 结果 |
|---|---|---|
| S 编号闭合 | grep 比对矩阵 | ✓ |

## 2. 阻断项

### B-01 锁定次数与需求不一致

| 字段 | 内容 |
|---|---|
| **位置** | `L20`（`§页面规格`） |
| **原文** | `连续失败 5 次` |
| **问题** | 需求写 3 次 |
| **影响** | 实现按 5 次，验收不通过 |
| **建议** | 改为 3 次 |
| **复现** | `grep -n "5 次" docs/specs/2026-12-10-demo.md` |

### B-02 假设缺阻塞范围

| 字段 | 内容 |
|---|---|
| **位置** | `L40`（`§假设`） |
| **原文** | `A-01 锁定时长固定` |
| **问题** | 未写明阻塞哪些 S |
| **影响** | 评审无法判断严重度 |
| **建议** | 补 `S-01` |
| **复现** | 打开 §假设 表格 |

## 3. 非阻断建议

| 编号 | 位置 | 问题 | 建议 |
|---|---|---|---|
| N-01 | `L12` | 措辞冗长 | 精简 |

## 4. 根因归因

| 根因 | 涉及 | 证据 | 机制建议 |
|---|---|---|---|
| 多轮增量拼接缺全局一致性校验 | B-01、B-02 | 两处数值不同源 | 加一致性门禁 |

## 5. 返工验收清单

| 编号 | 判据（可判定） | 对应 |
|---|---|---|
| RC-01 | 页面规格写 3 次 | B-01 |
| RC-02 | A-01 补阻塞列 `S-01` | B-02 |

## 6. 结论与限制

**REJECT** — 2 条阻断。

> 限制：本结论只覆盖文本自洽性，不代表产品不可行。
"""


class TestPrototypeOutOfScope(GateCase):
    """方案评审只判文本：原型不参与评审，改由人工走查。"""

    def seed(self, stage: str = "design-review", text_only: bool = False,
             check_prototype: bool = False) -> dict:
        (self.root / "docs" / "requirements" / "2026-12-10-demo.md").write_text(
            make_doc(), encoding="utf-8")
        spec_p = self.root / "docs" / "specs" / "2026-12-10-demo.md"
        spec_p.parent.mkdir(parents=True, exist_ok=True)
        spec_p.write_text(GOOD_SPEC, encoding="utf-8")
        pd = self.root / "prototype" / "demo"
        pd.mkdir(parents=True, exist_ok=True)
        skeleton = "<html><body><h1>登录</h1><button>走</button></body></html>"
        (pd / "login.html").write_text(skeleton, encoding="utf-8")
        (pd / "grades.html").write_text(skeleton, encoding="utf-8")
        rp = self.root / "docs" / "reviews" / "2026-12-10-demo-design-review.md"
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(GOOD_REVIEW, encoding="utf-8")
        return sean_gate.run_stage(self.root, "demo", stage,
                                   allow_no_prototype=not check_prototype,
                                   text_only=text_only)

    def test_review_stage_skips_prototype(self):
        """原型是骨架也不影响方案评审：D9/D10 不进评审结论。"""
        res = self.seed(stage="design-review")
        codes = self.codes(res)
        self.assertNotIn("D9", codes)
        self.assertNotIn("D10", codes)
        self.assertEqual(res["design"]["prototype"]["scope"], "skipped")

    def test_design_stage_still_checks_prototype(self):
        """出原型时仍然严格：同一份骨架原型在 design 阶段必须 FAIL。"""
        res = self.seed(stage="design", check_prototype=True)
        self.assertIn("D9", self.codes(res))

    def test_design_stage_skips_prototype_by_default(self):
        """默认不出原型：作者自检不带开关时，原型块整块跳过，不判骨架页。"""
        res = self.seed(stage="design")
        self.assertNotIn("D9", self.codes(res))
        self.assertEqual(res["design"]["prototype"]["scope"], "no-prototype")

    def test_text_only_skips_prototype_at_design_stage(self):
        """评审者显式用 --text-only 时，design 阶段也只看文本。"""
        res = self.seed(stage="design", text_only=True)
        self.assertNotIn("D9", self.codes(res))
        self.assertEqual(res["verdict"], "PASS", self.codes(res))


class TestDesignReview(GateCase):
    def seed(self, review: str = GOOD_REVIEW, spec: str = GOOD_SPEC,
             write: bool = True) -> dict:
        (self.root / "docs" / "requirements" / "2026-12-10-demo.md").write_text(
            make_doc(), encoding="utf-8")
        spec_p = self.root / "docs" / "specs" / "2026-12-10-demo.md"
        spec_p.parent.mkdir(parents=True, exist_ok=True)
        spec_p.write_text(spec, encoding="utf-8")
        pd = self.root / "prototype" / "demo"
        pd.mkdir(parents=True, exist_ok=True)
        (pd / "login.html").write_text(make_thick_page(), encoding="utf-8")
        (pd / "grades.html").write_text(make_thick_page("成绩"), encoding="utf-8")
        if write:
            rp = self.root / "docs" / "reviews" / "2026-12-10-demo-design-review.md"
            rp.parent.mkdir(parents=True, exist_ok=True)
            rp.write_text(review, encoding="utf-8")
        return sean_gate.run_stage(self.root, "demo", "design-review")

    def test_complete_pass(self):
        res = self.seed()
        self.assertEqual(res["verdict"], "PASS")
        self.assertEqual(res["review"]["verdict_text"], "REJECT")
        self.assertEqual(len(res["review"]["blockers"]), 2)
        self.assertEqual(len(res["review"]["rework"]), 2)

    def test_missing_review_is_error(self):
        res = self.seed(write=False)
        self.assertIn("V1", self.codes(res))

    def test_stale_review_is_error(self):
        """评审报告引用的方案文件名与当前方案不符 = 评审的是上一版。"""
        review = GOOD_REVIEW.replace("2026-12-10-demo.md", "2026-12-01-demo.md")
        res = self.seed(review=review)
        self.assertIn("V2", self.codes(res))

    def test_blocker_missing_field_is_error(self):
        """阻断项缺「原文」，复核方无法确认审的是同一处。"""
        review = GOOD_REVIEW.replace("| **原文** | `连续失败 5 次` |", "")
        res = self.seed(review=review)
        self.assertIn("V5", self.codes(res))

    def test_missing_capability_section_is_error(self):
        review = GOOD_REVIEW.replace("### 1.2 我明确没做什么", "### 1.2 边界")
        res = self.seed(review=review)
        self.assertIn("V4", self.codes(res))

    def test_no_root_cause_is_error(self):
        """多条阻断但不归因：4 个同源问题会被当成 4 个独立缺陷修。"""
        review = GOOD_REVIEW.split("## 4. 根因归因")[0]
        res = self.seed(review=review)
        self.assertIn("V7", self.codes(res))

    def test_empty_root_cause_table_is_error(self):
        review = GOOD_REVIEW.replace(
            "| 多轮增量拼接缺全局一致性校验 | B-01、B-02 | 两处数值不同源 | 加一致性门禁 |", "")
        res = self.seed(review=review)
        self.assertIn("V7", self.codes(res))

    def test_reject_without_rework_is_error(self):
        """否决却不给撤销条件，返工方只能猜。"""
        review = GOOD_REVIEW.replace("| RC-01 | 页面规格写 3 次 | B-01 |",
                                     "| RC-01 | 页面规格写 3 次 | 无 |").replace(
            "| RC-02 | A-01 补阻塞列 `S-01` | B-02 |",
            "| RC-02 | A-01 补阻塞列 `S-01` | 无 |")
        res = self.seed(review=review)
        self.assertIn("V8", self.codes(res))

    def test_pass_with_blockers_is_error(self):
        """结论 PASS 却列阻断，自相矛盾。"""
        review = GOOD_REVIEW.replace("**结论**：**REJECT**", "**结论**：**PASS**")
        res = self.seed(review=review)
        self.assertIn("V9", self.codes(res))

    def test_design_must_pass_first(self):
        """方案本身不过门禁时，评审报告再完整也不算数。"""
        res = self.seed(spec=GOOD_SPEC.replace(
            "| 成绩 | prototype/demo/grades.html | S-02 |",
            "| 成绩 | prototype/demo/grades.html | S-02 |\n"
            "| 设置 | prototype/demo/settings.html | S-02 |"))
        self.assertEqual(res["verdict"], "FAIL")
        self.assertIn("D12", self.codes(res))


PASS_REVIEW = """\
# 方案评审：demo

> **被评审**：`docs/specs/2026-12-10-demo.md`
> **评审时间**：2026-12-11T09:00:00
> **评审方式**：静态文本评审（不运行原型）
> **结论**：**PASS**

## 1. 评审能力声明

### 1.1 我实际做了什么

- 全量阅读方案，按 2 条 R / 2 条 S / 2 个页面逐条核对

### 1.2 我明确没做什么

- 未运行任何原型：不含交互可用性结论

### 1.3 核验通过的部分

| 项 | 核验方式 | 结果 |
|---|---|---|
| S 编号闭合 | grep 比对矩阵 | ✓ |

## 2. 阻断项

无。

## 3. 非阻断建议

| 编号 | 位置 | 问题 | 建议 |
|---|---|---|---|
| N-01 | `L12` | 措辞冗长 | 精简 |

## 4. 根因归因

| 根因 | 涉及 | 证据 | 机制建议 |
|---|---|---|---|
| 无同源问题 | — | — | — |

## 5. 返工验收清单

| 编号 | 判据（可判定） | 对应 |
|---|---|---|
"""

if __name__ == "__main__":
    unittest.main(verbosity=2)
