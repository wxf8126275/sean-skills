"""项目调整与本地快照。回退只恢复受管文件，默认预览，执行前再备份。"""
from __future__ import annotations

import hashlib
import json
import os
import stat
import tempfile
import zipfile
from pathlib import Path

import sean_planning as planning
import sean_existing
import sean_project as project
import sean_workflow as workflow

BLUEPRINT = 'docs/project/blueprint.json'
MARKDOWN = 'docs/project/blueprint.md'
FIXED = {BLUEPRINT, MARKDOWN, planning.TECHNICAL, 'README.md', 'AGENTS.md', '.gitignore'}
CHANGE_TYPES = ('adjust', 'enhance', 'redesign', 'bug')


def managed(rel: str, state: dict, data: dict) -> bool:
    path = Path(rel)
    if path.is_absolute() or not path.parts or path.as_posix() != rel or '\\' in rel:
        return False
    if data['profile'] == 'existing' and not rel.startswith('prototype/' + state['name'] + '/'):
        return rel in (BLUEPRINT, MARKDOWN, planning.TECHNICAL) or rel in data['delivery']['artifacts']
    if rel in FIXED:
        return True
    if any(part.startswith('.') or part in project.IGNORE_DIRS for part in path.parts):
        return False
    if path.parts[0] not in ('app', 'tests', 'tools') and not rel.startswith('prototype/' + state['name'] + '/'):
        return False
    return (path.suffix in project.PACKAGE_SUFFIXES or rel == 'app/entities.json' or
            (rel in data['delivery']['artifacts'] and path.suffix == '.json'))


def sources(root: Path, state: dict, data: dict) -> dict[str, bytes]:
    files = {}
    existing = data['profile'] == 'existing'
    files_to_save = {BLUEPRINT, MARKDOWN, planning.TECHNICAL, *data['delivery']['artifacts']} if existing else FIXED
    for rel in sorted(files_to_save):
        path = planning.safe_path(root, rel)
        if path.is_file():
            files[rel] = path.read_bytes()
    folders = [] if existing else ['app', 'tests', 'tools']
    for folder in [*folders, planning.prototype_dir(data)]:
        directory = planning.safe_path(root, folder)
        for path in sorted(directory.rglob('*')):
            if path.is_symlink():
                raise ValueError(f'快照路径不能使用符号链接 {path}')
            rel = path.relative_to(root).as_posix()
            if path.is_file() and managed(rel, state, data):
                files[rel] = path.read_bytes()
    return files


def snapshot(root: Path, state: dict, files: dict[str, bytes], note: str) -> str:
    history = state.setdefault('snapshots', [])
    name = f'S{len(history) + 1}'
    target = planning.safe_path(root, f'docs/.sean/snapshots/{name}.zip')
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with target.open('xb') as handle:
        try:
            with zipfile.ZipFile(handle, 'w', compression=zipfile.ZIP_DEFLATED) as bundle:
                for rel, raw in files.items():
                    bundle.writestr(rel, raw)
        except BaseException:
            target.unlink(missing_ok=True)
            raise
    history.append({'id': name, 'at': project.now_iso(), 'note': note,
                    'resources': [rel for rel in files if (sean_existing.artifact_allowed(rel)
                                  if state['profile'] == 'existing' else rel.endswith('.json') and rel not in FIXED)],
                    'sha256': project.file_checksum(target)})
    project.save_project(root, state)
    return name


def restore_files(root: Path, state: dict, version: str) -> dict[str, bytes]:
    for record in state.get('workflow', {}).get('reviews', []):
        if record['version'] == version and record['stage'] == 'plan':
            data = record['blueprint']
            if workflow.digest(data) != record['digest']:
                raise ValueError('历史方案校验失败')
            return {BLUEPRINT: (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode(),
                    MARKDOWN: project.render_markdown(data).encode()}
    record = next((s for s in state.get('snapshots', []) if s['id'] == version), None)
    if not record:
        raise ValueError('找不到该快照或方案版本，请先查看 history')
    path = planning.safe_path(root, f'docs/.sean/snapshots/{version}.zip')
    checksum = project.file_checksum(path)
    if not checksum or checksum != record['sha256']:
        raise ValueError('快照丢失或校验失败')
    try:
        with zipfile.ZipFile(path) as bundle:
            files = {rel: bundle.read(rel) for rel in bundle.namelist()}
    except zipfile.BadZipFile as exc:
        raise ValueError('快照已损坏') from exc
    data = json.loads(files.get(BLUEPRINT, b'{}'))
    if project.validate_blueprint(root, data) or any(state[k] != data[k] for k in ('name', 'profile', 'type')):
        raise ValueError('快照蓝图与当前工程不一致')
    # 回退前备份也必须能恢复仅旧版蓝图声明的资源。
    extra = set(record.get('resources', [])) - set(data['delivery']['artifacts'])
    data['delivery']['artifacts'].extend(extra)
    if data['profile'] == 'existing' and sean_existing.validate(root, data):
        raise ValueError('快照文件清单无效')
    if any(not managed(rel, state, data) for rel in files):
        raise ValueError('快照与工程不一致或包含不受管路径')
    return files


def cmd_snapshot(args) -> int:
    root = Path(args.project_root).resolve()
    state = project.load_project(root)
    data = workflow.checked_blueprint(root, state)
    print('已保存', snapshot(root, state, sources(root, state, data), args.note))
    return 0


def cmd_history(args) -> int:
    state = project.load_project(Path(args.project_root))
    flow = state.get('workflow', {})
    if args.version:
        record = next((r for r in flow.get('reviews', []) if r['version'] == args.version), None)
        if not record or record['stage'] != 'plan':
            raise ValueError('请选择 history 中的 plan 版本')
        print(project.render_markdown(record['blueprint']))
        return 0
    for entry in flow.get('reviews', []):
        print(entry['version'], entry['stage'], entry['status'], entry.get('by', ''), entry['at'])
    for record in state.get('snapshots', []):
        print(record['id'], record['at'], record['note'])
    for change in flow.get('changes', []):
        print(change['snapshot'], change['kind'], change['status'], change['request'], change['impact'])
    return 0


def write_file(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        tmp = Path(handle.name)
        handle.write(raw)
    try:
        if path.exists():
            tmp.chmod(stat.S_IMODE(path.stat().st_mode))
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def cmd_rollback(args) -> int:
    root = Path(args.project_root).resolve()
    state = project.load_project(root)
    target = restore_files(root, state, args.version)
    try:
        data = workflow.checked_blueprint(root, state)
    except (FileNotFoundError, ValueError):
        data = json.loads(target[BLUEPRINT])
    current = sources(root, state, data)
    for rel in target.keys() - current.keys():
        path = planning.safe_path(root, rel)
        if path.is_file():
            current[rel] = path.read_bytes()
    changed = sorted(rel for rel, raw in target.items() if current.get(rel) != raw)
    for rel in changed:
        path = planning.safe_path(root, rel)
        if path.exists() and not path.is_file():
            raise ValueError(f'不能覆盖目录 {path}')
        print('恢复', rel)
    if args.version.startswith('S'):
        for rel in sorted(current.keys() - target.keys()):
            print('保留新增文件', rel)
    if not changed:
        print('当前内容一致，无需回退')
        return 0
    token = workflow.digest([args.version, {k: hashlib.sha256(v).hexdigest() for k, v in current.items()}])
    if not args.execute:
        print('仅预览。确认后追加 --execute --current', token)
        return 0
    if args.current != token:
        raise ValueError('文件已变化或未预览，重新预览后再执行')
    backup = snapshot(root, state, current, '回退到 ' + args.version + ' 前')
    workflow.clear_evidence(state)
    if flow := state.get('workflow'):
        workflow.invalidate(flow, 'delivery')
        flow.pop('progress', None)
        flow['phase'] = 'RESTORED'
        for change in flow.get('changes', []):
            if change['status'] == 'open':
                change['status'] = 'interrupted'
    project.save_project(root, state)
    for rel in changed:
        write_file(planning.safe_path(root, rel), target[rel])
    state['title'] = project.load_blueprint(root)['title']
    project.save_project(root, state)
    print(f'已回退到 {args.version}，原内容保存在 {backup}。数据库未修改，请核对迁移并用 --resume 重新验收。')
    return 0


def implementation_digest(root: Path, state: dict, data: dict) -> str:
    if data['profile'] == 'existing':
        return workflow.digest({rel: project.file_checksum(planning.safe_path(root, rel))
                                for rel in data['delivery']['artifacts']})
    return workflow.digest({rel: hashlib.sha256(raw).hexdigest()
                            for rel, raw in sources(root, state, data).items()
                            if not rel.startswith(('prototype/', 'docs/'))})


def update_scope(root: Path, state: dict, data: dict) -> None:
    """接入工程扩大范围时，先保护原来不受管的文件。清单本身不算实现。"""
    changes = state['workflow'].get('changes', [])
    if not changes or changes[-1]['status'] != 'open':
        return
    change = changes[-1]
    paths = data['delivery']['artifacts']
    if set(paths) == set(change['tracked']):
        return
    if set(paths) - set(change['tracked']):
        saved = snapshot(root, state, sources(root, state, data), '扩展交付清单前的源码')
        change.setdefault('scope_snapshots', []).append(saved)
        print(f'新增文件已纳入受管范围，开发前快照 {saved}')
    change.update(tracked=paths, before=implementation_digest(root, state, data))


def require_updated(root: Path, state: dict) -> None:
    changes = state.get('workflow', {}).get('changes', [])
    if changes and changes[-1]['status'] == 'open':
        current = implementation_digest(root, state, workflow.checked_blueprint(root, state))
        if changes[-1]['before'] == current:
            raise ValueError('已记录调整，但尚未修改工程文件或测试，不能当作已完成交付')


def record_change(root: Path, kind: str, request: str, *, impact: str = '', major: bool = False,
                  initial: bool = False) -> int:
    """build 和独立变更命令共用一次快照及审核状态转换。"""
    root = root.resolve()
    state = project.load_project(root)
    if not state.get('build') or not state.get('workflow') or kind not in CHANGE_TYPES or not request.strip():
        raise ValueError('请在已有 build 工程中说明要做的修改')
    data = workflow.checked_blueprint(root, state)
    # 上一条反馈可能刚撤销审批，尚未生成新稿。沿用最早的未审阶段。
    gate = workflow.next_gate(root, state, for_change=True)
    flow = state['workflow']
    stage = gate[0] if gate else 'delivery'
    if major or kind == 'enhance':
        stage = 'plan'
    elif kind == 'redesign' and stage != 'plan':
        stage = 'prototype'
    saved = snapshot(root, state, sources(root, state, data), kind + ' ' + request)
    if kind == 'redesign' and 'stages' in flow and 'prototype' not in flow['stages']:
        flow['stages'].insert(1, 'prototype')
        workflow.write_mode(root, flow['mode'], adopted=True, prototype=True)
    workflow.invalidate(flow, stage)
    workflow.clear_evidence(state)
    changes = flow.setdefault('changes', [])
    item = {'kind': kind, 'request': request, 'impact': impact, 'stage': stage,
            'before': implementation_digest(root, state, data),
            'snapshot': saved, 'at': project.now_iso(), 'status': 'open'}
    if data['profile'] == 'existing':
        item['tracked'] = data['delivery']['artifacts']
    changes.append(item)
    flow['phase'] = 'IMPLEMENTING' if stage == 'delivery' else 'REVISING_' + stage.upper()
    project.save_project(root, state)
    print(f"已记录 {kind}，调整前快照 {saved}。{impact}")
    print('保留并回归', ' '.join(case['id'] for case in data['acceptance']))
    if not initial:
        print(f'请先修改 {stage}，再运行 review。' if stage != 'delivery' else '在现有工程中增量修改，完成后用 --resume 重新验收。')
    return 0


def cmd_change(args) -> int:
    return record_change(Path(args.project_root), args.command, args.request, impact=args.impact, major=args.major)


def add_commands(sub) -> None:
    for command in CHANGE_TYPES:
        change = sub.add_parser(command, help='保存变更前快照并记录调整内容')
        change.add_argument('request')
        change.add_argument('--impact', default='', help='受影响的流程、文件和回归范围')
        change.add_argument('--major', action='store_true', help='重新审核产品方案及后续阶段')
        change.set_defaults(func=cmd_change)
    history = sub.add_parser('history', help='显示审核、快照与迭代历史')
    history.add_argument('--version', help='查看指定的历史产品方案')
    history.set_defaults(func=cmd_history)
    save = sub.add_parser('snapshot', help='备份当前受管源码、测试及方案')
    save.add_argument('--note', default='手动快照')
    save.set_defaults(func=cmd_snapshot)
    restore = sub.add_parser('rollback', help='预览或恢复快照或历史产品方案')
    restore.add_argument('version')
    restore.add_argument('--execute', action='store_true')
    restore.add_argument('--current', help='预览返回的当前内容指纹')
    restore.set_defaults(func=cmd_rollback)
