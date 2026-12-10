#!/usr/bin/env python3
"""sean_accept.py — 验收单生成器。

原则：**能机器判的机器判，只把机器判不了的交给人。**

- 客观项 A1~A7：脚本判定（需求、追溯、任务、测试、bug、finding、原型）
- 主观项：留空给人勾（逐条确认需求 + 手工用例 + 原型走查）

不读代码，只读需求 / 方案 / state / prototype。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sean_gate as gate  # noqa: E402

ACCEPT_DIR = Path("docs") / "acceptance"


def read_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def requirement_items(text: str) -> list[tuple[str, str]]:
    """[(R-01, 描述)]"""
    sec = gate.split_sections(text).get("behaviors")
    if not sec:
        return []
    out: list[tuple[str, str]] = []
    for line in gate.bullet_lines(sec):
        m = gate.RID_RE.search(line)
        if not m:
            continue
        desc = re.sub(r"^\s*\*\*R-\d+\*\*\s*", "", line).strip()
        out.append((f"R-{int(m.group(1)):02d}", desc or line))
    return out


def manual_steps(text: str) -> list[str]:
    """验收标准里标注 `verifiable by manual` 的条目 → 人话用例（剥掉机器后缀）。"""
    sec = gate.split_sections(text).get("acceptance criteria")
    if not sec:
        return []
    steps: list[str] = []
    for line in gate.bullet_lines(sec):
        if not re.search(r"verifiable\s+by\s+manual", line, re.I):
            continue
        desc = re.sub(r"^\[[ xX]\]\s*", "", line)
        desc = re.sub(r"\s*→\s*verifiable\s+by\s+manual\s*", " ", desc, flags=re.I)
        desc = re.sub(r"\(\s*(R-\d+)\s*\)", r"（\1）", desc)
        steps.append(desc.strip())
    return steps


def rel(p: Path | None, root: Path) -> str | None:
    if p is None:
        return None
    try:
        return str(p.relative_to(root))
    except ValueError:
        return str(p)


def check_objective(root: Path, feature: str) -> dict:
    checks: list[dict] = []

    def add(code: str, name: str, status: str, detail: str) -> None:
        checks.append({"code": code, "name": name, "status": status, "detail": detail})

    # ---- A1 需求
    req_path = gate.locate_requirement(root, feature, None)
    req_text = req_path.read_text(encoding="utf-8") if req_path and req_path.exists() else ""

    if not req_text:
        add("A1", "需求门禁", "FAIL", "未找到需求文件")
    else:
        req_res = gate.check(root, feature, req_path)
        meta = gate.parse_meta(req_text)
        if req_res["verdict"] == "FAIL":
            add("A1", "需求门禁", "FAIL", "；".join(e["msg"] for e in req_res["errors"][:2]))
        elif not meta["frozen"]:
            add("A1", "需求门禁", "FAIL", "需求未冻结（定型不是 FROZEN）")
        else:
            add("A1", "需求门禁", "PASS", f"FROZEN，确认人 {meta['confirmed_by']}")

    req_ids = gate.requirement_ids(req_text) if req_text else []

    # ---- A2 追溯
    spec_path = gate.locate_spec(root, feature)
    if not spec_path or not spec_path.exists():
        add("A2", "追溯矩阵", "FAIL", "未找到方案文件")
    elif not req_ids:
        add("A2", "追溯矩阵", "SKIP", "需求无 R 条目")
    else:
        spec_text = spec_path.read_text(encoding="utf-8")
        block = gate.pick_section(gate.split_sections(spec_text), gate.TRACE_SECTIONS)
        rows = gate.parse_trace_table(block) if block else []
        covered = {r for row in rows for r in row["r"]}
        uncovered = [r for r in req_ids if r not in covered]
        if uncovered:
            add("A2", "追溯矩阵", "FAIL", f"{len(uncovered)} 条需求无方案: {', '.join(uncovered)}")
        else:
            add("A2", "追溯矩阵", "PASS", f"{len(req_ids)} 条需求全部有对应方案")

    # ---- state
    feat = read_json(root / "docs" / ".sean" / "features" / f"{feature}.json")
    tasks = (feat or {}).get("tasks") or []

    # ---- A3 任务完成度
    if feat is None:
        add("A3", "任务完成度", "SKIP", "无 state（未用 sean run 执行）")
    elif not tasks:
        add("A3", "任务完成度", "SKIP", "state 中无 task")
    else:
        bad = [t for t in tasks if t.get("status") != "done"]
        if bad:
            names = ", ".join(f"T{t.get('id')}({t.get('status')})" for t in bad[:5])
            add("A3", "任务完成度", "FAIL", f"{len(bad)}/{len(tasks)} 未完成: {names}")
        else:
            add("A3", "任务完成度", "PASS", f"{len(tasks)}/{len(tasks)} done")

    # ---- A4 测试
    if feat is None:
        add("A4", "测试结果", "SKIP", "无 state")
    else:
        passed = sum(int(t.get("tests_passed") or 0) for t in tasks)
        total = sum(int(t.get("tests_total") or 0) for t in tasks)
        if total == 0:
            add("A4", "测试结果", "FAIL", "没有任何测试记录（tests_total=0）")
        elif passed < total:
            add("A4", "测试结果", "FAIL", f"{passed}/{total} 通过")
        else:
            add("A4", "测试结果", "PASS", f"{passed}/{total} 通过")

    # ---- A5 遗留缺陷
    bugs = (feat or {}).get("bugs") or []
    open_bugs = [b for b in bugs if b.get("status") in ("open", "fixing")]
    if feat is None:
        add("A5", "遗留缺陷", "SKIP", "无 state")
    elif open_bugs:
        add("A5", "遗留缺陷", "FAIL", f"{len(open_bugs)} 个 bug 未修复")
    else:
        add("A5", "遗留缺陷", "PASS", "无遗留 bug")

    # ---- A6 评审发现
    findings = (feat or {}).get("findings") or []
    open_f = [f for f in findings if f.get("status") == "open"]
    high = [f for f in open_f if f.get("severity") == "high"]
    if feat is None:
        add("A6", "评审发现", "SKIP", "无 state")
    elif high:
        add("A6", "评审发现", "FAIL", f"{len(high)} 个 high finding 未处理")
    elif open_f:
        add("A6", "评审发现", "WARN", f"{len(open_f)} 个非阻断 finding 未处理")
    else:
        add("A6", "评审发现", "PASS", "无未处理 finding")

    # ---- A7 原型（index.html 优先作为入口）
    proto_dir = root / "prototype" / feature
    htmls = (sorted(proto_dir.glob("*.html"), key=lambda p: (p.name != "index.html", p.name))
             if proto_dir.is_dir() else [])
    if htmls:
        add("A7", "可点击原型", "PASS", f"{len(htmls)} 个页面")
    else:
        add("A7", "可点击原型", "WARN", "无原型，验收只能靠文字描述")

    failed = [c for c in checks if c["status"] == "FAIL"]
    return {
        "feature": feature,
        "requirement": rel(req_path, root),
        "spec": rel(spec_path, root),
        "date": date.today().isoformat(),
        "checks": checks,
        "requirements": requirement_items(req_text) if req_text else [],
        "manual": manual_steps(req_text) if req_text else [],
        "prototype": [str(p.relative_to(root)) for p in htmls],
        "verdict": "NOT_READY" if failed else "READY_FOR_UAT",
    }


def render(res: dict) -> str:
    lines: list[str] = []
    lines.append(f"# 验收单：{res['feature']}")
    lines.append("")
    lines.append(f"> **需求**：`{res['requirement'] or '未找到'}`")
    lines.append(f"> **方案**：`{res['spec'] or '未找到'}`")
    lines.append(f"> **生成日期**：{res['date']}")
    lines.append(f"> **客观项结论**：**{res['verdict']}**")
    lines.append("")
    lines.append("---")
    lines.append("")

    lines.append("## 一、客观项（脚本判定，你不用看代码）")
    lines.append("")
    lines.append("| 码 | 检查 | 结果 | 说明 |")
    lines.append("|---|---|---|---|")
    for c in res["checks"]:
        icon = {"PASS": "PASS", "FAIL": "**FAIL**", "WARN": "WARN", "SKIP": "SKIP"}[c["status"]]
        lines.append(f"| {c['code']} | {c['name']} | {icon} | {c['detail']} |")
    lines.append("")

    lines.append("## 二、逐条确认需求（只有你能判）")
    lines.append("")
    lines.append("> 每条问自己一句：**这正是我要的吗？** 不确定就填「否」并写原因。")
    lines.append("")
    lines.append("| 编号 | 需求 | 是你要的吗 |")
    lines.append("|---|---|---|")
    for rid, desc in res["requirements"]:
        lines.append(f"| {rid} | {desc} | [ ] 是 &nbsp; [ ] 否 |")
    lines.append("")

    if res["manual"]:
        lines.append("## 三、手工验证（脚本测不了，需要你点一遍）")
        lines.append("")
        for i, step in enumerate(res["manual"], 1):
            lines.append(f"{i}. [ ] {step}")
        lines.append("")

    lines.append("## 四、原型走查")
    lines.append("")
    if res["prototype"]:
        lines.append(f"打开入口：`{res['prototype'][0]}`（双击即可，无需安装任何东西）")
        lines.append("")
        lines.append("- [ ] 能走通主流程，没有卡住的地方")
        lines.append("- [ ] 空态 / 加载 / 失败 三种情况都有交待")
    else:
        lines.append("_本次无原型，跳过。_")
    lines.append("")

    lines.append("## 五、结论")
    lines.append("")
    lines.append("- [ ] **验收通过** —— 可以交付")
    lines.append("- [ ] **不通过**，原因：______________________")
    lines.append("")
    lines.append("签字：__________　日期：__________")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="sean_accept.py", description="生成验收单（客观项脚本判，主观项留给人）")
    p.add_argument("feature")
    p.add_argument("--project-root", default=".")
    p.add_argument("--write", action="store_true", help="落盘到 docs/acceptance/<date>-<feature>.md")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)

    root = gate.find_root(Path(args.project_root))
    res = check_objective(root, args.feature)

    if args.write:
        out = root / ACCEPT_DIR / f"{res['date']}-{args.feature}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(render(res), encoding="utf-8")
        print(f"验收单已生成: {out}")
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif not args.write:
        print(render(res))

    return 1 if res["verdict"] == "NOT_READY" else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
