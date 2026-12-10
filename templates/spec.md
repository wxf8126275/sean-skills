# 方案：{{feature_name}}

> **需求**：`../requirements/{{date}}-{{feature}}.md`
> **状态**：DRAFT
> **生成日期**：{{date}}
> **生成者**：

<!--
「状态」由 sean review --design 改为 APPROVED，AI 不得自己改。
本文件是需求到实现的唯一桥梁：R 说"要什么"，S 说"怎么做"，原型说"长什么样"。
-->

---

## 方案条目

一条 S = 一个可独立验收的单元（页面 / 组件 / 接口 / 数据表）。编号连续，不复用。

- **S-01** {{page_or_component}}：{{what_it_does}}
- **S-02** {{page_or_component}}：{{what_it_does}}

## 追溯矩阵

每条 `R-xx` 至少映射一个 `S-xx`。

> 没有 S 的 R = 需求没实现；没有 R 的 S = 做了没人要的东西。两边都要查。

| 需求 | 方案条目 | 覆盖说明 |
|---|---|---|
| R-01 | S-01 | {{how_this_covers_it}} |
| R-02 | S-01, S-02 | {{how_this_covers_it}} |

## 页面清单

| 页面 | 原型文件 | 覆盖方案 |
|---|---|---|
| {{page_name}} | `prototype/{{feature}}/{{page}}.html` | S-01 |

## 设计 Token

| Token | 值 | 用途 |
|---|---|---|
| `--color-primary` |  | 主操作 |
| `--color-danger` |  | 错误 / 危险操作 |
| `--color-success` |  | 成功反馈 |
| `--radius` |  | 圆角基数 |
| `--space-unit` |  | 间距基数 |

## 交互约束

- 每个可提交表单必须定义四态：**空 / 加载 / 成功 / 失败**。
- 每个破坏性操作必须二次确认，且确认按钮不放主色。
- 禁止 {{anti_pattern}}（如用弹窗做页面导航、用 toast 承载必读信息）。

## 非目标

{{what_this_design_does_not_cover}}

---

## 变更记录

<!-- APPROVED 之后修改必须在此追加：日期 / 谁 / 改了什么 / 为什么 / 影响哪些 R 与 S。 -->
