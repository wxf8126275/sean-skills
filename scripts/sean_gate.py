#!/usr/bin/env python3
"""
sean_gate.py — 需求门禁机械判定（一期：需求定型）

设计原则：
  1. 只读需求 Markdown，不读 state —— 文档是唯一真源，零 schema 变更。
  2. 判定全部可机械完成，不依赖 AI 自评。
  3. 退出码 0 = 无 error（可有 warn）；1 = 有 error。

用法:
  python3 sean_gate.py <project_root> <feature> [--json] [--quiet]
  python3 sean_gate.py . exam-system --requirement docs/requirements/2026-12-10-exam-system.md

检查项:
  E1 需求文件存在且非空
  E2 Behaviors 节存在且非空
  E3 Behaviors 每条以 `R-xx` 编号开头
  E4 编号唯一、连续（R-01, R-02, ...）
  E5 Acceptance Criteria 节存在且非空
  E6 每条验收标准带 `→ verifiable by <...>`
  E7 定型为 FROZEN 时必须有「确认人」与「定型时间」
  W1 未定型（`定型：DRAFT` 或缺失）
  W2 编号非两位格式（如 `R-1`）
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# ---------------------------------------------------------------- 常量

# 注意：头部字段一律用 [ \t]* 而非 \s*，否则会跨行吞掉下一行。
FROZEN_RE = re.compile(r"^[ \t]*>[ \t]*\*\*定型\*\*[ \t]*[：:][ \t]*(FROZEN|DRAFT)", re.M | re.I)
CONFIRMED_RE = re.compile(r"^[ \t]*>[ \t]*\*\*确认人\*\*[ \t]*[：:][ \t]*(.+?)[ \t]*$", re.M)
FROZEN_AT_RE = re.compile(r"^[ \t]*>[ \t]*\*\*定型时间\*\*[ \t]*[：:][ \t]*(.+?)[ \t]*$", re.M)

RID_RE = re.compile(r"\bR-(\d{1,3})\b")
RID_STRICT_RE = re.compile(r"^R-(\d{2})$")
SID_RE = re.compile(r"\bS-(\d{1,3})\b")

VERIFIABLE_RE = re.compile(r"→\s*verifiable\s*by\s*\S", re.I)

SECTION_RE = re.compile(r"^##\s+(.+?)\s*$", re.M)

# 节名别名：中英文都接受，避免因标题措辞不同误判
SPEC_SECTIONS = ("方案条目", "方案", "solution", "solution items", "specs")
TRACE_SECTIONS = ("追溯矩阵", "追溯", "traceability", "trace matrix", "trace")
PAGE_SECTIONS = ("页面清单", "页面", "pages", "page index")


# ---------------------------------------------------------------- 文件定位

def find_root(start: Path) -> Path:
    """向上查找已有 docs/，找不到则用 start。"""
    cur = start.resolve()
    for candidate in [cur, *cur.parents]:
        if (candidate / "docs").is_dir():
            return candidate
    return cur


def locate_requirement(root: Path, feature: str, explicit: str | None) -> Path | None:
    """按优先级定位需求文件：显式参数 > state 记录 > 目录 glob 最新。"""
    if explicit:
        p = Path(explicit)
        return p if p.is_absolute() else (root / p)

    detail = root / "docs" / ".sean" / "features" / f"{feature}.json"
    if detail.exists():
        try:
            data = json.loads(detail.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            data = {}
        req = data.get("requirement")
        # 兼容：requirement 可能是字符串路径，也可能是含 path 的对象
        if isinstance(req, dict):
            req = req.get("path")
        if isinstance(req, str) and req.strip():
            cand = Path(req)
            cand = cand if cand.is_absolute() else (root / cand)
            if cand.exists():
                return cand

    d = root / "docs" / "requirements"
    if not d.is_dir():
        return None
    exact = sorted(d.glob(f"*-{feature}.md"))
    if exact:
        return exact[-1]
    loose = [f for f in sorted(d.glob("*.md")) if feature in f.stem]
    return loose[-1] if loose else None


# ---------------------------------------------------------------- 解析

def split_sections(text: str) -> dict[str, str]:
    """按 `## 标题` 切块，key 为小写标题。"""
    sections: dict[str, str] = {}
    matches = list(SECTION_RE.finditer(text))
    for i, m in enumerate(matches):
        title = m.group(1).strip().lower()
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        sections[title] = text[start:end]
    return sections


def bullet_lines(block: str) -> list[str]:
    """取 markdown 列表项正文（支持 - 与 *）。"""
    out: list[str] = []
    for raw in block.splitlines():
        line = raw.strip()
        if line.startswith("- ") or line.startswith("* "):
            out.append(line[2:].strip())
    return out


def extract_ids(items: list[str], pattern: re.Pattern = RID_RE) -> list[str]:
    """提取编号的**原始形态**（不规范化，供格式告警使用）。"""
    ids: list[str] = []
    for item in items:
        for m in pattern.finditer(item):
            ids.append(m.group(0))
    return ids


def extract_raw_ids(items: list[str]) -> list[str]:
    return extract_ids(items, RID_RE)


def parse_meta(text: str) -> dict:
    frozen_m = FROZEN_RE.search(text)
    confirmed_m = CONFIRMED_RE.search(text)
    frozen_at_m = FROZEN_AT_RE.search(text)

    def clean(m) -> str | None:
        if not m:
            return None
        val = (m.group(1) or "").strip()
        # 模板占位符或空值视为未填
        if not val or val.startswith("{{") or val in ("-", "—", "TODO"):
            return None
        return val

    return {
        "frozen": bool(frozen_m and frozen_m.group(1).upper() == "FROZEN"),
        "frozen_declared": bool(frozen_m),
        "confirmed_by": clean(confirmed_m),
        "frozen_at": clean(frozen_at_m),
    }


def pick_section(sections: dict[str, str], names: tuple[str, ...]) -> str | None:
    """按别名取节内容（节标题已 lower）。先精确匹配，再包含匹配。"""
    for name in names:
        if name in sections:
            return sections[name]
    for key, body in sections.items():
        if any(name in key for name in names):
            return body
    return None


def locate_spec(root: Path, feature: str) -> Path | None:
    """定位方案文件：docs/specs/*-<feature>.md。"""
    d = root / "docs" / "specs"
    if not d.is_dir():
        return None
    exact = sorted(d.glob(f"*-{feature}.md"))
    if exact:
        return exact[-1]
    loose = [f for f in sorted(d.glob("*.md")) if feature in f.stem]
    return loose[-1] if loose else None


def parse_trace_table(block: str) -> list[dict]:
    """解析追溯矩阵表格，自动跳过表头、分隔行与无效行。"""
    rows: list[dict] = []
    for raw in block.splitlines():
        line = raw.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 2:
            continue
        if all(set(c) <= set("-: ") for c in cells):
            continue
        r_ids = [f"R-{int(m.group(1)):02d}" for m in RID_RE.finditer(cells[0])]
        s_ids = [f"S-{int(m.group(1)):02d}" for m in SID_RE.finditer(cells[1])]
        if not r_ids or not s_ids:
            continue
        rows.append({"r": r_ids, "s": s_ids, "note": cells[2] if len(cells) > 2 else ""})
    return rows


def requirement_ids(text: str) -> list[str]:
    """需求 Behaviors 里的 R 编号（规范化两位、去重排序）。"""
    sec = split_sections(text).get("behaviors")
    if not sec:
        return []
    raw = extract_raw_ids(bullet_lines(sec))
    nums = sorted({int(m.group(1)) for r in raw for m in [re.match(r"R-(\d{1,3})", r)] if m})
    return [f"R-{n:02d}" for n in nums]


# ---------------------------------------------------------------- 判定

def check(root: Path, feature: str, req_path: Path | None) -> dict:
    errors: list[dict] = []
    warnings: list[dict] = []

    def err(code: str, msg: str) -> None:
        errors.append({"code": code, "msg": msg})

    def warn(code: str, msg: str) -> None:
        warnings.append({"code": code, "msg": msg})

    result = {
        "feature": feature,
        "requirement": str(req_path) if req_path else None,
        "frozen": False,
        "items": {"total": 0, "ids": [], "contiguous": True, "duplicated": [], "gaps": []},
        "criteria": {"total": 0, "verified": 0, "missing": []},
        "errors": errors,
        "warnings": warnings,
        "verdict": "FAIL",
    }

    # E1
    if req_path is None or not req_path.exists():
        err("E1", f"未找到需求文件（feature={feature}）。用 --requirement 指定路径。")
        return result

    text = req_path.read_text(encoding="utf-8")
    if not text.strip():
        err("E1", f"需求文件为空: {req_path}")
        return result

    sections = split_sections(text)

    # ---- 需求条目
    behaviors_block = sections.get("behaviors")
    behaviors = bullet_lines(behaviors_block) if behaviors_block is not None else []

    # E2
    if behaviors_block is None:
        err("E2", "缺 `## Behaviors` 节。")
    elif not behaviors:
        err("E2", "`## Behaviors` 为空，至少需要一条。")

    # E3
    raw_ids = extract_raw_ids(behaviors)
    if behaviors:
        missing_ids = [b for b in behaviors if not RID_RE.search(b)]
        if missing_ids:
            err("E3", f"{len(missing_ids)} 条 Behavior 未带 `R-xx` 编号，首条: 「{missing_ids[0][:40]}」")

    # E4
    if raw_ids:
        nums_all = [int(m.group(1)) for r in raw_ids for m in [re.match(r"R-(\d{1,3})", r)] if m]
        nums = sorted(set(nums_all))
        duplicated = [f"R-{n:02d}" for n in nums if nums_all.count(n) > 1]
        gaps = [f"R-{n:02d}" for n in range(1, max(nums) + 1) if n not in nums]

        result["items"] = {
            "total": len(nums),
            "ids": [f"R-{n:02d}" for n in nums],
            "contiguous": not gaps,
            "duplicated": duplicated,
            "gaps": gaps,
        }
        if duplicated:
            err("E4", f"编号重复: {', '.join(duplicated)}")
        if gaps:
            err("E4", f"编号不连续，缺失: {', '.join(gaps)}")

        # W2
        bad_fmt = sorted({r for r in raw_ids if not RID_STRICT_RE.match(r)})
        if bad_fmt:
            warn("W2", f"编号非两位格式: {', '.join(bad_fmt)}（建议 R-01）")

    # ---- 验收标准
    ac_block = sections.get("acceptance criteria")
    criteria = bullet_lines(ac_block) if ac_block is not None else []

    # E5
    if ac_block is None:
        err("E5", "缺 `## Acceptance Criteria` 节。")
    elif not criteria:
        err("E5", "`## Acceptance Criteria` 为空，需求不可验收。")

    # E6
    missing_verify = [c for c in criteria if not VERIFIABLE_RE.search(c)]
    if criteria:
        result["criteria"] = {
            "total": len(criteria),
            "verified": len(criteria) - len(missing_verify),
            "missing": [c[:40] for c in missing_verify],
        }
        if missing_verify:
            err("E6", f"{len(missing_verify)} 条验收标准缺 `→ verifiable by ...`，首条: 「{missing_verify[0][:40]}」")

    # E7 / W1
    meta = parse_meta(text)
    result["frozen"] = meta["frozen"]
    if meta["frozen"]:
        if not meta["confirmed_by"]:
            err("E7", "已定型为 FROZEN，但缺「确认人」。")
        if not meta["frozen_at"]:
            err("E7", "已定型为 FROZEN，但缺「定型时间」。")
    else:
        warn("W1", "需求未定型（`定型：DRAFT`），进入 plan 前应先冻结。")

    result["verdict"] = "FAIL" if errors else ("WARN" if warnings else "PASS")
    return result


def check_design(root: Path, feature: str, spec_path: Path | None,
                 req_ids: list[str], allow_no_prototype: bool = False) -> dict:
    """方案阶段门禁：S 条目 + 追溯矩阵完整性 + 可点击原型。"""
    errors: list[dict] = []
    warnings: list[dict] = []

    def err(code: str, msg: str) -> None:
        errors.append({"code": code, "msg": msg})

    def warn(code: str, msg: str) -> None:
        warnings.append({"code": code, "msg": msg})

    result = {
        "spec": str(spec_path) if spec_path else None,
        "items": {"total": 0, "ids": [], "contiguous": True, "duplicated": [], "gaps": []},
        "trace": {"rows": 0, "covered": [], "uncovered": list(req_ids), "dangling": []},
        "prototype": None,
        "errors": errors,
        "warnings": warnings,
        "verdict": "FAIL",
    }

    # D1
    if spec_path is None or not spec_path.exists():
        err("D1", f"未找到方案文件（docs/specs/*-{feature}.md）。先执行 `sean design {feature}`。")
        return result

    text = spec_path.read_text(encoding="utf-8")
    sections = split_sections(text)

    # D2 方案条目
    spec_block = pick_section(sections, SPEC_SECTIONS)
    items = bullet_lines(spec_block) if spec_block is not None else []
    if spec_block is None:
        err("D2", "缺「方案条目」节。")
    elif not items:
        err("D2", "「方案条目」为空，至少需要一条 S。")
    missing_sid = [i for i in items if not SID_RE.search(i)]
    if missing_sid:
        err("D2", f"{len(missing_sid)} 条方案未带 `S-xx` 编号，首条: 「{missing_sid[0][:40]}」")

    # D3 编号唯一、连续
    raw_sids = extract_ids(items, SID_RE)
    if raw_sids:
        s_nums = [int(m.group(1)) for r in raw_sids for m in [re.match(r"S-(\d{1,3})", r)] if m]
        s_uniq = sorted(set(s_nums))
        duplicated = [f"S-{n:02d}" for n in s_uniq if s_nums.count(n) > 1]
        gaps = [f"S-{n:02d}" for n in range(1, max(s_uniq) + 1) if n not in s_uniq]
        result["items"] = {
            "total": len(s_uniq),
            "ids": [f"S-{n:02d}" for n in s_uniq],
            "contiguous": not gaps,
            "duplicated": duplicated,
            "gaps": gaps,
        }
        if duplicated:
            err("D3", f"方案编号重复: {', '.join(duplicated)}")
        if gaps:
            err("D3", f"方案编号不连续，缺失: {', '.join(gaps)}")

    # D4 追溯矩阵
    trace_block = pick_section(sections, TRACE_SECTIONS)
    rows = parse_trace_table(trace_block) if trace_block else []
    if trace_block is None:
        err("D4", "缺「追溯矩阵」节，每条 R 必须映射到 S。")
    elif not rows:
        err("D4", "追溯矩阵无可解析行（格式应为 `| R-01 | S-01 | 说明 |`）。")

    # D5 需求覆盖
    covered = sorted({r for row in rows for r in row["r"]})
    uncovered = [r for r in req_ids if r not in covered]

    # D6 悬空引用
    declared_s = set(result["items"]["ids"])
    used_s = {s for row in rows for s in row["s"]}
    dangling_s = sorted(used_s - declared_s)
    dangling_r = sorted(set(covered) - set(req_ids))

    result["trace"] = {
        "rows": len(rows),
        "covered": covered,
        "uncovered": uncovered,
        "dangling": dangling_r + dangling_s,
    }
    if uncovered:
        err("D5", f"{len(uncovered)} 条需求无对应方案: {', '.join(uncovered)}")
    if dangling_s:
        err("D6", f"矩阵引用了不存在的方案条目: {', '.join(dangling_s)}")
    if dangling_r:
        err("D6", f"矩阵引用了不存在的需求: {', '.join(dangling_r)}")

    # D7 可点击原型
    proto_dir = root / "prototype" / feature
    htmls = sorted(proto_dir.glob("*.html")) if proto_dir.is_dir() else []
    result["prototype"] = {"dir": str(proto_dir), "files": [p.name for p in htmls]}
    if not htmls:
        msg = f"未找到可点击原型（{proto_dir}/*.html）。"
        if allow_no_prototype:
            warn("D7", msg + "已按 --allow-no-prototype 降级。")
        else:
            err("D7", msg + "方案交付的核心是能点的原型。")

    result["verdict"] = "FAIL" if errors else ("WARN" if warnings else "PASS")
    return result


def run_stage(root: Path, feature: str, stage: str = "requirement",
              req_path: Path | None = None, spec_path: Path | None = None,
              allow_no_prototype: bool = False) -> dict:
    """按阶段串行判定：design 阶段必须先过 requirement。"""
    if req_path is None:
        req_path = locate_requirement(root, feature, None)

    res = check(root, feature, req_path)
    if stage != "design":
        res["stage"] = "requirement"
        return res

    req_ids: list[str] = []
    if req_path and req_path.exists():
        req_ids = requirement_ids(req_path.read_text(encoding="utf-8"))

    if spec_path is None:
        spec_path = locate_spec(root, feature)

    design = check_design(root, feature, spec_path, req_ids, allow_no_prototype)
    res["stage"] = "design"
    res["design"] = design
    res["errors"] = res["errors"] + design["errors"]
    res["warnings"] = res["warnings"] + design["warnings"]
    res["verdict"] = "FAIL" if res["errors"] else ("WARN" if res["warnings"] else "PASS")
    return res


# ---------------------------------------------------------------- 渲染

def render(res: dict) -> str:
    stage = res.get("stage", "requirement")
    lines: list[str] = []
    lines.append(f"sean_gate · {res['feature']} [{stage}]")
    lines.append(f"需求: {res['requirement'] or '(未找到)'}")

    meta = "FROZEN" if res["frozen"] else "DRAFT (未定型)"
    lines.append(f"定型: {meta}")

    items = res["items"]
    if items["total"]:
        mark = "✓" if items["contiguous"] and not items["duplicated"] else "✗"
        span = f"{items['ids'][0]} … {items['ids'][-1]}" if len(items["ids"]) > 1 else items["ids"][0]
        lines.append(f"[R 条目] {items['total']} 条 {span} {mark}")
    else:
        lines.append("[R 条目] 0 条 ✗")

    crit = res["criteria"]
    if crit["total"]:
        mark = "✓" if not crit["missing"] else "✗"
        lines.append(f"[验收标准] {crit['total']} 条，{crit['verified']} 条带验证方式 {mark}")
    else:
        lines.append("[验收标准] 0 条 ✗")

    design = res.get("design")
    if design:
        lines.append(f"方案: {design['spec'] or '(未找到)'}")

        s_items = design["items"]
        if s_items["total"]:
            mark = "✓" if s_items["contiguous"] and not s_items["duplicated"] else "✗"
            span = (f"{s_items['ids'][0]} … {s_items['ids'][-1]}"
                    if len(s_items["ids"]) > 1 else s_items["ids"][0])
            lines.append(f"[S 条目] {s_items['total']} 条 {span} {mark}")
        else:
            lines.append("[S 条目] 0 条 ✗")

        trace = design["trace"]
        if trace["rows"]:
            mark = "✓" if not trace["uncovered"] and not trace["dangling"] else "✗"
            lines.append(f"[追溯矩阵] {trace['rows']} 行，覆盖 {len(trace['covered'])} 条需求 {mark}")
            if trace["uncovered"]:
                lines.append(f"           未覆盖需求: {', '.join(trace['uncovered'])}")
            if trace["dangling"]:
                lines.append(f"           悬空引用: {', '.join(trace['dangling'])}")
        else:
            lines.append("[追溯矩阵] 0 行 ✗")

        proto = design["prototype"] or {}
        if proto.get("files"):
            lines.append(f"[原型] {len(proto['files'])} 个页面 ✓")
        else:
            lines.append("[原型] 无可点击原型 ✗")

    for e in res["errors"]:
        lines.append(f"  error {e['code']}: {e['msg']}")
    for w in res["warnings"]:
        lines.append(f"  warn  {w['code']}: {w['msg']}")

    lines.append(f"result: {res['verdict']} ({len(res['errors'])} error, {len(res['warnings'])} warn)")
    return "\n".join(lines)


# ---------------------------------------------------------------- CLI

def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="sean_gate.py", description="sean 门禁机械判定")
    p.add_argument("feature", help="feature 名称")
    p.add_argument("--project-root", default=".", help="项目根目录（默认 cwd，自动向上查找 docs/）")
    p.add_argument("--stage", choices=["requirement", "design"], default="requirement",
                   help="判定阶段：requirement（需求定型）/ design（方案+追溯+原型）")
    p.add_argument("--requirement", help="显式指定需求文件（覆盖自动定位）")
    p.add_argument("--spec", help="显式指定方案文件（覆盖自动定位）")
    p.add_argument("--allow-no-prototype", action="store_true", help="design 阶段无原型时降级为 warn")
    p.add_argument("--json", action="store_true", help="输出 JSON")
    p.add_argument("--quiet", action="store_true", help="仅在有 error 时输出")
    args = p.parse_args(argv)

    root = find_root(Path(args.project_root))
    req_path = locate_requirement(root, args.feature, args.requirement)
    spec_path = None
    if args.spec:
        spec_path = Path(args.spec)
        spec_path = spec_path if spec_path.is_absolute() else (root / spec_path)

    res = run_stage(root, args.feature, args.stage, req_path, spec_path,
                    args.allow_no_prototype)

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif not (args.quiet and not res["errors"]):
        print(render(res))

    return 1 if res["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
