#!/usr/bin/env python3
"""按 profile 把可运行工程模板渲染到项目根目录。

原则：
- 只写空目录；已有工程不覆盖（`--force` 也只补缺失文件，不重写既有文件）。
- 模板来自 `profiles/<name>/scaffold/`，`*.tmpl` 去掉后缀输出。
- 表结构来自蓝图，生成 `app/entities.json`，不在这里发明业务字段。
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from datetime import date
from pathlib import Path

import sean_project
import sean_workflow

PLACEHOLDER_RE = re.compile(r"\{\{([A-Z_]+)\}\}")
TEMPLATE_SUFFIX = ".tmpl"
IGNORED_TOP_LEVEL = {".git", "docs"}
IGNORED_PARTS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
IGNORED_SUFFIXES = {".pyc", ".pyo"}


class ScaffoldError(RuntimeError):
    """目标目录或模板不满足创建条件。"""


def _is_empty(target: Path) -> bool:
    for child in target.iterdir():
        if child.name in IGNORED_TOP_LEVEL:
            continue
        return False
    return True


def _render(text: str, values: dict[str, str], escape: bool) -> str:
    def replace(match: re.Match) -> str:
        key = match.group(1)
        if key not in values:
            raise ScaffoldError(f"未知模板占位符：{{{{{key}}}}}")
        value = str(values[key])
        return html.escape(value, quote=True) if escape else value

    return PLACEHOLDER_RE.sub(replace, text)


def _template_files(root: Path) -> dict[str, Path]:
    if not root.is_dir():
        raise ScaffoldError(f"缺少工程模板目录 {root}")
    files: dict[str, Path] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        parts = rel.split("/")
        if any(part in IGNORED_PARTS for part in parts):
            continue
        if path.suffix in IGNORED_SUFFIXES:
            continue
        if rel.endswith(TEMPLATE_SUFFIX):
            rel = rel[: -len(TEMPLATE_SUFFIX)]
        files[rel] = path
    if not files:
        raise ScaffoldError(f"工程模板为空 {root}")
    return files


def _planned_outputs(root: Path, blueprint: dict, example: str | None = None) -> dict[str, str]:
    profile = blueprint["profile"]
    today = date.today().isoformat()
    values = {
        "TITLE": blueprint["title"],
        "SUMMARY": blueprint["summary"],
        "PROJECT_NAME": blueprint["name"],
        "PROFILE": profile,
        "APP_ID": "dev.sean." + blueprint["name"].replace("-", "_") if profile == "android-java" else "",
        "DATE": today,
    }
    outputs: dict[str, str] = {}
    directory = sean_project.PROFILES_DIR / profile
    sources = _template_files(directory / "scaffold")
    if example:
        if not sean_project.NAME_RE.fullmatch(example):
            raise ScaffoldError("示例名称不合法")
        overrides = _template_files(directory / "examples" / example)
        overrides.pop("blueprint.json", None)
        sources.update(overrides)
    for rel, source in sources.items():
        text = source.read_text(encoding="utf-8")
        outputs[rel] = _render(text, values, escape=rel.endswith((".html", ".xml")))
    if blueprint["type"] == "web":
        outputs["app/entities.json"] = json.dumps(blueprint["data"], ensure_ascii=False, indent=2) + "\n"
    return outputs


def scaffold(root: Path, force: bool = False, example: str | None = None) -> dict:
    root = root.resolve()
    try:
        blueprint = sean_project.load_blueprint(root)
    except FileNotFoundError as exc:
        raise ScaffoldError(str(exc)) from exc

    errors = sean_project.validate_blueprint(root, blueprint)
    if errors:
        raise ScaffoldError("蓝图未通过校验，先修复：\n  " + "\n  ".join(errors[:5]))

    if not force and not _is_empty(root):
        raise ScaffoldError(
            f"目标目录非空：{root}。已有项目请不要 scaffold；"
            "确需补充缺失文件时加 --force（不会覆盖已有文件）"
        )

    project = sean_project.load_project(root)
    if project.get('build', {}).get('adopted') or blueprint['profile'] == 'existing':
        raise ScaffoldError('接入的代码库使用已有工程，禁止写入模板')
    sean_workflow.require_ready(root, project)
    outputs = _planned_outputs(root, blueprint, example)
    for rel in outputs:
        path = root / rel
        if path.is_symlink() or path.resolve() != path:
            raise ScaffoldError(f"不能通过符号链接写入 {rel}")
    existing = [rel for rel in outputs if (root / rel).exists()]
    created = [rel for rel in outputs if rel not in existing]
    if existing and not force:
        raise ScaffoldError(
            "以下文件已存在，拒绝覆盖：" + ", ".join(existing[:10])
            + (" …" if len(existing) > 10 else "")
        )

    for rel in created:
        destination = root / rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("x", encoding="utf-8") as handle:
            handle.write(outputs[rel])

    project["status"] = "SCAFFOLDED"
    project["verification"] = None
    project["delivered_at"] = None
    project["blocked_reason"] = None
    project["scaffold"] = {
        "target": ".",
        "at": sean_project.now_iso(),
        "files": len(created),
        "skipped": existing,
        "profile": blueprint["profile"],
    }
    sean_project.save_project(root, project)
    return {"created": created, "skipped": existing, "target": str(root),
            "files": len(created)}


def cmd_scaffold(args) -> int:
    try:
        result = scaffold(Path(args.project_root), force=args.force)
    except (ScaffoldError, OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        print("FAIL: 未创建工程", file=sys.stderr)
        return 1
    for rel in result["created"]:
        print(f"  + {rel}")
    if result["skipped"]:
        print(f"跳过已存在：{', '.join(result['skipped'])}")
    print(f"已创建 {result['files']} 个文件 → {result['target']}")
    print("下一步：sean_project.py verify")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sean_scaffold.py", description="创建可运行工程")
    parser.add_argument("--project-root", default=".", help="项目根目录（默认 cwd）")
    parser.add_argument("--force", action="store_true",
                        help="允许在非空目录补齐缺失文件（不覆盖既有文件）")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return cmd_scaffold(args)


if __name__ == "__main__":
    raise SystemExit(main())
