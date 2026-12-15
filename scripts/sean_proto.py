#!/usr/bin/env python3
"""原型评审命令：把「人该看什么」整理到一页，人只做判断，脚本只做整理与记录。

分工不变：机械能判的（死链、字段是否来自页面规格、四态是否缺席、黄金路径是否断）
由脚本算；点得顺不顺、数据像不像真的，只有人能判。

    python3 scripts/sean_proto.py portal                          # 生成评审包
    python3 scripts/sean_proto.py portal --record pass --by 李四   # 记录通过
    python3 scripts/sean_proto.py portal --record fail --by 李四 --note "detail.html 断链"

原型评审独立于 `sean review <name> --design`：那个命令只判方案文本。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sean_gate as gate  # noqa: E402

PAGE_SPEC_SECTIONS = gate.PAGE_SPEC_SECTIONS
PAGE_SECTIONS = gate.PAGE_SECTIONS

# 四态关键词。成功态不做词表匹配——有真实数据行就是成功态。
STATE_WORDS = {
    "空态": ("空", "empty", "暂无", "没有数据", "无数据"),
    "加载": ("加载", "loading", "载入中"),
    "失败": ("失败", "错误", "error", "重试", "retry", "异常"),
}
FIELD_AT = 0.5  # 规格字段命中率下限


def find_spec(root: Path, feature: str) -> Path:
    cands = sorted((root / "docs" / "specs").glob(f"*-{feature}.md"))
    if not cands:
        raise SystemExit(f"未找到方案：docs/specs/*-{feature}.md")
    return cands[-1]


def spec_pages(sections: dict[str, str]) -> list[dict]:
    """页面规格节里的每个 `### 页名` 子块。"""
    block = gate.find_section_exact(sections, PAGE_SPEC_SECTIONS) or ""
    out: list[dict] = []
    heads = list(re.finditer(r"^###\s+(.+)$", block, re.M))
    for i, m in enumerate(heads):
        start = m.end()
        end = heads[i + 1].start() if i + 1 < len(heads) else len(block)
        body = block[start:end]
        ref = gate.PROTO_REF_RE.search(m.group(1)) or gate.PROTO_REF_RE.search(body)
        out.append({
            "title": m.group(1).strip(),
            "ref": ref.group(0).lower() if ref else "",
            "name": Path(ref.group(0)).name.lower() if ref else "",
            "body": body,
        })
    return out


def field_terms(body: str) -> list[str]:
    """从 `- **字段**：账号 `input`、密码 `input` ` 里取字段名（丢掉控件标注）。"""
    m = re.search(r"\*\*字段\*\*[：:]\s*(.+)", body)
    if not m:
        return []
    raw = re.sub(r"`[^`]*`", "", m.group(1))
    terms = []
    for part in re.split(r"[、,，;；/|\s]+", raw):
        part = part.strip(" -*。")
        if 1 < len(part) <= 12:
            terms.append(part)
    return list(dict.fromkeys(terms))


def states_in(text: str) -> dict[str, bool]:
    return {name: any(w.lower() in text.lower() for w in words)
            for name, words in STATE_WORDS.items()}


class _ResourceLinks(HTMLParser):
    """只提取 HTML 属性，脚本字符串和注释交给运行时走查。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if name not in ('href', 'src') or not value:
                continue
            target = value.strip().split('?')[0].split('#')[0]
            if not target or target.lower().startswith(
                    ('http://', 'https://', 'mailto:', 'javascript:', 'data:', 'blob:', 'tel:', '/')):
                continue
            self.links.append(target)


def links_in(text: str) -> list[str]:
    parser = _ResourceLinks()
    parser.feed(text)
    parser.close()
    return parser.links


def golden_path_chain(spec_text: str) -> list[str]:
    m = re.search(r"黄金路径\**\s*[：:]\s*(.+)", spec_text)
    if not m:
        return []
    names = [Path(x.strip().strip("`")).name.lower()
             for x in re.split(r"[→\-]>|→|->", m.group(1)) if x.strip()]
    return [n for n in names if n.endswith(".html")]


def build(root: Path, feature: str) -> dict:
    spec_path = find_spec(root, feature)
    text = spec_path.read_text(encoding="utf-8")
    sections = gate.split_sections(text)
    proto_dir = root / "prototype" / feature

    declared = [Path(m.group(0)).name.lower()
                for m in gate.PROTO_REF_RE.finditer(
                    gate.find_section_exact(sections, PAGE_SECTIONS) or "")]
    specs = spec_pages(sections)

    pages: list[dict] = []
    dead: list[str] = []
    for sp in specs:
        name = sp["name"] or (declared[len(pages)] if len(pages) < len(declared) else "")
        path = proto_dir / name if name else None
        exists = bool(path and path.exists())
        body = path.read_text(encoding="utf-8", errors="ignore") if exists else ""
        metrics = gate.html_metrics(path) if exists else {}
        terms = field_terms(sp["body"])
        hit = [t for t in terms if t in body]
        missing = [t for t in terms if t not in body]
        dead_here = []
        for target in links_in(body):
            if not (proto_dir / Path(target).parent / Path(target).name).exists():
                dead_here.append(target)
        dead.extend(f"{name} → {t}" for t in dead_here)
        pages.append({
            "page": name,
            "title": sp["title"],
            "exists": exists,
            "fields_total": len(terms),
            "fields_hit": len(hit),
            "missing_fields": missing,
            "states": states_in(body) if exists else {},
            "success_state": bool(metrics.get("rows", 0) >= 3
                                  or metrics.get("items", 0) >= 5
                                  or metrics.get("fields", 0) >= 3),
            "dead_links": dead_here,
            "metrics": metrics,
        })

    # 页面清单登记了但没有规格块（或反之）
    specced = {p["page"] for p in pages if p["page"]}
    unlisted = [p for p in pages if p["page"] and p["page"] not in declared]
    missing_spec = [d for d in declared if d not in specced and not any(
        s["page"] == d for s in pages)]

    chain = golden_path_chain(text)
    broken_hops = []
    for a, b in zip(chain, chain[1:]):
        pa = proto_dir / a
        if not pa.exists():
            broken_hops.append(f"{a}（不存在）")
        elif not any(Path(t).name.lower() == b for t in links_in(pa.read_text(
                encoding="utf-8", errors="ignore"))):
            broken_hops.append(f"{a} → {b}")

    mechanical: list[str] = []
    for p in pages:
        if not p["exists"]:
            mechanical.append(f"{p['page'] or p['title']}：页面规格有、原型文件不存在")
            continue
        if p["fields_total"] >= 2 and p["fields_hit"] < p["fields_total"] * FIELD_AT:
            mechanical.append(
                f"{p['page']}：{len(p['missing_fields'])} 个字段未按页面规格出现"
                f"（{'、'.join(p['missing_fields'][:5])}）")
        lacking = [k for k, ok in p["states"].items() if not ok]
        if lacking:
            mechanical.append(f"{p['page']}：缺 {'/'.join(lacking)} 态")
        if not p["success_state"]:
            mechanical.append(f"{p['page']}：看不到成功态的数据（表格 <3 行 / 列表 <5 项）")
    if dead:
        mechanical.append(f"死链 {len(dead)} 处：" + "；".join(dead[:5]))
    if broken_hops:
        mechanical.append("黄金路径断开：" + "；".join(broken_hops))
    if missing_spec:
        mechanical.append("清单登记但无页面规格：" + "、".join(missing_spec))
    if unlisted:
        mechanical.append("有页面规格但未登记进页面清单：" + "、".join(p["page"] for p in unlisted))

    return {
        "feature": feature,
        "spec": str(spec_path.relative_to(root)),
        "prototype_dir": str(proto_dir.relative_to(root)),
        "pages": pages,
        "golden_path": {"chain": chain, "broken": broken_hops},
        "mechanical": mechanical,
        "manual": [
            "黄金路径能一路点到尾，没有点不动的按钮",
            "数据像真的（张三 / 92 分），不是 item1 / 100",
            "失败态有出口（重试 / 返回），不是一行红字了事",
        ],
    }


def render(res: dict) -> str:
    lines = [f"原型评审包：{res['feature']}",
             f"方案：{res['spec']}",
             f"原型：{res['prototype_dir']}（{len(res['pages'])} 页）", "",
             "逐页对照"]
    for p in res["pages"]:
        st = p["states"]
        mark = lambda ok: "✓" if ok else "✗"  # noqa: E731
        state_txt = " ".join(f"{k}{mark(v)}" for k, v in st.items()) if st else "—"
        field_txt = (f"{p['fields_hit']}/{p['fields_total']}"
                     if p["fields_total"] else "—")
        link_txt = (f"{p['metrics'].get('lines', 0)} 行"
                    if p["exists"] else "文件缺失")
        lines.append(f"  {p['page'] or p['title']:<20} 字段 {field_txt:<9} "
                     f"四态 {state_txt:<20} {link_txt}")
    if res["golden_path"]["chain"]:
        lines.append("")
        lines.append("黄金路径：" + " → ".join(res["golden_path"]["chain"]))
    lines.append("")
    if res["mechanical"]:
        lines.append("机械结论（脚本已判，先修这些再评审）")
        lines.extend(f"  ✗ {m}" for m in res["mechanical"])
    else:
        lines.append("机械结论：✓ 无（死链 / 字段溯源 / 四态 / 黄金路径均通过）")
    lines.append("")
    lines.append("人工判据（只有人能判）")
    lines.extend(f"  [ ] {i}. {q}" for i, q in enumerate(res["manual"], 1))
    lines += [
        "",
        "记录结论：",
        f"  python3 scripts/sean_proto.py {res['feature']} --record pass --by <你的名字>",
        f"  python3 scripts/sean_proto.py {res['feature']} --record fail --by <你的名字> --note \"问题\"",
    ]
    return "\n".join(lines)


def record(root: Path, feature: str, verdict: str, by: str, note: str,
           force: bool = False) -> Path:
    if not by.strip():
        raise SystemExit("缺 --by：走查记录必须署名，否则不知道谁判的。")
    if verdict == "fail" and not note.strip():
        raise SystemExit("--record fail 需要 --note：不通过必须说清哪里不过。")
    if verdict == "pass" and not force:
        res = build(root, feature)
        if res["mechanical"]:
            raise SystemExit(
                f"机械结论还有 {len(res['mechanical'])} 项未过，不能记通过：\n  "
                + "\n  ".join(res["mechanical"])
                + "\n先修原型；确有理由跳过（如字段改由组件库统一命名）加 --force。")
    spec_path = find_spec(root, feature)
    text = spec_path.read_text(encoding="utf-8")
    m = re.search(r"^##\s*变更记录\s*$", text, re.M)
    if not m:
        raise SystemExit("方案缺「变更记录」节，无法写入走查结论。")
    nxt = re.search(r"^##\s+", text[m.end():], re.M)
    end = m.end() + nxt.start() if nxt else len(text)
    result = "通过" if verdict == "pass" else f"不通过（{note.strip()}）"
    entry = f"- {date.today().isoformat()} / {by.strip()} / 原型走查：{result} / 人工走查"
    new = text[:end].rstrip("\n") + "\n" + entry + "\n" + text[end:]
    spec_path.write_text(new, encoding="utf-8")
    return spec_path


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="sean_proto.py",
                                description="原型评审：整理待判项 + 记录人工结论")
    p.add_argument("feature")
    p.add_argument("--project-root", default=".", help="项目根目录（默认 cwd）")
    p.add_argument("--record", choices=["pass", "fail"], help="记录人工评审结论")
    p.add_argument("--by", default="", help="走查人（--record 必填）")
    p.add_argument("--note", default="", help="不通过说明（--record fail 必填）")
    p.add_argument("--force", action="store_true",
                   help="--record pass 时忽略机械结论（需在 --note 说明理由）")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)

    root = gate.find_root(Path(args.project_root))
    if args.record:
        spec_path = record(root, args.feature, args.record, args.by,
                           args.note, force=args.force)
        print(f"已记录：{args.record} → {spec_path.relative_to(root)}「变更记录」")
        return 0

    res = build(root, args.feature)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(render(res))
    return 1 if res["mechanical"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
