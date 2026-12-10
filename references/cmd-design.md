# `sean design <name> [--allow-no-prototype]`

把**已冻结的需求**变成**能点的原型 + 可追溯的方案**。

产出三样东西，缺一不可：
1. `docs/specs/<date>-<name>.md` — 方案条目 `S-xx` + 追溯矩阵 + 设计 token
2. `prototype/<name>/*.html` — 可点击高保真原型（双击就能开）
3. 门禁结论 — `sean_gate.py --stage design` 通过

---

## 前置：需求必须 FROZEN

```bash
python3 <sean-root>/scripts/sean_gate.py <name> --stage requirement
```

- `FAIL` 或 `WARN` → **停下**，回到 `sean start <name>` 完成定型。没有冻结的需求，方案必然跟着漂。
- `PASS` → 继续。

---

## Steps

1. **取需求条目**（不读需求全文，只取 Behaviors 的 `R-xx` 清单）：
   ```bash
   grep -n "^\s*-\s*\*\*R-" docs/requirements/*-<name>.md
   ```

2. **产方案条目 `S-xx`**：一条 S = 一个可独立验收的单元（页面 / 组件 / 接口 / 数据表）。

   | 判据 | 反例 |
   |---|---|
   | 能被单独指出来验收 | ❌「S-01 考试模块」 |
   | 一个 S 的改动不该连带别的 S 一起改 | ❌「S-01 所有页面」 |
   | 名字能直接对上原型里的页面 | ❌「S-01 优化体验」 |

3. **建追溯矩阵**：`R → S` 逐条映射。
   - 一条 R 可以映射多个 S（拆开实现）。
   - **一条 R 都没有 S → 需求没实现，gate 直接 FAIL（D5）。**
   - **一个 S 没有 R → 做了没人要的东西，自查后删除或补 R。**

4. **设计 token**：颜色 / 圆角 / 间距基数，写进 `## 设计 Token` 表。原型里只用 token，不硬编码色值——这样后面改主题只改一处。

5. **生成原型** `prototype/<name>/`：

   | 要求 | 原因 |
   |---|---|
   | 纯静态 HTML + 内联 CSS，无构建、无 CDN | 双击就能开，用户不懂代码也能点 |
   | 每页一个 `.html`，页面间用 `<a href>` 真跳转 | 能走完整流程 |
   | 每页含四态：空 / 加载 / 成功 / 失败 | 异常路径肉眼可见，这是最容易漏的 |
   | 数据写死成真实感的假数据 | 「张三 / 92 分」比「item1 / 100」更容易判断对不对 |
   | 手机端页面加 `max-width` 容器 | 桌面上也能看 |

   > **`--allow-no-prototype`**：仅当这次只要文档方案、不要原型时使用。gate 的 D7 从 error 降为 warn。
   > 方案交付（给别人看）**不建议**用它——原型是对方唯一能验收的东西。

6. **落盘**：`docs/specs/<date>-<name>.md`，模板 `templates/spec.md`。

7. **门禁自检（必跑）**：
   ```bash
   python3 <sean-root>/scripts/sean_gate.py <name> --stage design
   ```
   - `FAIL` → 按 D1~D7 逐条修，**不得进入 review**。
   - 常见失败：`D5` 某条 R 没方案、`D6` 矩阵引用了不存在的 S、`D7` 原型没生成。

8. **输出**：方案路径 + 原型入口 `prototype/<name>/index.html` + 门禁结论 + 下一步 `sean review <name> --design`。

---

## 检查项（gate 实际执行的）

| 码 | 判定 |
|---|---|
| D1 | 方案文件存在 |
| D2 | 「方案条目」非空，每条带 `S-xx` |
| D3 | S 编号唯一、连续 |
| D4 | 「追溯矩阵」可解析，格式 `\| R-01 \| S-01 \| 说明 \|` |
| D5 | **每条 R 都被至少一个 S 覆盖** |
| D6 | 矩阵不引用不存在的 R / S |
| D7 | `prototype/<name>/*.html` 存在 |

---

## 与 plan 的衔接

`sean plan` 之后拆 task 时，每个 task 必须声明 `covers: [S-xx]`，而 S 已经映射到 R。
于是 `task → S → R` 链路闭合，**任何一条需求都能反向查到是哪个 task 实现的**。

---

## Token 提示

- 不读需求全文，只 grep `R-` 行。
- 原型页面数 ≤ 8 时逐页生成；超过 8 页先和用户确认页面清单，避免批量返工。
- 方案文档控制在 80 行内，追溯矩阵是主体，不要写成长篇设计说明。
