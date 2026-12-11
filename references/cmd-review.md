# `sean review <name> [--design]`

两种模式的**读法完全相反**，不要混用：

| 模式 | 对象 | 读法 | 目的 |
|---|---|---|---|
| 默认（代码） | `git diff` | **只审 diff，不审全库** | 交付前自审 |
| `--design` | `docs/specs/*.md`（**不含** `prototype/`） | **必须全量读，禁止抽样** | 独立评审方案文本，产出 REJECT / CONCERNS / PASS |

为什么相反：代码评审的输入是「已经发生的改动」，diff 本身就是全集，重读全库是浪费；方案评审的输入是「一段声称完整的文本」，**只读片段无法判断它自相矛盾**——矛盾总是出现在两个相距很远的章节之间。

---

## 代码评审（默认）

**核心原则：只审 diff，不审全库。** 旧版本要求"读所有创建/修改的文件"，等于把 feature 的代码再读一遍——这是 review 环节最大的成本来源，已废弃。

## Steps

### 1. 取变更集（不读文件全文）

```bash
git diff --stat HEAD~1                    # 若整个 feature 在最近一次提交
# 或按 plan 的文件清单取 diff
git diff --unified=1 HEAD~1 -- <changed files>
```

`--unified=1` 是关键：上下文压缩到 1 行，token 消耗约为默认 `-U3` 的一半。

### 2. 机械检查（用命令，不靠逐文件阅读）

```bash
# 遗留标记
grep -nE 'TODO|FIXME|HACK|XXX' <changed files>

# 弱类型
grep -nE ':\s*(any|object)\b|<any>' <changed files>

# 空 catch / 裸露 except
grep -nE 'except\s*:|catch\s*\([^)]*\)\s*\{\s*\}' <changed files>

# 文件体量
wc -l <changed non-test files>
```

阈值：单文件 >400 行（不含测试）→ 记 finding。

**函数长度**：不为此引入 AST 分析。改为抽样——在 diff 中挑最长的新增函数块，目测行数；超 40 行记 finding。抽样即可，不必穷举。

### 3. 测试质量（只读测试文件的断言部分）

```bash
grep -nE 'assert|expect\(' <test files>
```

检查：是否有 `assert True` / `assert 1 == 1` / 断言实现细节 / 空测试。

### 4. 五维评估（只评有证据的，不额外扫描）

| Dimension | Question | Evidence States |
|---|---|---|
| **Task Understanding** | 是否理解目标与"完成"的定义？ | `present`（有需求）→ `wired`（验收标准清晰）→ `exercised`（task 映射到验收项）→ `outcome-supported`（回归证明） |
| **Controlled Execution** | 是否走了可复现的路径？ | `present`（有计划）→ `wired`（依赖已声明）→ `exercised`（按序执行）→ `outcome-supported`（无环依赖） |
| **Change Validation** | 有证据表明改动有效？ | `present`（有测试文件）→ `wired`（测试运行过）→ `exercised`（观察到 RED→GREEN）→ `outcome-supported`（回归通过） |
| **Reliable Delivery** | 交付边界处被接受了吗？ | `present`（有 handoff）→ `wired`（commit message 就绪）→ `exercised`（人/CI 接受）→ `outcome-supported`（已合入/部署） |
| **Learning Capture** | 下一个任务能受益吗？ | `present`（有 handoff）→ `wired`（sync 可用）→ `exercised`（下个 agent 用了 handoff）→ `outcome-supported`（后续任务更快） |

**评分上限由证据状态决定：**

| 证据状态 | 分数上限 |
|---|---|
| `missing` / `unobserved` / `not-applicable` | 59 |
| `present` | 74 |
| `wired` | 84 |
| `exercised` | 94 |
| `outcome-supported` | 100 |

**证据来源只用前三步已获得的信息**（state、diff、grep 结果、测试报告）。**不要**为了给某个维度找证据去额外读文件或跑新命令。找不到证据 → 记 `unobserved`，分数上限 59，这本身就是有效结论。

> **live 验证要求**：涉及真实数据库（尤其含 JOIN 查询）或外部服务的 feature，`change-validation` 维度要拿到 `outcome-supported`，必须包含一次 **live 验证**（真实 DB/服务，非 mock）——`grep` 机械检查与 mock 单测都测不出 `ambiguous column` 这类运行时错误。缺 live 证据时该维度上限降到 `exercised`（94）。

### 5. 生成 findings

只为证据状态 < `exercised` **且**已被检查到的缺口生成 finding：

```json
{
  "id": "F001",
  "dimension": "change-validation",
  "severity": "high|medium|low",
  "evidence": "<观察到了什么>",
  "impact": "<后果>",
  "repair": "<修复方案>",
  "verifier": "<如何验证修复>",
  "status": "open"
}
```

- 不为 `unobserved` 的外部边界生成 finding（无法验证的东西不构成缺口）。
- Severity：`high` = 阻断交付；`medium` = 降低质量；`low` = 改进机会。

### 6. 落盘

```bash
python3 <sean-root>/scripts/sean_state.py set <name> review='{...五维分数...}'
python3 <sean-root>/scripts/sean_state.py add-finding <name> --json '{...}'
python3 <sean-root>/scripts/sean_state.py snapshot review <name>
```

`review.md` 用 `templates/review.md`，只写三张表 + 结论。

### 7. 输出 verdict

`PASS` / `FAIL (N issues, M findings)`。

---

## 代码评审 Token 提示

- diff 优先用 `--stat` 先看规模，超过 800 行的 diff 分批审（按文件分组），不要一次塞进上下文。
- 已在本会话实现过这些代码时，第 2 步的机械检查仍然值得跑（命令便宜），但第 3 步的测试阅读可跳过——你对断言质量已有判断。
- **不要**把 review 做成"再实现一遍"。发现问题的落点是 findings 列表，不是当场改代码。

---

# 方案评审：`sean review <name> --design`

输入是 `docs/specs/<date>-<name>.md`，输出是 `docs/reviews/<date>-<name>-design-review.md`，结论 `PASS` / `CONCERNS` / `REJECT`。

**与代码评审最关键的区别：你在这里是独立评审者，不是作者。** 发现问题只记录，**绝不改方案**。改了方案就失去独立性，也没人再证明新版本是对的。

## 1. 先跑机械门禁

```bash
python3 <sean-root>/scripts/sean_gate.py <name> --stage design --text-only
```

`--text-only` 跳过原型检查（D7、D9~D12）：**原型不参与方案评审**，由人工走查负责（见文末「原型评审」）。

`FAIL` → 退回让方案作者修，不进评审。门禁能抓的（缺节、编号断裂、清单与规格不一致）不值得用人眼再抓一遍。

## 2. 全量读方案

读完整个文件。**不允许抽样**——这是本模式唯一不能省的一步，理由见文首。

## 3. 五类交叉核对（全做，不是抽样）

| 核对 | 做法 | 典型问题 |
|---|---|---|
| 编号闭合 | 每个 `S-xx` 在矩阵/页面清单/交付切片出现？每个 `R-xx` 有 `S`？"没被引用的编号"逐个查 | 删了条目但引用还在 |
| 页面两向 | 清单 ↔ 页面规格 | **声称有页面而实际没有规格**（原型文件是否存在由 gate D12 查，评审者不 `ls prototype/`） |
| 假设落地 | A 表阻塞列的每个 `S-xx` 真实存在 | 假设指向已删除条目，看起来严重其实无关 |
| 弱点影响 | W 表每个编号存在且真受影响 | 自曝流于形式 |
| 数字断言 | 文中"共 N 页 / N 条 / N 处"用 `grep -c` 数一遍 | **自称 32 个页面实际 29 个** |

## 4. 交叉引用回查（最容易省、最不该省）

方案里每个 `§x.y`、`L1234`、`P-04`、`EC-xxx` 都要打开确认存在。

```bash
grep -n "^### " design.md          # 列全部章节，肉眼对索引里声明的目标
grep -c "^### " design.md           # 页面规格块数 ↔ 文中自称的页数（只比文本，不碰原型）
```

> 实战结论：上一份方案的 7 条阻断里，最有价值的一条（3 个 P0 页面无规格却声称 32 个）**不是靠人眼数出来的**，是靠「索引写 `→ 7.16 P-17`，而 7.16 里根本没有 P-17」回查发现的。**声称一旦必须指向一个真实存在的靶子，虚报就藏不住。**

## 5. 写阻断项：四段 + 可复现

每条 `B-xx` 六段齐全：位置 / 原文 / 问题 / 影响 / 建议 / **复现**。

「复现」是评审与意见的分界线：给出命令或行号，第三人能自己看到。

**禁止**：
- 「建议完善」「可能存在风险」「不够清晰」——不可判定，等于没说
- 只写结论不摘原文——复核方无法确认你读的是同一处

## 6. 根因归因（必做，且必须合并同源）

写完阻断项后回头聚合：**如果修完这条，同类问题不会再出现，才算找到根因。**

| 反例 | 正确做法 |
|---|---|
| 4 处「同一事实写了两个答案」被当成 4 个独立缺陷，逐条给修改建议 | 合并成一条根因「多轮增量拼接缺全局一致性校验」，附机制建议 |
| 只给「改这里」 | 追加「下个版本怎么防止再犯」 |

判据：根因表行数应显著少于阻断数。**行数等于阻断数，说明根本没归因。**

## 7. 写返工验收清单

每条 `RC-xx` 绑 `B-xx`，判据必须能被第三人照着核。

- ✅ 「7.16 补 P-17 规格，含字段/动作/状态，并在 16.4 索引保持指向」
- ❌ 「完善页面规格」

## 8. 落盘 + 门禁

模板 `templates/design-review.md`，存 `docs/reviews/<date>-<name>-design-review.md`。

```bash
python3 <sean-root>/scripts/sean_gate.py <name> --stage design-review
```

`V1~V9` 会拦：报告没引用当前方案（评审过期）、四段不全、多阻断无归因、否决不给撤销条件、结论与内容矛盾。

## 9. 输出 verdict

`PASS` / `CONCERNS` / `REJECT` + 阻断数 + 根因数 + 一句话根因。

- `PASS` / `CONCERNS` → 把方案头部 `状态` 改为 `REVIEWED`（只改这一档），下一步 `sean plan <name>`。
- `REJECT` → **不改状态**，退回作者按 `RC-xx` 返工，改完重评。

> `REVIEWED` 只说明「文本自洽、矩阵闭合」。需求是不是对方要的，靠 `sean start` 时人签的 `FROZEN`；
> 原型能不能点，靠 `sean proto <name>` 这条独立线（机械门禁 + 人工走查，见 `cmd-proto.md`）——不在方案评审范围内。

## 边界：原型不在这条线

原型走 `sean proto <name>`：按页面规格绘制 → `--stage design` 机械门禁 → 人工走查，
完整定义见 `cmd-proto.md`。本命令不打开任何 `.html`，`REVIEWED` 也不代表原型可用。

> 两条线的开关：方案评审用 `--text-only` 跳过整块原型检查；原型自检/走查前用
> `sean_gate.py <name> --stage design`（不带 `--text-only`）拿到 D7/D9~D12 的结论。

## 铁律

- **不改方案。** 要改，先退出评审身份，交给作者。
- **不评需求该不该做**（requirement 阶段的事）。
- **不评技术可行性 / 性能 / 安全**（架构评审的事）。
- **不评原型。** 页面厚度、交互、死链、视觉不进入评审——那由 D7~D12 和交付走查负责，写进报告只会让「方案评审」变成走查清单。
- **结论强度只到「文本自洽性」。** `REJECT` 证明的是「方案内部有矛盾」，不证明「产品不可行」；反过来，返工全部满足后文本自洽，也不等于「用户会用」。这句话必须原样写进报告 §6，否则下游会把 `REJECT` 当作「产品已被否决」引用。

## 方案评审 Token 提示

- 全量读是硬成本：800 行方案约 20k token，不要试图用分片检索替代——矛盾恰好藏在跨章节处。
- 交叉引用回查用 `grep` 批量定位，不要逐条翻页。
- 输出**只有评审报告**，不生成新方案、不写补丁、不改原型。
- 阻断项控制在 15 条以内。超过 15 条通常意味着方案需要重写而不是逐条修，结论直接给 `REJECT` 并说明这一点。
