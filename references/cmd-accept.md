# `sean accept <name>`

生成**验收单**：客观项脚本判，主观项留给人。

> 定位：`run` 证明"代码能跑"，`review` 证明"代码够好"，`accept` 回答**"是不是你要的东西"**。
> 前两个 AI 能自证，第三个只有人能签。

---

## 什么时候用

- `sean run` 全部 task 已执行、`sean review` 已完成之后。
- 交付/上线前最后一次把关。
- 需求方要一个"我确认过了"的书面凭据时。

---

## Steps

1. **生成验收单**：
   ```bash
   python3 <sean-root>/scripts/sean_accept.py <name> --write
   ```
   产物：`docs/acceptance/<date>-<name>.md`

   退出码：`READY_FOR_UAT` → 0；`NOT_READY` → 1。

2. **看客观项**。有 `FAIL` 就**当场就地修**，不要往下走：

   | 码 | 检查 | 不过怎么办 |
   |---|---|---|
   | A1 | 需求门禁（FROZEN + 无 error） | 回 `sean start` 补齐 |
   | A2 | 每条 `R` 有 `S` 覆盖 | 回 `sean design` 补方案 |
   | A3 | 所有 task `done` | 回 `sean run` 继续执行 |
   | A4 | 测试 `passed == total` 且 `total > 0` | 修测试或修实现 |
   | A5 | 无 `open` / `fixing` bug | `sean bug` 流程修掉 |
   | A6 | 无 `high` finding | 处理 finding 后置 `status: resolved` |
   | A7 | 有可点击原型 | 回 `sean design` 生成 |

   `SKIP` 不算失败（未用 `sean run` 执行的项目没有 state，属正常）。
   `WARN` 不阻断（如无原型、仅有 low/medium finding），但要在验收单上说明。

3. **只把这个文件发给需求方**，不要发代码、不要发测试报告。
   对方只做三件事：
   - 逐条回答「这是你要的吗」
   - 按手工用例点一遍
   - 走一遍原型

4. **回填结论**：
   - 通过 → `python3 <sean-root>/scripts/sean_state.py feature-status <name> DONE`
   - 不通过 → 把对方填的「否」和原因作为新 bug 录入：
     ```bash
     python3 <sean-root>/scripts/sean_state.py add-bug <name> --json '{"title":"...","severity":"high","status":"open"}'
     ```
     然后回到 `sean bug` 修复循环。**验收单不通过不是流程失败，是流程在起作用。**

---

## 为什么这样切分

**客观项**是"符不符合规格"——机器判得比人准，也比人快。让不懂代码的人去数"6 条需求是不是都有方案"，是在浪费他的注意力。

**主观项**是"这是不是我要的"——只有需求方能判。脚本永远无法回答"这个交互手感对不对"。

所以验收单里：

- 客观项**全部预填结论**，人不看也得看（他必然会扫一眼）。
- 主观项**只留勾选框**，不预设倾向。

---

## Token 提示

- 生成验收单不读代码，只读需求 / 方案 / state / `prototype/`，一次调用即可。
- **不要**为了"帮用户判断"去替他勾主观项——那是这张单子唯一的价值所在。
- 客观项 `FAIL` 时只报码和一句话，不要把整份单子重贴给用户。
