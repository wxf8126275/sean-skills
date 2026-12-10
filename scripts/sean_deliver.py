#!/usr/bin/env python3
"""sean_deliver.py — 交付单：交付内容 + 证据 + 运行说明骨架。

前置：验收单必须已勾选「验收通过」，否则拒绝生成（exit 1）。

脚本只负责**事实**（需求↔方案追溯、客观项、手工用例、原型入口）；
「怎么运行」「已知限制」「后续建议」留 TODO 给 AI 填——那需要读代码，不该由脚本猜。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sean_accept as accept  # noqa: E402
import sean_gate as gate  # noqa: E402

DELIVER_DIR = Path("docs") / "deliveries"
ACCEPTED_RE = re.compile(r"-\s*\[[xX]\]\s*\*\*验收通过\*\*")
TODO = "<!-- TODO(ai):"


def latest_acceptance(root: Path, feature: str) -> Path | None:
    d = root / "docs" / "acceptance"
    if not d.is_dir():
        return None
    files = sorted(d.glob(f"*-{feature}.md"))
    return files[-1] if files else None


def is_accepted(path: Path | None) -> bool:
    if path is None or not path.exists():
        return False
    return ACCEPTED_RE.search(path.read_text(encoding="utf-8")) is not None


def spec_items(root: Path, feature: str) -> list[tuple[str, str]]:
    """方案的 S 条目：[(S-01, 描述)]。"""
    spec_path = gate.locate_spec(root, feature)
    if not spec_path or not spec_path.exists():
        return []
    block = gate.pick_section(gate.split_sections(spec_path.read_text(encoding="utf-8")),
                              gate.SPEC_SECTIONS)
    if not block:
        return []
    out: list[tuple[str, str]] = []
    for line in gate.bullet_lines(block):
        m = gate.SID_RE.search(line)
        if not m:
            continue
        desc = re.sub(r"^\s*\*\*S-\d+\*\*\s*", "", line).strip()
        out.append((f"S-{int(m.group(1)):02d}", desc or line))
    return out


def trace_pairs(root: Path, feature: str) -> dict[str, list[str]]:
    """R → [S...] 映射，用于交付单里直出"这条需求落在哪个方案"。"""
    spec_path = gate.locate_spec(root, feature)
    if not spec_path or not spec_path.exists():
        return {}
    block = gate.pick_section(gate.split_sections(spec_path.read_text(encoding="utf-8")),
                              gate.TRACE_SECTIONS)
    if not block:
        return {}
    pairs: dict[str, list[str]] = {}
    for row in gate.parse_trace_table(block):
        for r in row["r"]:
            pairs.setdefault(r, []).extend(row["s"])
    return pairs


def build(root: Path, feature: str) -> dict:
    acc = accept.check_objective(root, feature)
    acc_path = latest_acceptance(root, feature)
    accepted = is_accepted(acc_path)

    block_open = [
        c for c in acc["checks"] if c["status"] == "FAIL"
    ]
    warnings = [c for c in acc["checks"] if c["status"] == "WARN"]

    return {
        "feature": feature,
        "date": date.today().isoformat(),
        "requirement": acc["requirement"],
        "spec": acc["spec"],
        "acceptance": accept.rel(acc_path, root),
        "accepted": accepted,
        "requirements": acc["requirements"],
        "spec_items": spec_items(root, feature),
        "trace": trace_pairs(root, feature),
        "checks": acc["checks"],
        "manual": acc["manual"],
        "prototype": acc["prototype"],
        "blockers": block_open,
        "warnings": warnings,
        "verdict": "READY" if accepted and not block_open else "NOT_ACCEPTED",
    }


def render(res: dict) -> str:
    L: list[str] = []
    L.append(f"# 交付单：{res['feature']}")
    L.append("")
    L.append(f"> **交付日期**：{res['date']}")
    L.append(f"> **需求**：`{res['requirement'] or '未找到'}`")
    L.append(f"> **方案**：`{res['spec'] or '未找到'}`")
    L.append(f"> **验收单**：`{res['acceptance'] or '无'}`"
             f"（{'已签字通过' if res['accepted'] else '**未签字**'}）")
    L.append(f"> **状态**：**{res['verdict']}**")
    L.append("")
    L.append("---")
    L.append("")

    # 一、交付内容
    L.append("## 一、交付内容")
    L.append("")
    L.append("| 编号 | 需求 | 对应方案 |")
    L.append("|---|---|---|")
    for rid, desc in res["requirements"]:
        sids = ", ".join(dict.fromkeys(res["trace"].get(rid, []))) or "—"
        L.append(f"| {rid} | {desc} | {sids} |")
    L.append("")
    if res["spec_items"]:
        L.append("<details><summary>方案条目（点开看实现方式）</summary>")
        L.append("")
        for sid, desc in res["spec_items"]:
            L.append(f"- **{sid}** {desc}")
        L.append("")
        L.append("</details>")
        L.append("")

    # 二、证据
    L.append("## 二、证据")
    L.append("")
    L.append("| 检查 | 结果 | 说明 |")
    L.append("|---|---|---|")
    for c in res["checks"]:
        L.append(f"| {c['name']} | {c['status']} | {c['detail']} |")
    L.append("")

    # 三、怎么运行
    L.append("## 三、怎么运行")
    L.append("")
    L.append(f"{TODO} 写清安装依赖、首次初始化、启动命令。"
             "要求：不懂代码的人能复制粘贴跑通，不出现\"先配置环境变量\"这类悬空指示。 -->")
    L.append("")

    # 四、怎么验收
    L.append("## 四、怎么验收（给对方的话）")
    L.append("")
    if res["prototype"]:
        L.append(f"1. 双击打开 `{res['prototype'][0]}`，走一遍主流程。")
    else:
        L.append("1. 本次无原型，按下述步骤手工验证。")
    for i, step in enumerate(res["manual"], start=2):
        L.append(f"{i}. {step}")
    L.append("")

    # 五、已知限制
    L.append("## 五、已知限制")
    L.append("")
    auto = [f"- {c['name']}：{c['detail']}" for c in res["warnings"]]
    auto += [f"- **阻断** {c['name']}：{c['detail']}" for c in res["blockers"]]
    L.extend(auto or ["- 客观项无遗留。"])
    L.append("")
    L.append(f"{TODO} 补充客观项看不出的限制（性能边界、并发上限、仅支持某版本浏览器等）。 -->")
    L.append("")

    # 六、后续建议
    L.append("## 六、后续建议")
    L.append("")
    L.append(f"{TODO} 列出交付后的下一步（可继续迭代的点、需要观察的指标、暂缓的需求）。 -->")
    L.append("")
    return "\n".join(L)


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="sean_deliver.py", description="生成交付单（需验收单已签字）")
    p.add_argument("feature")
    p.add_argument("--project-root", default=".")
    p.add_argument("--write", action="store_true", help="落盘到 docs/deliveries/<date>-<feature>.md")
    p.add_argument("--json", action="store_true")
    p.add_argument("--force", action="store_true", help="验收单未签字也生成（仅供预览）")
    args = p.parse_args(argv)

    root = gate.find_root(Path(args.project_root))
    res = build(root, args.feature)

    if res["verdict"] != "READY" and not args.force and args.write:
        if res["acceptance"] is None:
            print("拒绝生成：未找到验收单。先执行 `sean accept "
                  f"{args.feature}` 并让对方签字。")
        elif not res["accepted"]:
            print(f"拒绝生成：验收单 {res['acceptance']} 未勾选「验收通过」。")
        else:
            print("拒绝生成：客观项仍有阻断项：" +
                  "；".join(f"{c['code']} {c['detail']}" for c in res["blockers"]))
        return 1

    if args.write:
        out = root / DELIVER_DIR / f"{res['date']}-{args.feature}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(render(res), encoding="utf-8")
        print(f"交付单已生成: {out}")
        if res["verdict"] != "READY":
            print("注意：验收未完成，本单仅供预览。")
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif not args.write:
        print(render(res))

    if args.force:
        return 0
    return 0 if res["verdict"] == "READY" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
