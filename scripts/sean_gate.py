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
  E4 编号唯一（不复用）
  E5 Acceptance Criteria 节存在且非空
  E6 每条验收标准带 `→ verifiable by <...>`
  E7 定型为 FROZEN 时必须有「确认人」与「定型时间」
  E8 编号空号必须在「变更记录」声明作废（删除条目后留空号，编号不复用）
  E9 「变更记录」条目可追溯（日期 / 谁 / 改了什么 / 为什么 / 影响哪些 R）
  W1 未定型（`定型：DRAFT` 或缺失）
  W2 编号非两位格式（如 `R-1`）
  W4 存在空号但已声明作废

design 阶段追加（方案 + 原型）:
  D1  方案文件存在            D2  方案条目带 S-xx 编号
  D3  S 编号唯一连续          D4  追溯矩阵可解析
  D5  每条 R 被覆盖           D6  矩阵无悬空引用
  D7  可点击原型存在          D8  页面规格含字段/动作
  D9  原型有效行数 ≥150（仅 --prototype 时判）       D10 原型有数据密度
  D11 原型交互绑定 ≥2         D12 页面清单/页面规格/原型文件三向一致（缺清单节即 error）
  D13 自曝弱点可指认影响      D14 假设有阻塞范围、开放问题有默认值（缺节即 error）
  D15 契约层无模糊表述        D16 状态不得自签（REVIEWED 必须有评审报告）

design-review 阶段追加（方案评审报告）:
  V1  报告存在非空            V2  评审对象是当前方案（防过期）
  V3  结论可解析              V4  能力声明三节齐全（做了/没做/通过）
  V5  阻断项四段齐全          V6  阻断项编号唯一连续
  V7  多阻断必须根因归因      V8  返工清单绑 B 编号、否决必给撤销条件
  V9  结论与内容自洽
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

# 变更记录条目：日期 / 谁 / 改了什么 / 为什么 / 影响哪些 R
CHANGE_ENTRY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\s*/\s*.+?/\s*.+?/\s*.+?/\s*.+$")

# 节名别名：中英文都接受，避免因标题措辞不同误判
SPEC_SECTIONS = ("方案条目", "方案", "solution", "solution items", "specs")
TRACE_SECTIONS = ("追溯矩阵", "追溯", "traceability", "trace matrix", "trace")
PAGE_SECTIONS = ("页面清单", "页面", "pages", "page index")
PAGE_SPEC_SECTIONS = ("页面规格", "page specs", "page spec")

# 原型厚度下限：低于此值视为骨架页（CSS/JS 不计入）
PROTO_MIN_LINES = 150
# 数据密度下限：表格行 / 表单控件数 / 列表项数，三者任一达标即可
PROTO_MIN_ROWS = 3
PROTO_MIN_FIELDS = 3
PROTO_MIN_ITEMS = 5
# 交互绑定下限：少于 2 处说明按钮点了没反应
PROTO_MIN_BINDINGS = 2

# 原型文件引用：页面清单与页面规格用它做「同一页」的锚点（比页名可靠）
PROTO_REF_RE = re.compile(r"prototype/[\w./\-]+\.html", re.I)
# 弱点条目必须指认受影响编号，否则不是弱点
IMPACT_ID_RE = re.compile(r"\b(?:S|R|P|GAP)-\d{1,3}\b")
# 契约层禁用的模糊表述：写了等于没写
VAGUE_WORDS = ("尽量", "适当", "友好地", "合理地", "更好地", "较快", "若干")
# 占位值：填了等于没填，评审据此得出的结论是假的
PLACEHOLDER_VALUES = ("", "—", "-", "待确认", "待定", "待填", "tbd", "n/a", "?")

# 方案评审报告
DESIGN_VERDICT_RE = re.compile(r"结论\**\s*[:：]\s*\**\s*(PASS|CONCERNS|REJECT)", re.I)
DESIGN_B_RE = re.compile(r"^B-(\d{1,3})\b")
# 阻断项四段：缺任何一段，返工方无法定位，复核方无法验证
BLOCKER_FIELDS = ("位置", "原文", "影响", "建议")

# 方案状态机：DRAFT（起草）→ REVIEWED（AI 独立评审完即交付）
SPEC_STATUS_RE = re.compile(
    r"^[ \t]*>[ \t]*\*\*状态\*\*[ \t]*[：:][ \t]*\**\s*(DRAFT|REVIEWED)\b",
    re.M | re.I)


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


def requirement_ids(text: str) -> list[str]:
    """当前需求条目的编号集合（顺序无关，用于判定增删）。"""
    sec = split_sections(text).get("behaviors") or ""
    nums = sorted({int(m.group(1)) for ln in bullet_lines(sec)
                   for m in [RID_RE.search(ln)] if m})
    return [f"R-{n:02d}" for n in nums]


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


def find_section_exact(sections: dict[str, str],
                       names: tuple[str, ...]) -> str | None:
    """精确匹配节名，不做包含匹配。

    「页面清单」与「页面规格」在包含匹配下会互相串味（前者是后者的子串），
    这类结构性判定必须用精确名，否则 D12 会拿错块比对。
    """
    for name in names:
        if name in sections:
            return sections[name]
    return None


def table_rows(block: str) -> list[list[str]]:
    """取 markdown 表格数据行，跳过表头与分隔行。"""
    rows: list[list[str]] = []
    for raw in block.splitlines():
        line = raw.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if all(set(c) <= set("-: ") for c in cells):
            continue
        rows.append(cells)
    return rows[1:] if rows else []


def split_subsections(block: str) -> list[tuple[str, str]]:
    """按 `###` 切子块，返回 (标题, 正文)。"""
    parts = re.split(r"(?m)^###\s+(.+)$", block)
    return [(parts[i].strip(), parts[i + 1]) for i in range(1, len(parts), 2)]


def locate_design_review(root: Path, feature: str) -> Path | None:
    """定位方案评审报告：docs/reviews/*-<feature>-design-review.md。"""
    d = root / "docs" / "reviews"
    if not d.is_dir():
        return None
    for pat in (f"*-{feature}-design-review.md", f"*-{feature}-design.md", f"*-{feature}.md"):
        hits = sorted(d.glob(pat))
        if hits:
            return hits[-1]
    loose = [f for f in sorted(d.glob("*.md")) if feature in f.stem and "review" in f.stem]
    return loose[-1] if loose else None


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


def html_metrics(path: Path) -> dict:
    """统计原型页的真实厚度：有效行数、数据密度、交互绑定数。

    CSS / JS 块不计入行数——内联样式能轻易把空壳撑到几百行，那不算内容。
    """
    text = path.read_text(encoding="utf-8", errors="ignore")
    content = re.sub(r"<style\b.*?</style>|<script\b.*?</script>", "", text,
                     flags=re.S | re.I)
    return {
        "lines": len([ln for ln in content.splitlines() if ln.strip()]),
        "rows": len(re.findall(r"<tr\b", text, re.I)),
        "fields": len(re.findall(r"<(?:input|select|textarea)\b", text, re.I)),
        "items": len(re.findall(r"<li\b", text, re.I)),
        "bindings": len(re.findall(r"addEventListener|\bon[a-z]+\s*=", text, re.I)),
    }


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

        # E8 空号：需求变更删除条目后留空号是允许的（编号不可复用），
        # 但必须在「变更记录」里声明作废，否则视为漏写。
        if gaps:
            change_block = sections.get("变更记录") or ""
            undeclared = [g for g in gaps if g not in change_block]
            if undeclared:
                err("E8", f"编号空号未在「变更记录」声明作废: {', '.join(undeclared)}"
                          f"（删除的条目应留空号并记录原因，不得复用编号）")
            else:
                warn("W4", f"编号存在空号 {', '.join(gaps)}（已在变更记录声明作废）")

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

    # E9 变更记录格式：FROZEN 之后每条变更必须可追溯到「日期 / 谁 / 改了什么 / 为什么 / 影响哪些 R」
    change_block = sections.get("变更记录") or ""
    change_entries = [ln for ln in bullet_lines(change_block)]
    if change_entries:
        bad = [e for e in change_entries if not CHANGE_ENTRY_RE.match(e)]
        result["changes"] = {"total": len(change_entries), "malformed": [b[:40] for b in bad]}
        if bad:
            err("E9", f"{len(bad)} 条变更记录格式不合规（需 `日期 / 谁 / 改了什么 / 为什么 / 影响 R-xx`），"
                      f"首条: 「{bad[0][:40]}」")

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
                 req_ids: list[str], allow_no_prototype: bool = False,
                 prototype_out_of_scope: bool = False) -> dict:
    """方案阶段门禁：S 条目 + 追溯矩阵完整性 + 可点击原型。

    prototype_out_of_scope=True 时整块跳过原型检查（D7/D9~D12）：
    方案评审只判文本自洽，原型由人工走查，不该把评审入口卡在原型上。
    """
    errors: list[dict] = []
    warnings: list[dict] = []
    skip_proto = allow_no_prototype or prototype_out_of_scope
    proto_note = ("本轮不检查原型（方案评审只判文本，原型由人工走查）"
                  if prototype_out_of_scope
                  else "默认不出原型；本方案需要原型时加 --prototype。")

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
        err("D6", f"矩阵引用了不存在的需求: {', '.join(dangling_r)}"
                  f"（编号已作废或写错：作废的删掉矩阵行，写错的改对编号）")

    # D7 可点击原型
    proto_dir = root / "prototype" / feature
    htmls = sorted(proto_dir.glob("*.html")) if proto_dir.is_dir() else []
    result["prototype"] = {
        "dir": str(proto_dir), "files": [p.name for p in htmls],
        "scope": ("skipped" if prototype_out_of_scope
                  else "no-prototype" if allow_no_prototype else "checked"),
    }
    if not htmls:
        msg = f"未找到可点击原型（{proto_dir}/*.html）。"
        if skip_proto:
            warn("D7", msg + proto_note)
        else:
            err("D7", msg + "方案交付的核心是能点的原型。")

    # D8 页面规格：没有它，原型只能靠猜，必然生成骨架
    page_spec = pick_section(sections, PAGE_SPEC_SECTIONS)
    if page_spec is None:
        msg = "缺「页面规格」节。每页必须写明字段 / 动作 / 空态，否则原型只能生成骨架。"
        if skip_proto:
            warn("D8", msg + proto_note)
        else:
            err("D8", msg)
    else:
        heads = list(re.finditer(r"^###\s+(.+)$", page_spec, re.M))
        if not heads:
            err("D8", "「页面规格」下没有页面子块（用 `### 页面名` 起头）。")
        for i, m in enumerate(heads):
            start = m.end()
            end = heads[i + 1].start() if i + 1 < len(heads) else len(page_spec)
            body = page_spec[start:end]
            name = m.group(1).strip()[:20]
            if "字段" not in body:
                err("D8", f"页面规格「{name}」缺 **字段** 清单（表单控件 / 展示项）。")
            if "动作" not in body:
                err("D8", f"页面规格「{name}」缺 **动作** 说明（点击后发生什么）。")

    # D9~D11 原型厚度：存在 ≠ 可用（方案评审阶段不检查原型）
    if htmls and not skip_proto:
        metrics = {}
        for h in htmls:
            m = html_metrics(h)
            metrics[h.name] = m
            if h.name.lower() == "index.html":
                continue
            if m["lines"] < PROTO_MIN_LINES:
                err("D9", f"{h.name} 有效内容仅 {m['lines']} 行（下限 {PROTO_MIN_LINES}）——骨架页，字段和数据都不到位。")
            if (m["rows"] < PROTO_MIN_ROWS and m["fields"] < PROTO_MIN_FIELDS
                    and m["items"] < PROTO_MIN_ITEMS):
                err("D10", f"{h.name} 无数据密度：表格 {m['rows']} 行 / 表单 {m['fields']} 个 / "
                           f"列表 {m['items']} 项，至少一项达标（{PROTO_MIN_ROWS}/{PROTO_MIN_FIELDS}/{PROTO_MIN_ITEMS}）。")
            if m["bindings"] < PROTO_MIN_BINDINGS:
                err("D11", f"{h.name} 仅 {m['bindings']} 处交互绑定——按钮点了没反应，走不了流程。")
        result["prototype"]["metrics"] = metrics

    # D12 页面清单 / 页面规格 / 原型文件 三向一致
    # 这是「声称有而实际没有」的唯一机械防线：清单登记了却没写规格、
    # 写了规格却没登记、登记的原型文件不存在——三种都让下游照着空气出稿。
    page_idx = find_section_exact(sections, ("页面清单", "pages", "page index"))
    page_specs = find_section_exact(sections, ("页面规格", "page specs", "page spec"))
    # 清单节是比对的锚点：缺了它，下面两个集合都是空集，D12 静默通过。
    # 「删掉一节 = 关掉一道门禁」是最隐蔽的绕过方式，必须把缺节本身判掉。
    if page_idx is None:
        err("D12", "缺「页面清单」节：它是三向一致比对的锚点，删掉不等于没有页面。"
                   "确实没有独立页面时也要保留本节，写明「无独立页面」及理由。")
    declared = {m.group(0).lower() for m in PROTO_REF_RE.finditer(page_idx or "")}
    specced = {m.group(0).lower() for m in PROTO_REF_RE.finditer(page_specs or "")}
    result["pages"] = {
        "declared": sorted(declared),
        "specced": sorted(specced),
        "missing_spec": sorted(declared - specced),
        "orphan_spec": sorted(specced - declared),
    }
    if page_idx is not None and page_specs is not None:
        if declared - specced:
            err("D12", f"{len(declared - specced)} 个页面在清单里登记了却没有规格块："
                       f"{', '.join(sorted(declared - specced))}——清单声称有，下游会照它拆分。")
        if specced - declared:
            err("D12", f"{len(specced - declared)} 个页面有规格但未登记在页面清单："
                       f"{', '.join(sorted(specced - declared))}——覆盖统计和评审都看不见它。")
    if declared and not skip_proto:
        absent = sorted(p for p in declared if not (root / p).exists())
        if absent:
            err("D12", f"页面清单引用的原型文件不存在：{', '.join(absent)}")

    # D13 自曝弱点：缺了评审就只能自己找攻击面，不可复现
    weak_block = next((b for k, b in sections.items()
                       if any(w in k for w in ("最可能错", "弱点", "weakness"))), None)
    if weak_block is None:
        warn("D13", "缺「最可能错的地方」节：评审者得从零找攻击面，容易漏。"
                    "请列出 3~5 条你最没把握的判断，并写明若成立要改哪些编号。")
    else:
        weak_rows = table_rows(weak_block)
        if not weak_rows:
            err("D13", "「最可能错的地方」有节无表：要么写出条目，要么删掉本节。")
        for cells in weak_rows:
            if len(cells) < 3 or not cells[-1].strip("（）() "):
                err("D13", f"弱点条目缺「若成立要改哪些」：{cells[0] if cells else '空行'}")
                break
            if not IMPACT_ID_RE.search(cells[-1]):
                err("D13", f"弱点「{cells[0]}」没指认受影响的编号（S-/R-/P-/GAP-）"
                           "——写不出影响的不是弱点，请删掉。")
                break

    # D14 假设要有阻塞范围，开放问题要有建议默认值
    # 缺节判 error 而非 warn：评审能否复现，全靠这两节把「AI 猜的」和「人能定的」
    # 分别固定下来。缺了它们，评审会把 AI 的猜测当结论、把待定项当既成事实。
    asm_block = find_section_exact(sections, ("假设", "assumptions"))
    if asm_block is None:
        err("D14", "缺「假设」节：AI 自己拍板的决定不写下来，评审无法判断它们该不该被推翻。"
                   "没有假设时也要保留本节并写明「无」。")
    else:
        for cells in table_rows(asm_block):
            if not any(IMPACT_ID_RE.search(c) for c in cells[1:]):
                err("D14", f"假设「{cells[0] if cells else '空行'}」未写明阻塞哪些编号"
                           "（若猜错会影响 S-xx）——评审者据此无法判断严重度。")
                break
    open_block = find_section_exact(sections, ("开放问题", "open questions", "待定问题"))
    if open_block is None:
        err("D14", "缺「开放问题」节：只有人能定的决策没列出来，评审会把它们当既成事实。"
                   "没有待定项时也要保留本节并写明「无」。")
    else:
        for cells in table_rows(open_block):
            if len(cells) < 4 or cells[2].strip().lower() in PLACEHOLDER_VALUES:
                err("D14", f"开放问题「{cells[0] if cells else '空行'}」缺建议默认值"
                           "——没有默认值，评审只能写「建议确认」，等于没结论。")
                break

    # D15 模糊表述：契约层写「尽量」「合理」等于留白，AI 会自己补且补错
    scan = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    vague_hits: list[str] = []
    for lineno, line in enumerate(scan.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith((">", "#", "```")):
            continue
        for word in VAGUE_WORDS:
            if word in stripped:
                vague_hits.append(f"L{lineno}「{word}」{stripped[:30]}")
                break
    if vague_hits:
        warn("D15", f"{len(vague_hits)} 处模糊表述（评审无法判定，AI 会自行脑补）："
                    f"{'；'.join(vague_hits[:3])}{' …' if len(vague_hits) > 3 else ''}")

    # D16 状态不得自签：REVIEWED 的合法来源只有 `sean review --design`，而它必然
    # 留下评审报告。状态是 REVIEWED 却找不到报告，只能是作者自己改的。
    status_hit = SPEC_STATUS_RE.search(text)
    spec_status = status_hit.group(1).upper() if status_hit else None
    result["spec_status"] = spec_status
    if spec_status == "REVIEWED" and locate_design_review(root, feature) is None:
        err("D16", "方案状态为 `REVIEWED` 但未找到评审报告"
                   "（`docs/reviews/*-<feature>-design-review.md`）——"
                   "`REVIEWED` 只能由 `sean review --design` 产生，AI 不得自己写。")

    result["verdict"] = "FAIL" if errors else ("WARN" if warnings else "PASS")
    return result


def check_design_review(root: Path, feature: str, spec_path: Path | None,
                        review_path: Path | None) -> dict:
    """方案评审门禁：评审报告是否说了能用的东西。

    它不评价评审质量（无法机械判定），只拦四类「写了等于没写」：
    不划边界、阻断项四段不全、只修症状不归因、否决却不给撤销条件。
    """
    errors: list[dict] = []
    warnings: list[dict] = []
    result: dict = {
        "file": str(review_path) if review_path else None,
        "verdict_text": None,
        "blockers": [],
        "root_causes": 0,
        "rework": [],
    }

    def err(code: str, msg: str) -> None:
        errors.append({"code": code, "msg": msg})

    def warn(code: str, msg: str) -> None:
        warnings.append({"code": code, "msg": msg})

    def finish() -> dict:
        result["errors"] = errors
        result["warnings"] = warnings
        result["verdict"] = "FAIL" if errors else ("WARN" if warnings else "PASS")
        return result

    # V1 报告存在
    if review_path is None or not review_path.exists():
        err("V1", "未找到方案评审报告（`docs/reviews/*-<feature>-design-review.md`）。")
        return finish()
    text = review_path.read_text(encoding="utf-8")
    if not text.strip():
        err("V1", "评审报告为空。")
        return finish()

    sections = split_sections(text)

    # V2 评审对象必须是当前方案——评审报告最常见的失效方式是「评审的是上一版」
    if spec_path is not None:
        if spec_path.name not in text:
            err("V2", f"报告未引用当前方案文件名 `{spec_path.name}`："
                      "可能评审的是旧版本，或方案更新后未重评。")
    else:
        warn("V2", "未定位到方案文件，无法校验评审对象是否为当前版本。")

    # V3 结论可解析
    matched = DESIGN_VERDICT_RE.search(text)
    verdict_text = matched.group(1).upper() if matched else None
    result["verdict_text"] = verdict_text
    if verdict_text is None:
        err("V3", "缺可解析的结论行（形如 `> **结论**：**REJECT**`，取值 PASS / CONCERNS / REJECT）。")

    # V4 能力声明三节：1.1 让结论可复现，1.2 防下游误用，1.3 防报告只挑毛病
    decl = pick_section(sections, ("评审能力声明", "capability", "scope"))
    if decl is None:
        err("V4", "缺「评审能力声明」节：不说清做了什么、没做什么，结论无法被下游正确使用。")
    else:
        checks = (("实际做了什么", "1.1 实际做了什么"), ("没做什么", "1.2 明确没做什么"),
                  ("核验通过", "1.3 核验通过的部分"))
        for needle, label in checks:
            if needle not in decl:
                err("V4", f"「评审能力声明」缺 `{label}` 小节。")

    # V5 / V6 阻断项四段齐全、编号唯一连续
    blocker_sec = pick_section(sections, ("阻断项", "blockers", "blocking issues"))
    b_ids: list[str] = []
    if blocker_sec is None:
        err("V5", "缺「阻断项」节。")
    else:
        for head, body in split_subsections(blocker_sec):
            hit = DESIGN_B_RE.match(head)
            if not hit:
                continue
            bid = f"B-{int(hit.group(1)):02d}"
            b_ids.append(bid)
            missing = [f for f in BLOCKER_FIELDS if f not in body]
            if missing:
                err("V5", f"{bid} 缺「{'、'.join(missing)}」——四段不全，返工方无法定位、复核方无法验证。")
    result["blockers"] = b_ids

    if b_ids:
        nums = sorted({int(b.split("-")[1]) for b in b_ids})
        dup = sorted({b for b in b_ids if b_ids.count(b) > 1})
        if dup:
            err("V6", f"阻断项编号重复: {', '.join(dup)}")
        gaps = [n for n in range(1, nums[-1] + 1) if n not in nums]
        if gaps:
            err("V6", f"阻断项编号不连续，缺失: {', '.join(f'B-{n:02d}' for n in gaps)}")

    # V7 根因归因：≥2 条阻断却没有任何归因，说明只打算逐条改症状
    root_sec = pick_section(sections, ("根因", "root cause"))
    if root_sec is None:
        err("V7", "缺「根因归因」节：逐条改症状，下个版本会出现第 N+1 个同源问题。")
    else:
        rows = table_rows(root_sec)
        result["root_causes"] = len(rows)
        if len(b_ids) >= 2 and not rows:
            err("V7", f"有 {len(b_ids)} 条阻断项但根因表为空：同源问题必须合并归因。")

    # V8 返工清单必须绑定存在的 B 编号，否决必须给撤销条件
    rework_sec = pick_section(sections, ("返工验收", "返工清单", "rework"))
    rc_ids: list[str] = []
    if rework_sec is None:
        err("V8", "缺「返工验收清单」节：说「不行」却不给改到什么程度算行，返工方只能猜。")
    else:
        for cells in table_rows(rework_sec):
            if not cells or not cells[0].upper().startswith("RC-"):
                continue
            rc_ids.append(cells[0])
            refs = set(re.findall(r"B-\d{1,3}", " ".join(cells[1:])))
            if not refs:
                err("V8", f"{cells[0]} 未绑定任何阻断项编号——返工项必须可追溯到 B-xx。")
            else:
                unknown = sorted(refs - set(b_ids))
                if unknown:
                    err("V8", f"{cells[0]} 引用了不存在的 {', '.join(unknown)}。")
    result["rework"] = rc_ids
    if verdict_text in ("REJECT", "CONCERNS") and not rc_ids:
        err("V8", f"结论为 {verdict_text} 却没有返工条目：否决必须给出撤销条件。")

    # V9 结论与内容自洽
    if verdict_text == "PASS" and b_ids:
        err("V9", f"结论为 PASS 却列了 {len(b_ids)} 条阻断项，自相矛盾。")
    if verdict_text in ("REJECT", "CONCERNS") and not b_ids:
        err("V9", f"结论为 {verdict_text} 却无阻断项，结论缺证据。")

    return finish()


def run_stage(root: Path, feature: str, stage: str = "requirement",
              req_path: Path | None = None, spec_path: Path | None = None,
              allow_no_prototype: bool = True,
              review_path: Path | None = None,
              text_only: bool = False) -> dict:
    """按阶段串行判定：design 需先过 requirement，design-review 需先过 design。"""
    rank = {"requirement": 0, "design": 1, "design-review": 2}.get(stage, 0)
    if req_path is None:
        req_path = locate_requirement(root, feature, None)

    res = check(root, feature, req_path)
    if rank < 1:
        res["stage"] = "requirement"
        return res

    req_ids: list[str] = []
    if req_path and req_path.exists():
        req_ids = requirement_ids(req_path.read_text(encoding="utf-8"))

    if spec_path is None:
        spec_path = locate_spec(root, feature)

    # design-review 阶段只看文本：原型由 D7~D12（design 阶段）与人工走查负责
    design = check_design(root, feature, spec_path, req_ids, allow_no_prototype,
                          prototype_out_of_scope=text_only or rank >= 2)
    res["stage"] = "design"
    res["design"] = design
    res["errors"] = res["errors"] + design["errors"]
    res["warnings"] = res["warnings"] + design["warnings"]
    res["verdict"] = "FAIL" if res["errors"] else ("WARN" if res["warnings"] else "PASS")
    if rank < 2:
        return res

    if review_path is None:
        review_path = locate_design_review(root, feature)

    review = check_design_review(root, feature, spec_path, review_path)
    res["stage"] = "design-review"
    res["review"] = review
    res["errors"] = res["errors"] + review["errors"]
    res["warnings"] = res["warnings"] + review["warnings"]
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

        pages = design.get("pages") or {}
        if pages.get("declared"):
            ok = not pages["missing_spec"] and not pages.get("orphan_spec")
            lines.append(f"[页面一致] 清单 {len(pages['declared'])} / 规格 {len(pages['specced'])} "
                         f"{'✓' if ok else '✗'}")
            if pages["missing_spec"]:
                lines.append(f"           有清单无规格: {', '.join(pages['missing_spec'])}")
            if pages.get("orphan_spec"):
                lines.append(f"           有规格无清单: {', '.join(pages['orphan_spec'])}")

        proto = design["prototype"] or {}
        if proto.get("scope") == "skipped":
            lines.append("[原型] 跳过（方案评审只判文本，原型由人工走查）")
        elif proto.get("files"):
            lines.append(f"[原型] {len(proto['files'])} 个页面 ✓")
        else:
            lines.append("[原型] 未生成（可选）")

    review = res.get("review")
    if review:
        lines.append(f"评审: {review['file'] or '(未找到)'}")
        if review.get("verdict_text"):
            lines.append(f"[评审结论] {review['verdict_text']}")
        if review.get("blockers"):
            lines.append(f"[阻断项] {len(review['blockers'])} 条 "
                         f"{review['blockers'][0]} … {review['blockers'][-1]}")
        if review.get("rework"):
            lines.append(f"[返工清单] {len(review['rework'])} 条 "
                         f"{'✓' if review.get('root_causes') else '✗ 未归因'}")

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
    p.add_argument("--stage", choices=["requirement", "design", "design-review"],
                   default="requirement",
                   help="判定阶段：requirement（需求定型）/ design（方案+追溯+原型）/ "
                        "design-review（方案评审报告）")
    p.add_argument("--requirement", help="显式指定需求文件（覆盖自动定位）")
    p.add_argument("--spec", help="显式指定方案文件（覆盖自动定位）")
    p.add_argument("--review", help="显式指定方案评审报告（覆盖自动定位）")
    p.add_argument("--prototype", dest="build_prototype", action="store_true",
                   help="本方案出原型：启用 D7/D8 与 D9~D12（默认不出原型）")
    p.add_argument("--no-prototype", "--allow-no-prototype", dest="allow_no_prototype",
                   action="store_true",
                   help="兼容旧写法：不出原型现已是默认行为")
    p.add_argument("--text-only", dest="text_only", action="store_true",
                   help="只判文本：跳过原型检查（D7/D9~D12），用于方案评审入口")
    p.add_argument("--json", action="store_true", help="输出 JSON")
    p.add_argument("--quiet", action="store_true", help="仅在有 error 时输出")
    args = p.parse_args(argv)

    root = find_root(Path(args.project_root))
    req_path = locate_requirement(root, args.feature, args.requirement)
    spec_path = None
    if args.spec:
        spec_path = Path(args.spec)
        spec_path = spec_path if spec_path.is_absolute() else (root / spec_path)

    review_path = None
    if args.review:
        review_path = Path(args.review)
        review_path = review_path if review_path.is_absolute() else (root / review_path)

    allow_no_prototype = args.allow_no_prototype or not args.build_prototype
    res = run_stage(root, args.feature, args.stage, req_path, spec_path,
                    allow_no_prototype, review_path, text_only=args.text_only)

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif not (args.quiet and not res["errors"]):
        print(render(res))

    return 1 if res["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
