# 需求：{{feature_name}}

> **状态**：DRAFT | PLANNED | IN_PROGRESS | DONE | BLOCKED
> **创建日期**：{{date}}
> **定型**：DRAFT
> **确认人**：
> **定型时间**：

<!--
「状态」= feature 生命周期（由 sean_state.py 维护）。
「定型」= 需求是否冻结，只取 DRAFT 或 FROZEN，由人工确认后手改为 FROZEN 并填写确认人与时间。
定型为 FROZEN 后，任何修改都必须在本文件末尾追加「变更记录」，否则追溯链失效。

一条需求一个文件，需要几条就建几条（`sean start` 各建一份）。
多条需求要合成一个产品方案时不要手工合并——执行
`sean group <提案名> --all`（或 `--from a,b,c`），它会生成一份汇总需求（R 重编号 + 来源映射）。
-->

---

## Problem

{{one_sentence_problem_statement}}

## Behaviors

每条行为一个 `R-xx` 编号，编号连续、不复用、删除后留空号并在变更记录里说明。

- **R-01** {{behavior_1}}
- **R-02** {{behavior_2}}

## Acceptance Criteria

每条验收标准必须写明验证方式，并在末尾标注它验证的是哪条需求。

- [ ] {{criterion_1}} → verifiable by {{test_or_demo}} （R-01）
- [ ] {{criterion_2}} → verifiable by {{test_or_demo}} （R-02）

## Context

- **Tech stack**: {{tech_stack}}
- **Related features**: {{dependencies}}
- **Constraints**: {{performance_security_compat}}
- **Non-goals**: {{what_this_does_not_do}}

<!--
Non-goals 必填，非空。它是后续防范围蔓延的唯一依据。
非代码产物（数据库脚本/批处理/配置文件）由 sean plan 从本文件自行推断，
不在此声明。需求方如需强制某个产物，在 Behaviors 里明写即可。
-->

---

## 变更记录

<!-- 仅 FROZEN 之后使用。每条记录：日期 / 谁 / 改了什么 / 为什么 / 影响哪些 R。 -->

