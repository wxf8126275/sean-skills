# `sean group <提案名> [--from a,b,c | --add d | --all]`

把多条独立需求汇总成一份「汇总需求」，作为产品方案的唯一输入。

---

## 为什么需要它

每条需求各自从 `R-01` 开始编号。三条需求拼进一个方案，矩阵里会出现三个 `R-01`，`D5` 无法定位、task 也引用不清。

`sean group` 把条目重编为连续的 `R-01..R-NN`，并保留来源映射表。此后 design / gate / plan / run 全部按**单需求**处理，零改动。

---

## 前置

```bash
python3 <sean-root>/scripts/sean_gate.py <源需求名> --stage requirement   # 每条都应 PASS
```

- 来源需求已 `sean start` 并 `定型：FROZEN`
- 每条需求至少有一条带 `R-xx` 编号的行为条目

---

## 怎么指定来源

| 写法 | 含义 | 用在什么时候 |
|---|---|---|
| `--from a,b,c` | 显式给出全量清单 | 首次汇总；或要剔除某个来源 |
| `--all` | 扫 `docs/requirements/` 下全部需求文件（汇总文件自动跳过） | 需求多、不想手打 |
| `--add d` | 在**上次清单**上追加 | 加了一条需求 |
| 省略（只给 `--force`） | 读回汇总文件里的「汇总自」行 | 源需求内容改过，清单没变 |

```bash
sean group portal --from comments,search,billing   # 首次
sean group portal --all --force                    # 不手打清单
sean group portal --add export --force             # 新增一条需求
sean group portal --force                          # 只改了内容
```

```
已汇总 4 条需求 → docs/requirements/2026-12-11-portal.md
  R-01  ← comments R-01  可在文档任意段落发表评论
  R-02  ← comments R-02  作者可删除自己的评论
  R-03  ← search R-01    支持按标题与正文检索
  R-04  ← billing R-01   按用量出账
  R-05  ← export R-01    导出为 PDF
  新增编号: R-05
共 5 条。下一步: sean design portal
```

复用旧清单时，若目录里出现了未纳入的需求，会显式提示，不会静默漏掉：

```
沿用上次清单: comments, search, billing
  未纳入的需求: export（要加进来: --add export）
```

产出内容：

| 节 | 说明 |
|---|---|
| Behaviors | `R-01..R-NN`，按 `--from` 给出的顺序重编 |
| Acceptance Criteria | 原样搬迁，`（R-xx）` 引用已改写为汇总编号 |
| 来源映射 | 本文件编号 ↔ 来源需求 ↔ 来源编号 ↔ 条目摘要 |
| Problem / Non-goals | 按来源分节合并 |
| 汇总自 | 来源需求清单 |

---

## 重新汇总：编号不会位移

源需求改了以后：

```bash
sean group portal --force        # 清单没变
sean group portal --add export --force
```

- 老条目**沿用上次分配的编号**
- 新条目接在已用最大编号之后
- 被删掉的老条目永久留空号，并自动在「变更记录」声明作废（`E8` 放行）

所以已出的方案矩阵、已拆的 task 引用不会因为重新汇总而错位。这一条是它敢反复跑的前提。

---

## 不要手改汇总需求

它是生成物。要改内容，改来源需求再重新汇总；手改的内容会在下次 `--force` 时被覆盖。

---

## 验一下

```bash
python3 <sean-root>/scripts/sean_gate.py portal --stage requirement
```

应为 `PASS`：编号唯一无重复、验收标准覆盖全部 R、空号（若有）已在变更记录声明作废。

---

## 输出

汇总文件路径 + 编号映射摘要 + 下一步 `sean design <提案名>`（或直接 `sean plan`，不写方案时）。
