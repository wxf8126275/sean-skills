"""已有代码库的只读识别，以及将已审蓝图适配为项目的验收与交付约定。"""
from __future__ import annotations

import json
import re
import shlex
from pathlib import Path

import sean_project as project


MANIFESTS = {
    'package.json': 'Node.js', 'pyproject.toml': 'Python', 'requirements.txt': 'Python',
    'go.mod': 'Go', 'Cargo.toml': 'Rust', 'pom.xml': 'Maven', 'build.gradle': 'Gradle',
    'build.gradle.kts': 'Gradle', 'pubspec.yaml': 'Dart', 'Package.swift': 'Swift',
    'composer.json': 'PHP', 'Gemfile': 'Ruby', 'Makefile': 'Make',
}
LANGUAGES = {'.py': 'Python', '.go': 'Go', '.rs': 'Rust', '.js': 'JavaScript', '.ts': 'TypeScript',
             '.tsx': 'TypeScript', '.java': 'Java', '.kt': 'Kotlin', '.swift': 'Swift', '.html': 'HTML',
             '.rb': 'Ruby', '.php': 'PHP', '.cs': 'C#', '.dart': 'Dart', '.vue': 'Vue', '.cpp': 'C++'}
SOURCE_DIRS = ('src', 'app', 'lib', 'server', 'client', 'backend', 'frontend', 'cmd', 'packages')
TEST_DIRS = ('tests', 'test', 'spec', '__tests__')


def populated(root: Path) -> bool:
    return root.is_dir() and any(p.name != '.git' for p in root.iterdir())


def inspect(root: Path) -> dict:
    """只列出线索。既不运行仓库命令，也不读取环境文件和脚本正文。"""
    paths = project.project_paths(root)
    if root.exists() and not root.is_dir():
        raise ValueError('项目路径必须是目录')
    managed = paths.project.exists() or paths.blueprint.exists()
    report = {'root': str(root), 'kind': 'existing' if populated(root) else 'new', 'managed': managed}
    if report['kind'] == 'new':
        return report
    manifests = [name for name in MANIFESTS if not (root / name).is_symlink() and (root / name).is_file()]
    stack = {MANIFESTS[name] for name in manifests}
    folders = [name for name in (*SOURCE_DIRS, *TEST_DIRS)
               if not (root / name).is_symlink() and (root / name).is_dir()]
    for folder in (root, *(root / name for name in folders)):
        for item in folder.iterdir():
            if item.suffix in LANGUAGES and not item.is_symlink() and item.is_file():
                stack.add(LANGUAGES[item.suffix])
    commands = []
    if 'package.json' in manifests:
        package = root / 'package.json'
        try:
            data = json.loads(package.read_text(encoding='utf-8')) if package.stat().st_size < 1_000_000 else {}
        except (ValueError, OSError):
            data = {}
        scripts = data.get('scripts') if isinstance(data, dict) else None
        if isinstance(scripts, dict):
            commands.extend('npm ' + name for name in ('start', 'test') if name in scripts)
            commands.extend('npm run ' + name for name in ('dev', 'build') if name in scripts)
    if 'Python' in stack and 'tests' in folders:
        commands.append('python3 -m unittest discover -s tests')
    for marker, command in [('go.mod', 'go test ./...'), ('Cargo.toml', 'cargo test'), ('pom.xml', 'mvn test')]:
        if marker in manifests:
            commands.append(command)
    report.update(stack=sorted(stack), manifests=manifests, directories=folders, candidates=commands,
                  guidance='候选命令未执行。先核对仓库约定、测试和交付范围，再用 sean build 确认接入方案。'
                  if not managed else '用 sean build 查看进度或继续。')
    return report


def check_target(root: Path, name: str) -> None:
    """接入只占用新路径。已有功能记录及无关文档原样保留。"""
    if not populated(root):
        raise ValueError('接入需要一个已有代码库，空目录请使用新建流程')
    paths = project.project_paths(root)
    for path in (root / 'docs', paths.dir, paths.project.parent, root / 'prototype'):
        if path.is_symlink() or (path.exists() and not path.is_dir()):
            raise ValueError(f'项目目录冲突 {path}')
    for path in (paths.project, paths.blueprint, paths.blueprint_md, paths.dir / 'workflow.json',
                 paths.dir / 'implementation.md', root / 'prototype' / name,
                 paths.project.parent / 'snapshots', paths.project.parent / 'delivery.zip'):
        if path.exists() or path.is_symlink():
            raise ValueError(f'已有文件或状态，拒绝覆盖 {path}')


def artifact_allowed(rel: str) -> bool:
    path = Path(rel)
    if (not path.parts or path.is_absolute() or path.as_posix() != rel or '\\' in rel
            or any(ord(c) < 32 for c in rel) or any(p.startswith('.') or p in project.IGNORE_DIRS for p in path.parts)
            or rel.startswith(('docs/project/', 'prototype/'))
            or rel.casefold() in ('delivery.md', 'handoff.md')
            or any(rel.startswith(prefix + '/') for prefix in project.IGNORE_PATHS)
            or path.name.lower() in ('local.properties', 'gradle.properties', 'google-services.json')
            or re.search(r'(?:^|[./_-])(secrets?|credentials?|private[-_]key|keystore)(?:$|[./_-])', rel, re.I)):
        return False
    suffixes = project.PACKAGE_SUFFIXES | set(LANGUAGES) | {
        '.md', '.json', '.toml', '.yaml', '.yml', '.txt', '.jsx', '.mjs', '.cjs', '.svelte', '.scss',
        '.kts', '.gradle', '.properties', '.mod', '.sum', '.lock', '.sql', '.sh', '.c', '.h', '.hpp', '.csproj',
    }
    return path.suffix.lower() in suffixes or path.name in ('Makefile', 'Dockerfile', 'Gemfile', 'LICENSE', 'gradlew')


def validate(root: Path, data: dict) -> list[str]:
    errors = []
    delivery = data['delivery']
    checks = delivery.get('checks', [])
    covered = {case for check in checks for case in check['cases']}
    if covered != {case['id'] for case in data['acceptance']}:
        errors.append('已有项目的 delivery.checks 必须覆盖全部验收场景，且只能引用已定义的编号')
    for check in checks:
        if (not check['cmd'][0].strip() or not check['success'].strip() or
                any(ord(c) < 32 for arg in [*check['cmd'], check['success']] for c in arg)):
            errors.append('验收命令和成功标记必须有效且不含控制字符')
    files = delivery['artifacts']
    if not files or len(set(files)) != len(files):
        errors.append('已有项目需要非空且不重复的交付文件清单')
    for rel in files:
        if not artifact_allowed(rel):
            errors.append(f'不支持的交付文件 {rel!r}，请逐个声明工程内的源码、测试和必要资源')
            continue
        path = root / rel
        parent = root
        for part in Path(rel).parts:
            parent /= part
            if parent.is_symlink() or (parent.exists() and not (
                    parent.is_file() if parent == path else parent.is_dir())):
                errors.append(f'交付路径包含符号链接或文件类型冲突 {rel!r}')
                break
    return errors


def profile(data: dict) -> dict:
    """复用 verify/deliver 的执行器，测试命令与文件清单都来自同一份已审方案。"""
    delivery = data['delivery']
    return {'name': 'existing', 'type': 'existing', 'start_command': delivery['start_command'],
            'deliverables': [*delivery['artifacts'], 'docs/project/blueprint.json', 'docs/project/blueprint.md'],
            'verify': [{'id': f'check-{i}', 'name': shlex.join(check['cmd']), **check}
                       for i, check in enumerate(delivery['checks'], 1)]}
