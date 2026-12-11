#!/usr/bin/env python3
"""sean_group.py — 把多条需求汇总成一份「汇总需求」，作为产品方案的唯一输入。

为什么需要汇总：每条需求各自从 R-01 开始编号，直接拼进一个方案会撞号，
追溯矩阵无法定位。汇总把 N 条需求的条目重编为连续的 R-01..R-NN，
并保留「本文件哪条来自哪个需求的哪条」映射表；于是 design / gate / plan / run
全部按单需求处理，零改动。

重新汇总时编号保持稳定：老条目沿用上次分配的编号，新条目接在已用最大编号之后，
被删掉的老条目永久留空号（并在「变更记录」自动声明作废）。方案矩阵与 task 因此不会位移。

用法:
  python3 sean_group.py <name> --from login,search,billing      # 首次：显式清单
  python3 sean_group.py <name> --all                            # 扫全部需求文件
  python3 sean_group.py <name> --force                          # 沿用上次清单，只重算内容
  python3 sean_group.py <name> --add export --force             # 在旧清单上追加

产出:
  docs/requirements/<今日>-<name>.md
退出码: 0 成功；2 参数或输入错误。
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import sean_gate as gate  # noqa: E402

RID_IN_BODY_RE = re.compile(r"\bR-(\d{1,3})\b")
MAP_ROW_RE = re.compile(
    r"^\|\s*(R-\d{2})\s*\|\s*([^|]+?)\s*\|\s*(R-\d{2})\s*\|")
SUMMARY_SRC_RE = re.compile(r"^\s*>\s*\*\*\s*汇总自\s*\*\*\s*[：:]\s*(.+)$", re.M)
DATE_PREFIX_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-")


def read_source(path: Path) -> dict:
    """读一份源需求，取出汇总需要的部分。"""
    text = path.read_text(encoding="utf-8")
    sections = gate.split_sections(text)

    behaviors: list[tuple[str, str]] = []
    for body in gate.bullet_lines(sections.get("behaviors") or ""):
        m = RID_IN_BODY_RE.search(body)
        if not m:
            continue
        desc = re.sub(r"^\**R-\d{1,3}\**\s*[：:]?\s*", "", body).strip()
        behaviors.append((f"R-{int(m.group(1)):02d}", desc))

    acceptance = gate.bullet_lines(sections.get("acceptance criteria") or "")
    problem = (sections.get("problem") or "").strip()
    context = sections.get("context") or ""
    non_goals = ""
    for line in context.splitlines():
        if "Non-goals" in line or "非目标" in line:
            non_goals = re.sub(
                r"^[-\s*>]*(?:\*\*)?\s*(?:Non-goals|非目标)\s*(?:\*\*)?\s*[：:]?\s*",
                "", line.strip()).strip()
            break

    cb = gate.CONFIRMED_RE.search(text)
    return {
        "path": path,
        "behaviors": behaviors,
        "acceptance": acceptance,
        "problem": problem,
        "non_goals": non_goals,
        "confirmed_by": cb.group(1).strip() if cb else "",
    }


def fmt_ids(ids: list[str], limit: int = 8) -> str:
    """编号清单太长时压成区间，避免刷屏。"""
    if len(ids) <= limit:
        return ",".join(ids)
    return f"{ids[0]}..{ids[-1]}（共 {len(ids)} 条）"


def load_prev_mapping(path: Path) -> dict[tuple[str, str], str]:
    """从既有的汇总需求里读出上次的编号分配：(来源需求, 来源编号) → 本文件编号。"""
    if not path.exists():
        return {}
    prev: dict[tuple[str, str], str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        m = MAP_ROW_RE.match(line)
        if m:
            prev[(m.group(2).strip(), m.group(3))] = m.group(1)
    return prev


def read_summary_sources(path: Path) -> list[str]:
    """从既有汇总需求的「汇总自」行读回上次的来源清单。"""
    if not path.exists():
        return []
    m = SUMMARY_SRC_RE.search(path.read_text(encoding="utf-8"))
    if not m:
        return []
    return [s.strip() for s in re.split(r"[,，]", m.group(1)) if s.strip()]


def scan_sources(root: Path, exclude: str = "") -> list[str]:
    """扫 docs/requirements 下所有源需求名（汇总文件按「汇总自」行识别并跳过）。"""
    d = root / "docs" / "requirements"
    if not d.is_dir():
        return []
    names: list[str] = []
    for p in sorted(d.glob("*.md")):
        if SUMMARY_SRC_RE.search(p.read_text(encoding="utf-8")):
            continue
        name = DATE_PREFIX_RE.sub("", p.stem)
        if name and name != exclude:
            names.append(name)
    return names


def build(name: str, srcs: list[tuple[str, dict]],
          prev: dict[tuple[str, str], str] | None = None
          ) -> tuple[str, list[dict], list[str], list[str], list[str]]:
    """生成汇总需求正文。

    返回 (markdown, 映射行, 告警, 新增编号, 作废编号)。
    """
    prev = prev or {}
    used = {v for v in prev.values()}
    nxt = max((int(v[2:]) for v in used), default=0)

    rows: list[dict] = []
    warnings: list[str] = []
    added: list[str] = []
    seen: set[tuple[str, str]] = set()

    order: list[tuple[str, dict, dict[str, str]]] = []
    for src_name, src in srcs:
        mapping: dict[str, str] = {}
        for old, desc in src["behaviors"]:
            key = (src_name, old)
            seen.add(key)
            if key in prev:
                new = prev[key]
            else:
                nxt += 1
                new = f"R-{nxt:02d}"
                added.append(new)
            mapping[old] = new
            rows.append({"new": new, "source": src_name, "old": old,
                         "desc": desc, "body": desc})
        order.append((src_name, src, mapping))

    rows.sort(key=lambda r: int(r["new"][2:]))
    removed = sorted((v for k, v in prev.items() if k not in seen),
                     key=lambda x: int(x[2:]))

    behaviors_md = [f"- **{r['new']}** {r['body']}" for r in rows]

    acceptance_md: list[str] = []
    for src_name, src, mapping in order:
        for body in src["acceptance"]:
            def repl(m: re.Match, mp: dict[str, str] = mapping) -> str:
                key = f"R-{int(m.group(1)):02d}"
                return mp.get(key, m.group(0))

            line = RID_IN_BODY_RE.sub(repl, body)
            if not RID_IN_BODY_RE.search(line):
                warnings.append(f"{src_name}: 验收标准未引用任何 R，已原样保留：「{body[:30]}」")
            acceptance_md.append(f"- {line}")

    problems = [f"### {n}\n\n{src['problem']}"
                for n, src, _ in order if src["problem"]]
    nong = [f"{src['non_goals']}（{n}）" for n, src, _ in order if src["non_goals"]]
    confirmed = " / ".join(
        f"{n} {src['confirmed_by']}" for n, src, _ in order if src["confirmed_by"])

    mapping_md = ["| 本文件 | 来源需求 | 来源编号 | 条目 |", "|---|---|---|---|"]
    for r in rows:
        mapping_md.append(f"| {r['new']} | {r['source']} | {r['old']} | {r['desc']} |")

    # 重新汇总时把编号增删记进变更记录，E8/E9 才放行
    changes: list[str] = []
    if prev and (added or removed):
        delta = []
        if added:
            delta.append("新增 " + ",".join(added))
        if removed:
            delta.append("作废 " + ",".join(removed))
        changes.append(f"- {date.today().isoformat()} / sean group / 重新汇总（{'；'.join(delta)}）"
                       f" / 源需求更新 / 影响 {'、'.join(added + removed) or '无'}")

    body = f"""# 需求：{name}

> **状态**：IN_PROGRESS
> **创建日期**：{date.today().isoformat()}
> **定型**：FROZEN
> **确认人**：{confirmed}
> **定型时间**：{datetime.now().replace(microsecond=0).isoformat()}
> **汇总自**：{', '.join(n for n, _, _ in order)}

## Problem

{chr(10).join(problems) if problems else '（各来源需求未写 Problem）'}

## Behaviors

{chr(10).join(behaviors_md)}

## Acceptance Criteria

{chr(10).join(acceptance_md) if acceptance_md else '- [ ] 待补 → verifiable by test'}

## 来源映射

本文件是生成物，不要手改。改「来源需求」后重新执行 `sean group <name> --force`；
已分配的编号不会变，删掉的条目留空号。

{chr(10).join(mapping_md)}

## Context

- **Non-goals**: {'；'.join(nong) if nong else '无'}
- **来源**：{', '.join(n for n, _, _ in order)}（各自的需求文档仍是最初事实来源）

## 变更记录

{chr(10).join(changes)}
"""
    return body, rows, warnings, added, removed


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description="汇总多条需求为一份需求")
    p.add_argument("name", help="汇总后的需求/提案名")
    p.add_argument("--from", dest="sources", default=None,
                   help="来源需求名，逗号分隔（对应 docs/requirements/*-<name>.md）。"
                        "省略则沿用上次汇总的清单")
    p.add_argument("--add", dest="adds", default=None,
                   help="增量追加来源需求，逗号分隔（可单独使用，追加到上次清单）")
    p.add_argument("--all", dest="all_sources", action="store_true",
                   help="扫 docs/requirements 下全部需求文件（自动跳过汇总文件）")
    p.add_argument("--project-root", default=".", help="项目根目录（默认 cwd）")
    p.add_argument("--force", action="store_true", help="覆盖已存在的汇总文件（编号保持稳定）")
    p.add_argument("--dry-run", action="store_true", help="只打印结果，不写文件")
    p.add_argument("--no-state", action="store_true", help="不创建 state 条目")
    p.add_argument("--verbose", "-v", action="store_true",
                   help="打印全量编号映射（条目多时默认只给摘要）")
    args = p.parse_args(argv)

    root = Path(args.project_root).resolve()

    # 已有汇总文件就原地覆盖：文件名带日期，若每次都按今日生成，
    # 隔天重新汇总会写进新文件、读不到旧映射，编号从 R-01 重排，方案矩阵全错。
    existing = gate.locate_requirement(root, args.name, None)
    if existing is not None and not existing.exists():
        existing = None

    if args.all_sources:
        if args.sources or args.adds:
            print("--all 不能与 --from/--add 同时使用。", file=sys.stderr)
            return 2
        names = scan_sources(root, exclude=args.name)
        if not names:
            print("--all 没扫到需求文件（docs/requirements/*.md）。", file=sys.stderr)
            return 2
        print(f"--all 扫到 {len(names)} 条: {fmt_ids(names)}")
    else:
        base = [s.strip() for s in (args.sources or "").split(",") if s.strip()]
        extra = [s.strip() for s in (args.adds or "").split(",") if s.strip()]
        if not base and existing is not None:
            base = read_summary_sources(existing)
            if base:
                print(f"沿用上次清单: {fmt_ids(base)}")
        if not base and not extra:
            print(f"没有来源需求：用 --from 指定，或 --all 扫全部"
                  f"（{args.name} 还没有可沿用的汇总文件）。", file=sys.stderr)
            return 2
        if not base:
            print(f"{args.name} 还没有汇总文件，--add 无处追加；首次汇总用 --from。",
                  file=sys.stderr)
            return 2
        names = base + [e for e in extra if e not in base]
        if args.sources is None:
            # 复用清单时最容易漏：新需求建好了却忘了加进 --from，汇总里就没有它。
            leftover = [n for n in scan_sources(root, exclude=args.name)
                        if n not in names]
            if leftover:
                print(f"  未纳入的需求: {', '.join(leftover)}"
                      f"（要加进来: --add {','.join(leftover)}）")

    if args.name in names:
        print(f"来源里不能包含汇总名本身（{args.name}）。", file=sys.stderr)
        return 2
    if len(set(names)) != len(names):
        print("来源里有重复项。", file=sys.stderr)
        return 2

    srcs: list[tuple[str, dict]] = []
    for name in names:
        path = gate.locate_requirement(root, name, None)
        if path is None or not path.exists():
            print(f"未找到需求：{name}（docs/requirements/*-{name}.md）。"
                  f"先执行 `sean start {name}`。", file=sys.stderr)
            return 2
        src = read_source(path)
        if not src["behaviors"]:
            print(f"需求 {name} 的 Behaviors 为空或未带 R 编号，无法汇总。", file=sys.stderr)
            return 2
        srcs.append((name, src))

    out_path = existing or (root / "docs" / "requirements"
                            / f"{date.today().isoformat()}-{args.name}.md")
    if out_path.exists() and not args.force and not args.dry_run:
        print(f"{out_path} 已存在。用 --force 重新汇总（编号不变），或换一个汇总名。",
              file=sys.stderr)
        return 2

    prev = load_prev_mapping(out_path) if out_path.exists() else {}
    text, rows, warnings, added, removed = build(args.name, srcs, prev)

    for w in warnings:
        print(f"  warn: {w}", file=sys.stderr)

    if args.dry_run:
        print(text)
        return 0

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(text, encoding="utf-8")

    print(f"已汇总 {len(names)} 条需求 → {out_path}（共 {len(rows)} 条 R）")
    if args.verbose or len(rows) <= 12:
        for r in rows:
            print(f"  {r['new']}  ← {r['source']} {r['old']}  {r['desc'][:40]}")
    else:
        print(f"  全量映射 {len(rows)} 行见文件「来源映射」节（--verbose 可打印）")
    if added:
        print(f"  新增编号: {fmt_ids(added)}")
    if removed:
        print(f"  作废编号: {fmt_ids(removed)}（已写入变更记录，编号永久留空）")
    print(f"下一步: sean design {args.name}")

    if not args.no_state:
        state = Path(__file__).resolve().parent / "sean_state.py"
        rel = out_path.relative_to(root).as_posix()
        r = subprocess.run(
            [sys.executable, str(state), "--project-root", str(root),
             "create", args.name, "--requirement", rel, "--set-active"],
            capture_output=True, text=True)
        if r.returncode != 0:
            print("  （state 未创建：可能还没 `sean init`，可稍后手动 create）",
                  file=sys.stderr)

    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
