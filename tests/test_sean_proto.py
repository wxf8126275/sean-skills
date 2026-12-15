#!/usr/bin/env python3
"""sean_proto.py 原型评审单测。

运行：python3 tests/test_sean_proto.py
"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import sean_proto  # noqa: E402

SPEC = """\
# 方案：demo

> **需求**：`../requirements/2026-12-10-demo.md`
> **状态**：DRAFT
> **生成日期**：2026-12-10
> **黄金路径**：login.html → grades.html

## 方案条目

- **S-01** 登录页
- **S-02** 成绩页

## 追溯矩阵

| 需求 | 方案 | 说明 |
|---|---|---|
| R-01 | S-01 | 账号密码 |
| R-02 | S-02 | 分数列表 |

## 页面清单

- `prototype/demo/login.html` 登录
- `prototype/demo/grades.html` 成绩

## 页面规格

### 登录页 `prototype/demo/login.html`

- **字段**：账号 `input`、密码 `input`、登录 `button`
- **动作**：点登录跳成绩页

### 成绩页 `prototype/demo/grades.html`

- **字段**：学号 `input`、科目 `select`、分数 `td`
- **动作**：点查询刷新

## 变更记录
"""

GOOD_LOGIN = """\
<!doctype html><html><body>
<h1>登录</h1>
<label>账号<input></label>
<label>密码<input type="password"></label>
<button>登录</button>
<p>暂无数据</p><p>加载中…</p><p>登录失败，请重试</p>
<table><tr><td>1</td></tr><tr><td>2</td></tr><tr><td>3</td></tr></table>
<a href="grades.html">去成绩页</a>
</body></html>
"""

# 缺「科目」「分数」字段、缺加载/失败态、表格只有 1 行、含死链
BAD_GRADES = """\
<!doctype html><html><body>
<h1>成绩</h1>
<label>学号<input></label>
<p>暂无数据</p>
<table><tr><td>1</td></tr></table>
<a href="detail.html">详情</a>
</body></html>
"""


class ProtoCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "docs" / "specs").mkdir(parents=True)
        (self.root / "prototype" / "demo").mkdir(parents=True)
        self.spec = self.root / "docs" / "specs" / "2026-12-10-demo.md"
        self.spec.write_text(SPEC, encoding="utf-8")
        (self.root / "prototype" / "demo" / "login.html").write_text(
            GOOD_LOGIN, encoding="utf-8")
        (self.root / "prototype" / "demo" / "grades.html").write_text(
            BAD_GRADES, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def build(self, spec: str = SPEC) -> dict:
        self.spec.write_text(spec, encoding="utf-8")
        return sean_proto.build(self.root, "demo")

    def mech(self, res: dict) -> str:
        return "\n".join(res["mechanical"])

    def test_good_page_has_no_mechanical_issue(self):
        res = self.build()
        login = next(p for p in res["pages"] if p["page"] == "login.html")
        self.assertTrue(login["exists"])
        self.assertEqual(login["fields_hit"], login["fields_total"])
        self.assertNotIn("login.html", self.mech(res))

    def test_dead_link_is_reported(self):
        """原型里指向不存在的文件 = 黄金路径第二跳就断。"""
        res = self.build()
        self.assertIn("死链", self.mech(res))
        self.assertIn("detail.html", self.mech(res))

    def test_links_only_include_real_html_resources(self):
        body = '''<a href="detail.html?tab=items#record">详情</a>
          <img src="images/a.png"><script src="app.js"></script>
          <script>const markup = `<a href="${routeHash('detail', {id:1})}">详情</a>`;
          const example = '<img src="example.png">';</script>
          <!-- <a href="comment.html">注释</a> -->
          <a data-href="metadata.html" href="#home">首页</a>
          <img src="data:image/svg+xml;base64,PHN2Zz4=">'''
        self.assertEqual(sean_proto.links_in(body), ['detail.html', 'images/a.png', 'app.js'])

    def test_html_entities_and_parent_paths_still_get_checked(self):
        self.assertEqual(sean_proto.links_in('<a href="../missing.html?x=1&amp;y=2">跳转</a>'),
                         ['../missing.html'])

    def test_fields_must_come_from_spec(self):
        """原型没按页面规格画（缺科目标题/分数列）要报出来。"""
        res = self.build()
        grades = next(p for p in res["pages"] if p["page"] == "grades.html")
        self.assertIn("科目", grades["missing_fields"])
        self.assertIn("字段未按页面规格出现", self.mech(res))

    def test_missing_states_reported(self):
        res = self.build()
        self.assertIn("缺 加载/失败 态", self.mech(res))

    def test_broken_golden_path(self):
        res = self.build(SPEC.replace("login.html → grades.html",
                                      "login.html → detail.html"))
        self.assertEqual(res["golden_path"]["broken"], ["login.html → detail.html"])

    def test_record_pass_writes_change_log(self):
        sean_proto.record(self.root, "demo", "pass", "李四", "", force=True)
        text = self.spec.read_text(encoding="utf-8")
        self.assertIn("李四 / 原型走查：通过 / 人工走查", text)
        self.assertIn("## 变更记录", text)

    def test_record_pass_blocked_by_mechanical(self):
        """机械结论还红着就记通过，等于把门禁当摆设。"""
        with self.assertRaises(SystemExit):
            sean_proto.record(self.root, "demo", "pass", "李四", "")

    def test_record_pass_force_overrides(self):
        sean_proto.record(self.root, "demo", "pass", "李四", "字段改由组件库统一命名",
                          force=True)
        self.assertIn("原型走查：通过", self.spec.read_text(encoding="utf-8"))

    def test_record_fail_requires_note(self):
        with self.assertRaises(SystemExit):
            sean_proto.record(self.root, "demo", "fail", "李四", "")

    def test_record_requires_author(self):
        with self.assertRaises(SystemExit):
            sean_proto.record(self.root, "demo", "pass", "  ", "")

    def test_record_fail_keeps_note(self):
        sean_proto.record(self.root, "demo", "fail", "李四", "detail.html 断链")
        self.assertIn("不通过（detail.html 断链）", self.spec.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
