#!/usr/bin/env python3
"""项目蓝图、状态与交付门禁。

蓝图是「用户描述 → 可执行工程」之间的唯一契约：
    docs/project/blueprint.json   机器校验的权威数据
    docs/project/blueprint.md     给人读的渲染结果
    docs/.sean/project.json       项目状态与验收证据

状态流转：
    DRAFT → SCAFFOLDED → VERIFYING → VERIFIED → DELIVERED (Web) / BUILT (Android)
                                     ↘ BLOCKED

交付时重新核对 profile、必跑步骤和当前代码指纹。
"""

from __future__ import annotations

import argparse
import graphlib
import hashlib
import json
import os
import re
import shlex
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import sean_navigation as navigation
import sean_interactions as interactions

SKILL_ROOT = Path(__file__).resolve().parent.parent
PROFILES_DIR = SKILL_ROOT / "profiles"
SCHEMA_FILE = SKILL_ROOT / "schemas" / "project-blueprint.schema.json"

PROJECT_VERSION = 1
NAME_RE = re.compile(r"^[a-z][a-z0-9-]{1,63}$")
FIELD_TYPES = {"text", "integer", "number", "boolean", "date"}
RESERVED_FIELDS = {"id", "created_at"}

IGNORE_DIRS = {
    ".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
    ".venv", "venv", "node_modules", ".worktrees", ".idea", ".vscode",
}
IGNORE_PATHS = ("docs/.sean", "docs/test-reports", "docs/articles", "production")
IGNORE_SUFFIXES = {".pyc", ".pyo", ".db", ".sqlite", ".sqlite3", ".log"}
PACKAGE_SUFFIXES = {".py", ".js", ".css", ".html", ".svg", ".png", ".webp", ".jpg", ".woff2", ".java", ".xml"}


# ---------------------------------------------------------------- 基础设施

def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        handle.write((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


@dataclass(frozen=True)
class ProjectPaths:
    root: Path
    dir: Path
    blueprint: Path
    blueprint_md: Path
    project: Path


def project_paths(root: Path) -> ProjectPaths:
    root = root.resolve()
    project_dir = root / "docs" / "project"
    for path in (root / "docs", project_dir, root / "docs/.sean", project_dir / "blueprint.md",
                 project_dir / "blueprint.json", root / "docs/.sean/project.json"):
        if path.is_symlink():
            raise ValueError(f"项目文件不能使用符号链接 {path}")
    return ProjectPaths(
        root=root,
        dir=project_dir,
        blueprint=project_dir / "blueprint.json",
        blueprint_md=project_dir / "blueprint.md",
        project=root / "docs" / ".sean" / "project.json",
    )


def load_profile(name: str) -> dict:
    if not NAME_RE.fullmatch(name):
        raise FileNotFoundError(f"profile 名不合法 {name!r}")
    path = PROFILES_DIR / name / "profile.json"
    if not path.is_file():
        raise FileNotFoundError(f"profile {name} 不存在：{path}")
    return json.loads(path.read_text(encoding="utf-8"))


def execution_profile(data: dict) -> dict:
    if data['profile'] == 'existing':
        import sean_existing
        return sean_existing.profile(data)
    return load_profile(data['profile'])


def load_project(root: Path) -> dict:
    paths = project_paths(root)
    if not paths.project.is_file():
        raise FileNotFoundError(
            f"未找到项目状态 {paths.project}。先运行: sean_project.py init ..."
        )
    return json.loads(paths.project.read_text(encoding="utf-8"))


def save_project(root: Path, project: dict) -> None:
    if project.get("status") not in ("DELIVERED", "BUILT"):
        project.pop("package", None)
    project["updated_at"] = now_iso()
    path = project_paths(root).project
    if project.get('profile') == 'existing':
        # 只保护本机文件，不改接入仓库根目录的忽略规则。
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        ignore = path.parent / '.gitignore'
        if not ignore.exists() and not ignore.is_symlink():
            with ignore.open('x', encoding='utf-8') as handle:
                handle.write('*\n')
    write_json(path, project)


def load_blueprint(root: Path) -> dict:
    paths = project_paths(root)
    if not paths.blueprint.is_file():
        raise FileNotFoundError(f"未找到蓝图 {paths.blueprint}。先运行: sean_project.py init ...")
    return json.loads(paths.blueprint.read_text(encoding="utf-8"))


def _project_files(root: Path):
    def fail(error):
        raise error

    for folder, dirs, files in os.walk(root, onerror=fail):
        base = Path(folder)
        dirs[:] = sorted(d for d in dirs if d not in IGNORE_DIRS and
                         (base / d).relative_to(root).as_posix() not in IGNORE_PATHS)
        for name in dirs:
            if (base / name).is_symlink():
                raise ValueError(f'验收范围内不支持符号链接 {base / name}')
        for name in sorted(files):
            yield base / name


def fingerprint(root: Path) -> str:
    """项目内容指纹。排除状态、验收证据、数据库与缓存。"""
    root = root.resolve()
    digest = hashlib.sha256()
    for path in _project_files(root):
        rel = path.relative_to(root).as_posix()
        if any(rel == item or rel.startswith(item + "/") for item in IGNORE_PATHS):
            continue
        if path.suffix in IGNORE_SUFFIXES or path.name == '.env' or path.name.startswith('.env.'):
            continue
        if path.is_symlink():
            raise ValueError(f"验收范围内不支持符号链接 {rel}")
        if not path.is_file():
            continue
        digest.update(rel.encode("utf-8"))
        digest.update(b"\0")
        with path.open("rb") as handle:
            digest.update(hashlib.file_digest(handle, "sha256").digest())
        digest.update(b"\0")
    return "sha256:" + digest.hexdigest()


# ---------------------------------------------------------------- JSON Schema 子集

def _matches_type(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return True


def validate_schema(instance: Any, schema: dict, path: str = "$") -> list[str]:
    """只实现蓝图用到的关键字：type/enum/pattern/minLength/minItems/
    required/properties/additionalProperties/items。"""
    errors: list[str] = []
    expected = schema.get("type")
    if expected and not _matches_type(instance, expected):
        errors.append(f"{path}: 类型应为 {expected}")
        return errors

    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: 取值 {instance!r} 不在允许范围 {schema['enum']}")
    if isinstance(instance, str):
        if "minLength" in schema and len(instance.strip()) < schema["minLength"]:
            errors.append(f"{path}: 长度不足 {schema['minLength']}")
        if "pattern" in schema and not re.search(schema["pattern"], instance):
            errors.append(f"{path}: 格式不匹配 {schema['pattern']}")
    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append(f"{path}: 至少需要 {schema['minItems']} 项")
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for index, item in enumerate(instance):
                errors.extend(validate_schema(item, item_schema, f"{path}[{index}]"))
    if isinstance(instance, dict):
        for key in schema.get("required", []):
            if key not in instance:
                errors.append(f"{path}: 缺少必填字段 {key}")
        props = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        for key, value in instance.items():
            child = f"{path}.{key}"
            if key in props:
                errors.extend(validate_schema(value, props[key], child))
            elif extra is False:
                errors.append(f"{child}: 未知字段")
            elif isinstance(extra, dict):
                errors.extend(validate_schema(value, extra, child))
    return errors


# ---------------------------------------------------------------- 语义校验

def _dups(values: list[str]) -> list[str]:
    seen, dup = set(), []
    for value in values:
        if value in seen and value not in dup:
            dup.append(value)
        seen.add(value)
    return dup


def dependencies(data: dict) -> dict[str, list[str]]:
    """省略依赖时沿用方案顺序。显式空列表表示可独立执行。"""
    flows = data['flows']
    return {item['id']: item.get('depends_on', [flows[n-1]['id']] if n else [])
            for n, item in enumerate(flows)}


def validate_blueprint(root: Path, data: dict) -> list[str]:
    schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
    errors = validate_schema(data, schema)
    if errors:
        return errors

    profile_name = data["profile"]
    if profile_name == 'existing':
        import sean_existing
        errors.extend(sean_existing.validate(root, data))
    elif not (PROFILES_DIR / profile_name / "profile.json").is_file():
        errors.append(f"$.profile: profile {profile_name} 不存在（profiles/{profile_name}/profile.json）")
    else:
        profile = load_profile(profile_name)
        if 'checks' in data['delivery']:
            errors.append('模板工程只使用内置验收步骤')
        if not data['data']['entities']:
            errors.append('$.data.entities: 至少需要 1 项')
        if data["type"] != profile["type"]:
            errors.append(f"$.type 与 profile {profile_name} 不匹配")
        for key in ("start_command", "health_url"):
            if data["delivery"].get(key) != profile.get(key):
                errors.append(f"$.delivery.{key} 与 profile {profile_name} 不一致")

    roles = {r["id"] for r in data["roles"]}
    pages = {p["id"]: p for p in data["pages"]}
    flows = {f["id"]: f for f in data["flows"]}
    deps = dependencies(data)
    for name, parents in deps.items():
        for missing in sorted(set(parents) - flows.keys()):
            errors.append(f'$.flows[{name}].depends_on 未知流程 {missing}')
    try:
        graphlib.TopologicalSorter(deps).prepare()
    except graphlib.CycleError as exc:
        errors.append('流程依赖存在循环 ' + ' → '.join(exc.args[1]))

    for kind, values in (
        ("roles", [r["id"] for r in data["roles"]]),
        ("pages", [p["id"] for p in data["pages"]]),
        ("flows", [f["id"] for f in data["flows"]]),
        ("acceptance", [a["id"] for a in data["acceptance"]]),
    ):
        for dup in _dups(values):
            errors.append(f"$.{kind}: 重复 id {dup}")

    for page in data["pages"]:
        for role in page["roles"]:
            if role not in roles:
                errors.append(f"$.pages[{page['id']}].roles: 未知角色 {role}")
    routes = []
    try:
        routes = navigation.routes(data)
    except ValueError as exc:
        errors.append(f'$.pages: {exc}')
    fields = {e['name']: {f['name'] for f in e['fields']} for e in data['data']['entities']}
    for flow in data["flows"]:
        if 'entity' in flow and flow['entity'] not in fields:
            errors.append(f"$.flows[{flow['id']}].entity: 未知实体 {flow['entity']}")
        for key in flow.get('example', {}):
            if key not in fields.get(flow.get('entity'), set()):
                errors.append(f"$.flows[{flow['id']}].example: 未匹配实体字段 {key}")
        if flow["actor"] not in roles:
            errors.append(f"$.flows[{flow['id']}].actor: 未知角色 {flow['actor']}")
        if flow["page"] not in pages:
            errors.append(f"$.flows[{flow['id']}].page: 未知页面 {flow['page']}")
        elif flow["actor"] not in pages[flow["page"]]["roles"]:
            errors.append(f"$.flows[{flow['id']}].actor 无法访问页面 {flow['page']}")
        elif routes and not any(r['page'] == flow['page'] and flow['actor'] in r['roles'] for r in routes):
            errors.append(f"$.flows[{flow['id']}].actor 没有可访问的页面样例 {flow['page']}")
    for missing in sorted(flows.keys() - {case["flow"] for case in data["acceptance"]}):
        errors.append(f"$.acceptance 缺少流程 {missing} 的验收场景")
    for case in data["acceptance"]:
        if case["flow"] not in flows:
            errors.append(f"$.acceptance[{case['id']}].flow: 未知流程 {case['flow']}")
    errors.extend(interactions.validate(data, routes))

    entity_names = [e["name"] for e in data["data"]["entities"]]
    for dup in _dups(entity_names):
        errors.append(f"$.data.entities: 重复实体 {dup}")
    for entity in data["data"]["entities"]:
        if profile_name != 'existing' and (entity["name"] == "meta" or entity["name"].startswith("sqlite_")):
            errors.append(f"$.data.entities 保留实体名 {entity['name']}")
        field_names = [f["name"] for f in entity["fields"]]
        for dup in _dups(field_names):
            errors.append(f"$.data.entities[{entity['name']}].fields: 重复字段 {dup}")
        for field in entity["fields"]:
            if profile_name != 'existing' and field["name"] in RESERVED_FIELDS:
                errors.append(
                    f"$.data.entities[{entity['name']}].fields: {field['name']} 是保留字段"
                )

    if profile_name == 'existing':
        return errors
    for item in data["delivery"]["artifacts"]:
        if item in {"README.md", "AGENTS.md", "data/app.db", "docs/project/blueprint.json",
                    "docs/project/blueprint.md"}:
            continue
        path = Path(item)
        if (not path.parts or path.parts[0] not in {"app", "tests", "tools"}
                or path.as_posix() != item.removesuffix("/") or "\\" in item
                or any(part.startswith(".") or part in IGNORE_DIRS for part in path.parts)
                or path.suffix not in PACKAGE_SUFFIXES | {"", ".json"}):
            errors.append(f"$.delivery.artifacts 不支持此交付路径 {item!r}")
    return errors


# ---------------------------------------------------------------- 渲染

def _cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def render_markdown(data: dict) -> str:
    lines = [
        f"# {data['title']}",
        "",
        f"> 项目：`{data['name']}` · 类型：`{data['type']}` · Profile：`{data['profile']}`",
        f"> {data['summary']}",
        "",
        "## 目标",
        "",
    ]
    lines += [f"- {goal}" for goal in data["goals"]] or ["- （待补充）"]

    lines += ["", "## 角色", "", "| id | 名称 | 职责 |", "|---|---|---|"]
    lines += [f"| `{r['id']}` | {_cell(r['name'])} | {_cell(r['description'])} |" for r in data["roles"]]

    lines += ["", "## 页面", "", "| id | 页面 | 用途 | 可用角色 |", "|---|---|---|---|"]
    lines += [
        f"| `{p['id']}` | {_cell(p['name'])} | {_cell(p['purpose'])} | {', '.join(p['roles'])} |"
        for p in data["pages"]
    ]

    lines += navigation.markdown(data)
    lines += interactions.markdown(data)
    lines += ["", "## 核心流程", ""]
    deps = dependencies(data)
    for flow in data["flows"]:
        lines += [
            f"### `{flow['id']}` {flow['name']}",
            "",
            f"- 角色：`{flow['actor']}`",
            f"- 入口页面：`{flow['page']}`",
            '- 前置流程 ' + ('、'.join(deps[flow['id']]) or '无'),
            "- 步骤：",
        ]
        lines += [f"  {i}. {step}" for i, step in enumerate(flow["steps"], 1)]
        lines += [f"- 验收：{flow['acceptance']}", ""]

    lines += ["## 数据模型", ""]
    for entity in data["data"]["entities"]:
        lines += [f"### `{entity['name']}` {entity['label']}", "",
                  "| 字段 | 标签 | 类型 | 必填 | 唯一 |", "|---|---|---|---|---|"]
        lines += [
            f"| `{f['name']}` | {_cell(f['label'])} | {f['type']} | "
            f"{'是' if f['required'] else '否'} | {'是' if f.get('unique') else '否'} |"
            for f in entity["fields"]
        ]
        lines.append("")

    lines += ["## 首版范围", "", "**做：**"]
    lines += [f"- {item}" for item in data["scope"]["in"]]
    lines += ["", "**不做：**"]
    lines += [f"- {item}" for item in data["scope"]["out"]]

    lines += ["", "## 验收场景", "", "| id | 流程 | Given | When | Then |", "|---|---|---|---|---|"]
    lines += [
        f"| `{a['id']}` | `{a['flow']}` | {_cell(a['given'])} | {_cell(a['when'])} | {_cell(a['then'])} |"
        for a in data["acceptance"]
    ]
    labels = {'action': '操作', 'confirm': '确认', 'state': '状态', 'feedback': '反馈'}
    previews = [a for a in data['acceptance'] if labels.keys() & a.keys()]
    if previews:
        lines += ['', '### 原型模拟反馈', '']
        for case in previews:
            values = [f'{label} {case[key]}' for key, label in labels.items() if key in case]
            lines.append(f"- {case['id']} · " + ' · '.join(values))

    lines += ["", "## 交付", "", f"- 运行命令 `{data['delivery']['start_command']}`"]
    if "health_url" in data["delivery"]:
        lines.append(f"- 健康检查 `{data['delivery']['health_url']}`")
    for check in data['delivery'].get('checks', []):
        lines.append(f"- 验收 {', '.join(check['cases'])}  `{shlex.join(check['cmd'])}`，"
                     f"需退出码为零且输出含 `{check['success']}`")
    for artifact in data["delivery"].get("artifacts", []):
        lines.append(f"- 产物：`{artifact}`")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------- 生命周期

def _new_project(name: str, title: str, profile: str, type_: str) -> dict:
    stamp = now_iso()
    return {
        "version": PROJECT_VERSION,
        "name": name,
        "title": title,
        "profile": profile,
        "type": type_,
        "blueprint": "docs/project/blueprint.json",
        "created_at": stamp,
        "updated_at": stamp,
        "status": "DRAFT",
        "scaffold": None,
        "verification": None,
        "delivered_at": None,
        "blocked_reason": None,
    }


def create_project(root: Path, name: str, title: str, profile: str,
                   type_: str = "web") -> tuple[dict, list[str]]:
    """创建蓝图骨架（有意含空节，等待 AI 补齐后 validate）。"""
    errors: list[str] = []
    if not NAME_RE.fullmatch(name):
        errors.append(f"项目名不合法：{name!r}（小写字母开头，允许数字和连字符）")
    if not title.strip():
        errors.append("项目标题不能为空")
    try:
        profile_data = load_profile(profile)
    except FileNotFoundError as exc:
        errors.append(str(exc))
        return {}, errors
    if type_ != profile_data["type"]:
        errors.append(f"项目类型 {type_} 与 profile {profile} 不匹配")
    paths = project_paths(root)
    if any(path.exists() for path in (paths.project, paths.blueprint, paths.blueprint_md)):
        errors.append("已有项目蓝图或状态，请用 status 查看，需更新时用 import")
    if errors:
        return {}, errors

    skeleton = {
        "schema_version": 1,
        "name": name,
        "title": title,
        "type": type_,
        "profile": profile,
        "summary": "待补充：一句话说明谁用它做什么。",
        "goals": [],
        "roles": [],
        "pages": [],
        "flows": [],
        "data": {"entities": []},
        "scope": {"in": [], "out": []},
        "acceptance": [],
        "delivery": {
            "start_command": profile_data.get("start_command", ""),
            "artifacts": [],
        },
    }
    if "health_url" in profile_data:
        skeleton["delivery"]["health_url"] = profile_data["health_url"]
    paths.dir.mkdir(parents=True, exist_ok=True)
    write_json(paths.blueprint, skeleton)
    paths.blueprint_md.write_text(render_markdown(skeleton), encoding="utf-8")
    project = _new_project(name, title, profile, type_)
    save_project(root, project)
    return project, []


def import_blueprint(root: Path, data: dict, *, adopt: bool = False) -> list[str]:
    errors = validate_blueprint(root, data)
    if errors:
        return errors
    paths = project_paths(root)
    existing = load_project(root) if paths.project.is_file() else None
    if adopt:
        import sean_existing
        if data['profile'] != 'existing':
            return ['接入必须使用 existing 和该仓库的验收命令，不能套用新建模板']
        sean_existing.check_target(root, data['name'])
    elif data['profile'] == 'existing' and not (existing or {}).get('build', {}).get('adopted'):
        return ['已有代码库请先用 sean build 只读分析，再用 --adopt 接入']
    if existing and existing.get('workflow'):
        if any(data[key] != existing[key] for key in ('name', 'type', 'profile')):
            return ['不能覆盖式切换已启用审核的工程名称、类型或 profile']
    write_json(paths.blueprint, data)
    paths.blueprint_md.write_text(render_markdown(data), encoding="utf-8")

    project = existing or _new_project(data["name"], data["title"], data["profile"], data["type"])
    project.update({
        "name": data["name"],
        "title": data["title"],
        "profile": data["profile"],
        "type": data["type"],
        "blueprint": "docs/project/blueprint.json",
        "blocked_reason": None,
        "verification": None,
        "delivered_at": None,
    })
    if adopt or project.get('build', {}).get('adopted'):
        project['status'] = 'READY'
    elif project.get("scaffold"):
        project["status"] = "SCAFFOLDED"
    else:
        project["status"] = "DRAFT"
    save_project(root, project)
    return []


def restore_project(root: Path) -> dict:
    """恢复完整工程，或恢复可信的纯方案稿；不覆盖已有文件。"""
    import sean_workflow
    if project_paths(root).project.exists():
        raise ValueError("已有项目状态，不能重置")
    blueprint = load_blueprint(root)
    errors = validate_blueprint(root, blueprint)
    if errors:
        raise ValueError("\n".join(errors[:5]))
    root = root.resolve()
    profile = execution_profile(blueprint)
    config = sean_workflow.settings(root)
    mode = config.get('mode')
    if not mode:
        raise ValueError('缺少 docs/project/workflow.json，无法恢复审核设置')
    if config.get('entry') == 'adopted':
        if blueprint['profile'] != 'existing':
            raise ValueError('接入标记与蓝图不匹配')
        for name in profile['deliverables']:
            item = root / name
            if not item.is_file() or item.resolve() != item:
                raise ValueError(f'无法恢复，缺少接入文件或目录 {name}')
        state = _new_project(blueprint['name'], blueprint['title'], blueprint['profile'], blueprint['type'])
        state.update(status='READY', build={'adopted': True, 'prepared': True, 'restored_at': now_iso()},
                     workflow=sean_workflow.new(mode, adopted=True, prototype=config.get('prototype', False)))
        state['workflow']['protected'] = blueprint['acceptance']
        save_project(root, state)
        return state
    if blueprint['profile'] == 'existing':
        raise ValueError('缺少原接入标记，请先恢复 docs/project/workflow.json')
    plan_files = {
        "docs/project/blueprint.json",
        "docs/project/blueprint.md",
        sean_workflow.MODE_FILE,
    }
    plan_only = mode in ("collab", "strict") and (
        project_paths(root).blueprint_md.is_file()
        and project_paths(root).blueprint_md.read_text(encoding="utf-8") == render_markdown(blueprint)
    )
    if plan_only:
        allowed_root = {"docs", ".git"}
        gitignore = root / ".gitignore"
        expected_gitignore = PROFILES_DIR / blueprint["profile"] / "scaffold/.gitignore"
        if gitignore.exists():
            if (gitignore.is_symlink() or not gitignore.is_file()
                    or gitignore.read_bytes() != expected_gitignore.read_bytes()):
                plan_only = False
            allowed_root.add(".gitignore")
        for path in root.iterdir():
            if path.name == ".git":
                continue
            if path.name == ".gitignore" and path.name in allowed_root:
                continue
            if path.name != "docs" or path.is_symlink() or not path.is_dir():
                plan_only = False
                break
            docs_entries = list(path.iterdir())
            if len(docs_entries) != 1 or docs_entries[0].name != "project":
                plan_only = False
                break
            project_dir = docs_entries[0]
            if project_dir.is_symlink() or not project_dir.is_dir():
                plan_only = False
                break
            entries = list(project_dir.iterdir())
            if {item.relative_to(root).as_posix() for item in entries} != plan_files:
                plan_only = False
                break
            if any(item.is_symlink() or not item.is_file() for item in entries):
                plan_only = False
                break
        if any(item.name not in allowed_root for item in root.iterdir()):
            plan_only = False
    if plan_only:
        project = _new_project(blueprint["name"], blueprint["title"], blueprint["profile"], blueprint["type"])
        project["build"] = {"prepared": False, "restored_at": now_iso()}
        project["workflow"] = sean_workflow.new(mode)
        project["workflow"]["protected"] = blueprint["acceptance"]
        save_project(root, project)
        return project
    for name in profile["deliverables"]:
        item = root / name
        expected = item.is_dir() if name.endswith("/") else item.is_file()
        if not expected or item.resolve() != item:
            raise ValueError(f"无法恢复，缺少原工程文件或目录 {name}")
    project = _new_project(blueprint["name"], blueprint["title"], blueprint["profile"], blueprint["type"])
    project.update(status="SCAFFOLDED", build={"prepared": True, "restored_at": now_iso()})
    project['workflow'] = sean_workflow.new(mode)
    project['workflow']['protected'] = blueprint['acceptance']
    save_project(root, project)
    return project


def file_checksum(path: Path) -> str | None:
    if path.is_symlink() or not path.is_file():
        return None
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def status(root: Path) -> dict:
    project = load_project(root)
    current = fingerprint(root)
    verification = project.get("verification") or {}
    stale = bool(verification) and verification.get("fingerprint") != current
    artifact = root / "docs/.sean/delivery.zip"
    package_stale = False
    if project.get("status") in ("DELIVERED", "BUILT"):
        checksum = file_checksum(artifact)
        package_stale = not checksum or (project.get("package") or {}).get("sha256") != checksum
    for step in verification.get("steps", []):
        if step.get("id") == "apk" and step.get("sha256") != file_checksum(root / "docs/.sean/app-debug.apk"):
            stale = True
    return {
        "project": project,
        "name": project.get("name"),
        "status": project.get("status"),
        "profile": project.get("profile"),
        "fingerprint": current,
        "stale": stale,
        "package_stale": package_stale,
        "verification": verification,
        "scaffold": project.get("scaffold"),
    }


def package_project(root: Path, blueprint: dict, verification: dict, profile: dict) -> dict:
    import sean_planning
    import sean_workflow
    root = root.resolve()
    target = root / "docs/.sean/delivery.zip"
    android = profile["type"] == "app"
    report = [f"# {blueprint['title']}", "", blueprint["summary"], ""]
    if profile['name'] == 'existing':
        report.append('已有代码库按方案所列命令验收。仅包含清单文件与项目说明。')
    elif android:
        report.extend(["调试 APK 已构建并验证签名。用例在 JVM 上运行，设备交互未验收。",
                       "仅在获准使用的设备上安装。"])
    else:
        report.extend(["启动后访问 http://127.0.0.1:8000/",
                       "首次启动会创建空的 SQLite 数据库。交付包不包含本地记录。"])
    report.extend(["", f"    {profile['start_command']}", "", "## 验收", "",
                   verification["run_at"], verification["fingerprint"], ""])
    report.extend(f"- {step['id']} 通过，耗时 {step['duration_s']} 秒" for step in verification["steps"])
    if profile['name'] == 'existing':
        report.extend(f"- {step['cmd']}  {' '.join(step['cases'])}" for step in verification['steps'])
    report.extend(f"- {case['id']}  {case['then']}" for case in blueprint["acceptance"])
    report.extend(["", "## 未包含", "", *[f"- {item}" for item in blueprint["scope"]["out"]]])
    declared = set(blueprint["delivery"]["artifacts"]) - {"data/app.db"}
    with tempfile.TemporaryDirectory(dir=target.parent) as staging:
        temporary = Path(staging) / target.name
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            if sean_workflow.read_mode(root):
                bundle.write(root / sean_workflow.MODE_FILE, sean_workflow.MODE_FILE)
                plan = root / 'docs/project/implementation.md'
                if plan.is_file() and not plan.is_symlink():
                    bundle.write(plan, plan.relative_to(root))
            ignore = root / ".gitignore"
            if profile['name'] != 'existing' and ignore.is_file() and not ignore.is_symlink():
                bundle.write(ignore, ignore.name)
            if android:
                apk = target.parent / "app-debug.apk"
                checksum = next(step["sha256"] for step in verification["steps"] if step["id"] == "apk")
                if not checksum or apk.is_symlink() or not apk.is_file():
                    raise ValueError("找不到通过验收的 APK")
                content = apk.read_bytes()
                if hashlib.sha256(content).hexdigest() != checksum:
                    raise ValueError("APK 已变化，请重新构建")
                bundle.writestr(apk.name, content)
            for item in profile["deliverables"]:
                source = root / item
                if (not source.exists() or source.resolve() != source or
                        (profile['name'] == 'existing' and not source.is_file())):
                    raise ValueError(f"缺少交付文件 {item}")
                if source.is_file():
                    bundle.write(source, item)
                    continue
                for path in sorted(source.rglob("*")):
                    relative = path.relative_to(root)
                    if any(part.startswith(".") or part in IGNORE_DIRS for part in relative.parts):
                        continue
                    if path.is_file() and (path.suffix in PACKAGE_SUFFIXES or relative.as_posix() in declared
                                           or relative.as_posix() == "app/entities.json"):
                        bundle.write(path, relative)
            for item in declared:
                if not any(name == item or name.startswith(item.rstrip("/") + "/") for name in bundle.namelist()):
                    raise ValueError(f"交付包缺少 {item}")
            bundle.writestr("DELIVERY.md", "\n".join(report) + "\n")
            bundle.writestr('HANDOFF.md', sean_planning.handoff(blueprint, verification,
                                                               load_project(root).get('workflow', {})))
        if fingerprint(root) != verification["fingerprint"]:
            raise ValueError("打包期间源码发生变化，请重新验收")
        with temporary.open("rb") as handle:
            checksum = hashlib.file_digest(handle, "sha256").hexdigest()
        temporary.replace(target)
    return {"path": "docs/.sean/delivery.zip", "sha256": checksum}


def deliver(root: Path) -> dict:
    """交付门禁：必须有通过且未过期的验收证据。"""
    import sean_workflow
    try:
        project = load_project(root)
        sean_workflow.require_ready(root, project, delivery=True)
        blueprint = sean_workflow.checked_blueprint(root, project)
    except (OSError, ValueError) as exc:
        return {"ok": False, "errors": [str(exc)]}

    errors: list[str] = []
    if project.get("status") not in ("VERIFIED", "DELIVERED", "BUILT"):
        errors.append(f"项目状态 {project.get('status')} 不可交付：先运行 sean_project.py verify")
    verification = project.get("verification") or {}
    if not verification:
        errors.append("缺少验收证据：先运行 sean_project.py verify")
    elif verification.get("status") != "pass":
        errors.append("验收未通过：先修复失败步骤并重新 verify")
    elif verification.get("complete") is not True:
        errors.append("验收证据不完整：重新运行 sean_project.py verify")
    else:
        profile = execution_profile(blueprint)
        expected = profile["verify"]
        steps = verification.get("steps")
        if verification.get("profile") != project["profile"] or verification.get("failed"):
            errors.append("验收 profile 不匹配或存在失败步骤")
        if not isinstance(steps, list) or not steps or len(steps) != len(expected):
            errors.append("验收步骤不完整，请重新 verify")
        else:
            for spec, step in zip(expected, steps):
                if (not isinstance(step, dict) or step.get("id") != spec["id"]
                        or step.get("cmd") != " ".join(spec["cmd"])
                        or step.get("required") is not spec.get("required", True)
                        or type(step.get("exit")) is not int
                        or (spec.get("required", True) and step["exit"] != 0)):
                    errors.append(f"验收步骤缺失或未通过 {spec['id']}")
        current = fingerprint(root)
        if verification.get("fingerprint") != current:
            errors.append("验收证据已过期：代码在验收后发生变化，请重新 verify")

    try:
        if not errors:
            cases = [case["id"] for case in blueprint["acceptance"]]
            for spec, step in zip(expected, steps):
                if 'cases' in spec and step.get('cases') != spec['cases']:
                    errors.append('验收命令与声明的场景不符，请重新 verify')
                if 'success' in spec and spec['success'] not in step.get('output_tail', ''):
                    errors.append('缺少验收命令的成功标记，请重新 verify')
                if spec.get("case_marker") and step.get("cases") != cases:
                    errors.append("缺少蓝图验收场景，请重新 verify")
                if spec["id"] == "apk" and not step.get("sha256"):
                    errors.append("缺少 APK 指纹，请重新 verify")
    except (OSError, ValueError) as exc:
        errors.append(str(exc))

    if errors:
        return {"ok": False, "errors": errors}

    try:
        project["package"] = package_project(root, blueprint, verification, profile)
    except (OSError, ValueError) as exc:
        return {"ok": False, "errors": [f"生成交付包失败 {exc}"]}
    if profile["type"] == "app":
        project.update(status="BUILT", built_at=now_iso(), device_status="UNTESTED", delivered_at=None)
    else:
        project.update(status="DELIVERED", delivered_at=now_iso())
    project["blocked_reason"] = None
    if flow := project.get('workflow'):
        flow['phase'] = project['status']
        flow['protected'] = blueprint['acceptance']
        for change in flow.get('changes', []):
            if change['status'] == 'open':
                change.update(status='completed', completed_at=now_iso(), fingerprint=verification['fingerprint'])
    save_project(root, project)
    return {"ok": True, "project": project}


# ---------------------------------------------------------------- CLI

def cmd_init(args) -> int:
    project, errors = create_project(
        Path(args.project_root), args.name, args.title, args.profile, args.type
    )
    if errors:
        for err in errors:
            print(err, file=sys.stderr)
        return 1
    print(f"已创建蓝图骨架：{args.name} ({args.profile})")
    print("下一步：补齐 docs/project/blueprint.json，然后运行 validate")
    return 0


def cmd_import(args) -> int:
    data = json.loads(Path(args.file).read_text(encoding="utf-8"))
    errors = import_blueprint(Path(args.project_root), data)
    if errors:
        for err in errors:
            print(err, file=sys.stderr)
        print(f"未写入：{len(errors)} 个问题", file=sys.stderr)
        return 1
    print(f"蓝图通过：{data['name']} · {len(data['pages'])} 页 · "
          f"{len(data['flows'])} 流程 · {len(data['data']['entities'])} 实体")
    return 0


def cmd_validate(args) -> int:
    root = Path(args.project_root)
    data = load_blueprint(root)
    errors = validate_blueprint(root, data)
    if errors:
        for err in errors:
            print(err, file=sys.stderr)
        print(f"FAIL: {len(errors)} 个问题", file=sys.stderr)
        return 1
    print(f"PASS: {data['name']} · {len(data['pages'])} 页 · "
          f"{len(data['flows'])} 流程 · {len(data['data']['entities'])} 实体")
    return 0


def cmd_render(args) -> int:
    root = Path(args.project_root).resolve()
    data = load_blueprint(root)
    errors = validate_blueprint(root, data)
    if errors:
        for err in errors:
            print(err, file=sys.stderr)
        print("FAIL: 蓝图未通过校验，不能渲染", file=sys.stderr)
        return 1
    path = project_paths(root).blueprint_md
    if args.sync_entities:
        import sean_workflow
        sean_workflow.require_ready(root, load_project(root))
        if data["profile"] != "web-fullstack" or load_project(root)["profile"] != data["profile"]:
            raise ValueError("--sync-entities 仅适用于 web-fullstack 工程")
        model = root / "app/entities.json"
        if model.is_symlink() or model.resolve() != model:
            raise ValueError("不能通过符号链接写入 app/entities.json")
        if not model.parent.is_dir():
            raise ValueError("缺少 app 目录，请先创建 Web 工程")
        write_json(model, data["data"])
        print("已同步 app/entities.json。已有数据库未改动，请单独检查表结构并按需迁移。")
    path.write_text(render_markdown(data), encoding="utf-8")
    print(f"已渲染：{path}")
    return 0


def cmd_status(args) -> int:
    import sean_workflow
    root = Path(args.project_root)
    try:
        info = status(root)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    project = info["project"]
    print(f"项目: {project.get('name')} ({project.get('profile')})")
    print(f"状态: {project.get('status')}" + ("  [证据过期]" if info["stale"] else ""))
    sean_workflow.print_status(root, project)
    if project.get("scaffold"):
        print(f"工程: {project['scaffold'].get('files', 0)} 个文件 → {project['scaffold'].get('target')}")
    verification = info["verification"]
    if verification:
        print(f"验收: {verification.get('status')} @ {verification.get('run_at')}")
        for step in verification.get("steps", []):
            print(f"  - {step['id']}: exit {step['exit']} ({step.get('duration_s', 0)}s)")
    if project.get("blocked_reason"):
        print(f"阻塞: {project['blocked_reason']}")
    if project.get("device_status"):
        print(f"设备验收 {project['device_status']}")
    if project.get("delivered_at"):
        print(f"交付: {project['delivered_at']}")
    if info["package_stale"]:
        print("交付包缺失或校验和已变化，请重新交付")
    elif project.get("package"):
        print(f"交付包 {project['package']['path']}  sha256 {project['package']['sha256']}")
    return 0


def cmd_deliver(args) -> int:
    res = deliver(Path(args.project_root))
    if not res["ok"]:
        for err in res["errors"]:
            print(err, file=sys.stderr)
        print("FAIL: 不满足交付条件", file=sys.stderr)
        return 1
    project = res["project"]
    print(f"{project['status']}  {project['name']}  {project['package']['path']}")
    if project["status"] == "BUILT":
        print("调试 APK 已生成，设备未验收")
    return 0


def cmd_verify(args) -> int:
    import sean_verify
    return sean_verify.main(["--project-root", args.project_root])


def build_parser() -> argparse.ArgumentParser:
    import sean_iterations
    import sean_workflow
    parser = argparse.ArgumentParser(prog="sean_project.py", description="项目蓝图与交付门禁")
    parser.add_argument("--project-root", default=".", help="项目根目录（默认 cwd）")
    sub = parser.add_subparsers(dest="command", required=True)
    sean_workflow.add_commands(sub)
    sean_iterations.add_commands(sub)

    p_init = sub.add_parser("init", help="创建蓝图骨架与项目状态")
    p_init.add_argument("--name", required=True)
    p_init.add_argument("--title", required=True)
    p_init.add_argument("--profile", default="web-fullstack")
    p_init.add_argument("--type", default="web", choices=["web", "app", "cli", "service"])
    p_init.set_defaults(func=cmd_init)

    p_import = sub.add_parser("import", help="导入并校验完整蓝图")
    p_import.add_argument("--file", required=True)
    p_import.set_defaults(func=cmd_import)

    sub.add_parser("validate", help="校验蓝图").set_defaults(func=cmd_validate)
    render = sub.add_parser("render", help="重新渲染 blueprint.md")
    render.add_argument("--sync-entities", action="store_true",
                        help="同时从 Web 蓝图更新 app/entities.json，保留数据库原状")
    render.set_defaults(func=cmd_render)
    sub.add_parser("status", help="项目状态与证据新鲜度").set_defaults(func=cmd_status)
    sub.add_parser("verify", help="执行 profile 验收").set_defaults(func=cmd_verify)
    sub.add_parser("deliver", help="交付门禁（需未过期的通过证据）").set_defaults(func=cmd_deliver)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (OSError, ValueError) as exc:
        print(f"项目操作失败 {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
