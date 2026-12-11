# `sean start <name> [description...]`

创建需求文档。**本命令的产出不是文档，是「已定型的需求」**——需求没过门禁，后面三步全白做。

---

## Steps

1. **校验名称**：必须小写 kebab-case，正则 `^[a-z][a-z0-9]*(-[a-z0-9]+)*$`。
   非法 → `名称非法：仅小写字母/数字/连字符`。

2. **检查是否存在**：若 `docs/requirements/<date>-<name>.md` 已存在，先问是否覆盖。

3. **采集（第 1 轮，只求方向不求精确）**：
   - 给了 `[description...]` → 直接作为 problem statement。
   - 没给 → 一次问 3 个问题：
     - 这个功能解决什么问题？（一句话）
     - 关键行为是什么？
     - 验收标准是什么？
   - 用户答得笼统是**正常的**，不要在这一轮追问细节。只记录，进入第 4 步。

4. **追问轮（第 2 轮，出选择题，最多 2 轮）**：

   | 做法 | 反例 |
   |---|---|
   | 找出**模糊点**，给 2~3 个候选，让用户选 | ❌「性能要求是什么？」 |
   | 「登录响应 200ms 内，还是 1s 内可接受？」 | ❌「错误怎么处理？」 |
   | 「错 3 次后：A 锁 5 分钟 / B 锁 30 分钟 / C 不锁？」 | |

   - **开放题用户累且答不准，选择题一秒能选。**
   - 追问上限 2 轮。第 2 轮结束仍有未定项 → 输出「当前理解 + 待确认清单」请用户一次性拍板，**不要再问第 3 轮**。
   - 追问只针对「会改变实现方式」的点，不要追问配色、措辞这类实现细节（留给 design）。

5. **复述轮（第 3 轮，逐条确认）**：

   把理解写成带编号的条目，请用户逐条打勾或纠正：

   ```
   我理解为 5 条需求：
   R-01 用户可用账号+密码登录，不支持验证码
   R-02 连续错 3 次锁定 5 分钟
   R-03 登录态保持 7 天
   R-04 支持主动登出，并清理本地登录态
   R-05 密码至少 8 位，含字母和数字
   哪条不对？
   ```

   - **复述是检验理解是否一致最便宜的手段**，比反复解释有效。
   - 用户纠正时用「不对，是 X 不是 Y」回应，只重述受影响的条目。

6. **定型（第 4 轮，冻结）**：

   三条收敛判据**全部满足**才可定型：

   | 判据 | 要求 |
   |---|---|
   | 关键行为明确 | 每条一句话说得清，无「之类的」「等等」 |
   | 验收标准可验证 | 每条能标 `→ verifiable by <test/manual/demo>` |
   | Non-goals 非空 | 明确写出「本功能不做什么」 |

   - Non-goals 由你起草，请用户确认（AI 很少主动想到不做边界）。
   - 三条满足 → 问「确认冻结？」→ 用户确认后写 `定型：FROZEN` + 确认人 + 时间。
   - 三条未满足 → 保持 `DRAFT`，说明缺哪条，**不要强行冻结**。

7. **写需求文档** `docs/requirements/<YYYY-MM-DD>-<name>.md`
   模板：`templates/requirement.md`。必含四节：`Problem` / `Behaviors` / `Acceptance Criteria` / `Context` 与末尾 `变更记录`。
   - `Behaviors` 每条必须 `**R-xx**` 开头，编号从 `R-01` 起连续。
   - `Acceptance Criteria` 每条必须 `→ verifiable by <...>`，并注明对应 `R-xx`。
   - `Context.Non-goals` 非空。

   > **非代码产物（数据库脚本 / 批处理 / 配置文件）不在本阶段声明。**
   > `sean plan` 会从 Behaviors + Acceptance Criteria 自行推断，写入 task 的 `artifacts` 字段。
   > 需求方如需强制某个产物，可在 Behaviors 里明写（例如"需要建表 SQL"），plan 阶段会据此推断。

8. **落状态**
   ```bash
   python3 <sean-root>/scripts/sean_state.py create <name> \
     --requirement docs/requirements/<date>-<name>.md --set-active
   python3 <sean-root>/scripts/sean_state.py snapshot start <name>
   ```

9. **门禁自检（必跑）**
   ```bash
   python3 <sean-root>/scripts/sean_gate.py <name> --project-root .
   ```
   - `result: FAIL` → 按 error 逐条修，**不得进入 plan**。
   - `result: WARN` → 通常是未定型，回到第 6 步问用户是否冻结。
   - `result: PASS` → 继续。

10. **输出**：需求文件路径 + 定型状态 + 门禁结论 + 下一步 `sean design <name>`。
    - 未定型时下一步写「先确认定型」，不要写 design。
    - 多条需求要合成一个产品方案时，下一步写 `sean group <提案名> --all`（或 `--from a,b,c`），再从汇总需求走 design。
    - 产品方案不是必须的：不要方案时 `sean plan` 直接按需求的 R 条目拆任务。要方案就先 `sean design`。

---

## 交互纪律

- **一次只问一组**：不要在同一轮既追问又复述。
- **不替用户做决定**：定型、Non-goals、冻结都必须用户明确确认，AI 只起草。
- **不臆造需求**：用户没说的行为不要写进 `R-xx`，宁可留待确认项。
- **收敛优先**：用户说「先这样」时接受，把未定项记进 `Context` 的待确认，不纠缠。

---

## 多端需求（可选，默认不启用）

仅当同一需求要由多个端（Android / iOS / HarmonyOS 等）分别实现时：

1. **先探测，避免遗漏**（脚本完成，不要自己 `ls` 全仓）：
   ```bash
   python3 <sean-root>/scripts/sean_state.py detect-targets
   ```
   返回 `detected [...]` 时问用户一次是否多端对齐；返回 `off` 则永不再问。

2. **声明确认启用**：
   ```bash
   python3 <sean-root>/scripts/sean_state.py targets add <name> android,ios,harmony --primary android
   ```

3. 用户选「否」时，在 `docs/team/conventions.md` 追加 `multi_target: off`，后续不再询问。

启用后 `sean plan` 之前必须先产出契约。完整流程见 `references/multi-target.md`。

> 不启用时本步骤完全跳过，需求文档与单端流程一字不差。
