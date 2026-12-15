"""新建和接入共用的方案、任务、审核与交付状态。"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import sean_planning as planning
import sean_project as project
import sean_navigation as navigation
import sean_walkthrough as walkthrough

STAGES = ('plan', 'prototype', 'technical', 'delivery')
MODES = {'collab': STAGES[:2], 'strict': STAGES, 'auto': ()}
MODE_FILE = 'docs/project/workflow.json'


def settings(root: Path) -> dict:
    path = planning.safe_path(root, MODE_FILE)
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding='utf-8'))
    if data not in (dict(mode=mode, **extra) for mode in MODES for extra in
                    ({}, {'entry': 'adopted'}, {'entry': 'adopted', 'prototype': True})):
        raise ValueError(f'无法识别的协作设置 {MODE_FILE}')
    return data


def read_mode(root: Path) -> str | None:
    return settings(root).get('mode')


def write_mode(root: Path, mode: str, *, adopted=False, prototype=False) -> None:
    data = {'mode': mode}
    if adopted:
        data['entry'] = 'adopted'
        if prototype:
            data['prototype'] = True
    project.write_json(planning.safe_path(root, MODE_FILE), data)


def new(mode: str, *, adopted=False, prototype=False) -> dict:
    flow = {'mode': mode, 'phase': 'PLANNING', 'approvals': {}, 'reviews': []}
    if adopted:
        flow.update(entry='adopted', stages=['plan', 'technical', 'delivery'] if mode == 'strict' else ['plan'])
        if prototype:
            flow['stages'].insert(1, 'prototype')
    return flow


def invalidate(flow: dict, stage: str) -> None:
    for later in STAGES[STAGES.index(stage):]:
        flow['approvals'].pop(later, None)
    if flow['reviews']:
        last = flow['reviews'][-1]
        if last['status'] == 'pending' and last['stage'] in STAGES[STAGES.index(stage):]:
            last['status'] = 'superseded'


def checked_blueprint(root: Path, state: dict) -> dict:
    data = project.load_blueprint(root)
    errors = project.validate_blueprint(root, data)
    if errors:
        raise ValueError('\n'.join(errors[:5]))
    if any(data[key] != state[key] for key in ('name', 'profile', 'type')):
        raise ValueError('蓝图与工程名称、类型或 profile 不一致，不能覆盖式切换工程')
    return data


def artifact(stage: str, data: dict) -> str:
    return {'plan': 'docs/project/blueprint.md',
            'prototype': planning.prototype_dir(data) + '/index.html',
            'technical': planning.TECHNICAL,
            'delivery': 'sean project status'}[stage]


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def check_prototype(root: Path, flow: dict, data: dict, *, prepare: bool) -> None:
    files = planning.prototype_files(root, data)
    key = digest([walkthrough.engine_fingerprint(), data,
                  [(p.relative_to(root).as_posix(), project.file_checksum(p)) for p in files]])
    old = flow.get('prototype_check', {})
    if old.get('digest') == key and (old['status'] == 'pass' or not prepare):
        return
    if not prepare:
        raise ValueError('原型走查已过期，请重新 review')
    result = walkthrough.check(data, root / planning.prototype_dir(data), files)
    flow['prototype_check'] = dict(result, digest=key, at=project.now_iso())


def signature(root: Path, state: dict, data: dict, stage: str) -> str:
    if stage == 'plan':
        rendered = project.project_paths(root).blueprint_md.read_text(encoding='utf-8')
        if rendered != project.render_markdown(data):
            raise ValueError('蓝图与人读方案不同步，请重新 review')
        return digest(data)
    if stage == 'prototype':
        return digest([(p.relative_to(root).as_posix(), project.file_checksum(p))
                       for p in planning.prototype_files(root, data)])
    if stage == 'technical':
        path = planning.safe_path(root, planning.TECHNICAL)
        if not path.is_file() or not path.read_text(encoding='utf-8').strip():
            raise ValueError(f'缺少技术计划 {path}')
        return project.file_checksum(path)
    verification = state.get('verification') or {}
    if (state['status'] not in ('VERIFIED', 'DELIVERED', 'BUILT') or
            verification.get('status') != 'pass' or verification.get('fingerprint') != project.fingerprint(root)):
        raise ValueError('验收证据缺失或已过期，请重新 verify')
    for step in verification['steps']:
        if step['id'] == 'apk' and step.get('sha256') != project.file_checksum(root / 'docs/.sean/app-debug.apk'):
            raise ValueError('APK 已变化，请重新 verify')
    return digest(verification)


def pending(flow: dict) -> dict | None:
    last = flow['reviews'][-1] if flow['reviews'] else None
    return last if last and last['status'] == 'pending' else None


def changed_cases(flow: dict, data: dict) -> list[str]:
    cases = {case['id']: case for case in data['acceptance']}
    return [case['id'] for case in flow.get('protected', []) if cases.get(case['id']) != case]


def needs_walkthrough(data: dict) -> bool:
    return navigation.structured(data) or any('walkthrough' in case for case in data['acceptance'])


def next_gate(root: Path, state: dict, *, delivery=False, prepare=False, for_change=False) -> tuple[str, str] | None:
    """依赖顺序不可跳过。只有显式 review / build 可以写入新草稿。"""
    flow = state.get('workflow')
    config = settings(root)
    adopted = state.get('build', {}).get('adopted', False)
    if (config.get('mode') != (flow or {}).get('mode') or
            config.get('entry') != (flow or {}).get('entry') or
            adopted != (config.get('entry') == 'adopted') or (state['profile'] == 'existing') != adopted or
            (adopted and config.get('prototype', False) != ('prototype' in flow['stages']))):
        raise ValueError(f'{MODE_FILE} 与本地审核模式不一致，请恢复原文件')
    if not flow:
        return None
    data = checked_blueprint(root, state)
    stages = flow.get('stages', MODES[flow['mode']])
    for stage in STAGES:
        if stage == 'delivery' and not delivery:
            break
        if stage == 'prototype' and adopted and stage not in stages:
            continue
        if prepare:
            if stage == 'plan':
                path = project.project_paths(root).blueprint_md
                text = project.render_markdown(data)
                if not path.exists() or path.read_text(encoding='utf-8') != text:
                    path.write_text(text, encoding='utf-8')
                state['title'] = data['title']
            elif stage in ('prototype', 'technical'):
                planning.ensure_draft(root, flow, stage, data)
        if (stage == 'prototype' and needs_walkthrough(data) and not for_change
                and (prepare or stage not in stages or (pending(flow) or {}).get('stage') == stage)):
            try:
                check_prototype(root, flow, data, prepare=prepare)
            except (OSError, ValueError):
                if prepare:
                    # 保留已写入草稿的指纹。重试时仍能识别用户定制，不能发布未走查版本。
                    flow.pop('prototype_check', None)
                    project.save_project(root, state)
                raise
        if stage not in stages and not (stage == 'plan' and changed_cases(flow, data)):
            continue
        if (adopted and flow['mode'] == 'auto' and stage == 'plan' and not changed_cases(flow, data)
                and not pending(flow) and flow.get('delivery_scope') == digest(data['delivery'])):
            continue
        approved = flow['approvals'].get(stage)
        if not prepare and not approved and (pending(flow) or {}).get('stage') != stage:
            return stage, ''
        try:
            value = signature(root, state, data, stage)
        except (OSError, ValueError) as exc:
            if for_change:
                return stage, ''
            raise ValueError(f'{stage} 暂不可审核，{exc}') from exc
        if value != approved:
            return stage, value
    return None


def require_ready(root: Path, state: dict, *, delivery=False) -> None:
    gate = next_gate(root.resolve(), state, delivery=delivery)
    if gate:
        raise ValueError(f'{gate[0]} 尚未确认或已修改，先运行 sean project review')


def review(root: Path, *, delivery=False) -> dict | None:
    root = root.resolve()
    state = project.load_project(root)
    flow = state.get('workflow')
    if not flow:
        raise ValueError('此工程未启用分阶段审核。需要调整时使用 sean build 描述修改内容')
    gate = next_gate(root, state, delivery=delivery, prepare=True)
    if gate:
        stage, value = gate
        last = pending(flow)
        if last and (last['stage'], last['digest']) == gate:
            if stage == 'prototype' and last.get('walkthrough') != flow.get('prototype_check'):
                last['walkthrough'] = flow['prototype_check']
                project.save_project(root, state)
            return last
        invalidate(flow, stage)
        data = project.load_blueprint(root)
        entry = {'stage': stage, 'digest': value, 'version': f"v{len(flow['reviews']) + 1}-{value[:10]}",
                 'artifact': artifact(stage, data), 'status': 'pending', 'at': project.now_iso()}
        if stage == 'plan':
            entry['blueprint'] = data
            entry['changed_cases'] = changed_cases(flow, data)
            entry['previous'] = [case for case in flow.get('protected', []) if case['id'] in entry['changed_cases']]
        if stage == 'prototype' and needs_walkthrough(data):
            entry['walkthrough'] = flow['prototype_check']
        flow['reviews'].append(entry)
        flow['phase'] = stage.upper() + '_REVIEW'
        if stage != 'delivery':
            clear_evidence(state)
        project.save_project(root, state)
        return entry
    if not pending(flow) and state['status'] not in ('DELIVERED', 'BUILT'):
        flow['phase'] = 'READY_TO_DELIVER' if delivery else 'IMPLEMENTING'
    project.save_project(root, state)
    return None


def clear_evidence(state: dict) -> None:
    state.update(status='SCAFFOLDED' if state.get('scaffold') or state.get('build', {}).get('prepared') else 'DRAFT',
                 verification=None, delivered_at=None, blocked_reason=None)
    state.pop('built_at', None)
    state.pop('package', None)
    if state.get('build', {}).get('adopted'):
        state['status'] = 'READY'


def describe(entry: dict) -> str:
    summary = f"等待确认 {entry['stage']} {entry['version']}  {entry['artifact']}"
    report = entry.get('walkthrough')
    if report and report['status'] == 'pass':
        summary += (f"\n浏览器原型走查通过 · {report['routes']} 个地址 · {len(report['roles'])} 个角色 · "
                    f"{len(report.get('behavior_cases', []))} 个真实业务场景 · "
                    f"{len(report.get('demo_cases', report['cases']))} 个演示场景 · "
                    f"{report['widths']} px，原型走查不代替生产业务验收")
        journeys = report.get('journeys', [])
        if journeys:
            count = sum(len(item['cases']) for item in journeys)
            summary += f"\n{len(journeys)} 条连续业务旅程通过 · {count} 个连续场景"
            for item in journeys:
                summary += f"\n{item['name']}"
                if item.get('entities'):
                    summary += ' · 关联对象 ' + '、'.join(f"`{entity}`" for entity in item['entities'])
                if item.get('handoffs'):
                    summary += ' · 角色交接 ' + ' → '.join(
                        [item['handoffs'][0].split(' → ')[0],
                         *[handoff.split(' → ')[1] for handoff in item['handoffs']]])
    elif report:
        summary += '\n浏览器原型未走查，' + report['reason']
    if entry.get('changed_cases'):
        summary += '\n已修改或删除的验收场景，请逐项确认 ' + ' '.join(entry['changed_cases'])
        current = {c['id']: c for c in entry['blueprint']['acceptance']}
        for old in entry.get('previous', []):
            name = old['id']
            if name not in current:
                summary += f"\n{name} 删除  {old['given']} → {old['when']} → {old['then']}"
                continue
            for key in ('flow', 'given', 'when', 'then', 'action', 'confirm', 'state', 'feedback', 'walkthrough'):
                if old.get(key) != current[name].get(key):
                    before, after = old.get(key, '无'), current[name].get(key, '无')
                    if key == 'walkthrough':
                        before, after = (json.dumps(value, ensure_ascii=False) for value in (before, after))
                    summary += f"\n{name} {key}  {before} → {after}"
    return summary


def approve(root: Path, stage: str, version: str, by: str, allow_case=()) -> None:
    root = root.resolve()
    state = project.load_project(root)
    flow = state.get('workflow')
    entry = pending(flow) if flow else None
    if not by.strip() or not entry or stage != entry['stage'] or version != entry['version']:
        raise ValueError('需提供确认人及当前待审阶段和版本，先运行 sean project status')
    if next_gate(root, state, delivery=stage == 'delivery') != (stage, entry['digest']):
        raise ValueError('待审内容已变化，请重新 review 并确认新版本')
    if set(entry.get('changed_cases', [])) != set(allow_case):
        raise ValueError('请用 --allow-case 逐项确认修改或删除的场景 ' + ' '.join(entry.get('changed_cases', [])))
    if stage == 'plan':
        if flow.get('entry') == 'adopted':
            import sean_iterations
            sean_iterations.update_scope(root, state, entry['blueprint'])
            flow['delivery_scope'] = digest(entry['blueprint']['delivery'])
        flow['protected'] = entry['blueprint']['acceptance']
    entry.update(status='approved', by=by.strip(), approved_at=project.now_iso())
    flow['approvals'][stage] = entry['digest']
    flow['phase'] = {'plan': 'PROTOTYPING', 'prototype': 'TECHNICAL_PLANNING',
                     'technical': 'IMPLEMENTING', 'delivery': 'READY_TO_DELIVER'}[stage]
    if stage == 'plan' and 'prototype' not in flow.get('stages', STAGES):
        flow['phase'] = 'TECHNICAL_PLANNING'
    project.save_project(root, state)


def print_status(root: Path, state: dict) -> None:
    flow = state.get('workflow')
    if not flow:
        return
    print(f"协作模式 {flow['mode']}  阶段 {flow['phase']}")
    for change in flow.get('changes', []):
        if change['status'] == 'open':
            print('调整中', change['snapshot'], change['request'], change['impact'])
    entry = pending(flow)
    try:
        if flow.get('progress') or state.get('build', {}).get('prepared'):
            data = checked_blueprint(root, state)
            for wave in planning.task_waves(data):
                print(f'第 {wave.number} 批')
                for task in wave.tasks:
                    record = flow.get('progress', {}).get(task.flow)
                    message = '未记录模块测试'
                    if record:
                        message = record['green']
                        if (record['iteration'] != len(flow.get('changes', [])) or
                                record['plan'] != digest(data)):
                            message += '（需复测）'
                    print(f"  {task.flow} [{' '.join(task.cases)}] {task.name} · {message}")
        gate = next_gate(root.resolve(), state, delivery=state['status'] in ('VERIFIED', 'BUILT', 'DELIVERED'))
        if gate and entry and gate == (entry['stage'], entry['digest']):
            print(describe(entry))
        elif gate:
            print(f'{gate[0]} 需要重新提交，运行 sean project review')
    except (OSError, ValueError) as exc:
        print(f'审核暂停 {exc}')


def cmd_review(args) -> int:
    root = Path(args.project_root)
    state = project.load_project(root)
    entry = review(root, delivery=state['status'] in ('VERIFIED', 'BUILT', 'DELIVERED') and
                   not project.status(root)['stale'])
    print(describe(entry) if entry else '没有待确认项，使用 --resume 继续')
    return 0


def cmd_approve(args) -> int:
    approve(Path(args.project_root), args.stage, args.version, args.by, args.allow_case)
    print(f'已确认 {args.stage} {args.version}，使用 --resume 继续')
    return 0


def cmd_progress(args) -> int:
    root = Path(args.project_root).resolve()
    state = project.load_project(root)
    require_ready(root, state)
    flow = state.get('workflow')
    if not flow or not state.get('build', {}).get('prepared'):
        raise ValueError('先完成审核并创建工程')
    data = checked_blueprint(root, state)
    cases = [c['id'] for c in data['acceptance'] if c['flow'] == args.flow]
    if not cases or not args.red.strip() or not args.green.strip():
        raise ValueError('需要有效的流程 ID、失败现象和通过结果')
    flow.setdefault('progress', {})[args.flow] = {
        'cases': cases, 'red': args.red, 'green': args.green, 'at': project.now_iso(),
        'iteration': len(flow.get('changes', [])), 'plan': digest(data),
    }
    project.save_project(root, state)
    print('已记录模块', args.flow, *cases, '仍需项目验收')
    return 0


def add_commands(sub) -> None:
    progress = sub.add_parser('progress', help='记录按流程执行的模块测试结果')
    progress.add_argument('flow')
    progress.add_argument('--red', required=True)
    progress.add_argument('--green', required=True)
    progress.set_defaults(func=cmd_progress)
    sub.add_parser('review', help='生成或更新下一份审核稿').set_defaults(func=cmd_review)
    approval = sub.add_parser('approve', help='记录用户对指定版本的明确确认')
    approval.add_argument('stage', choices=STAGES)
    approval.add_argument('--version', required=True)
    approval.add_argument('--by', required=True)
    approval.add_argument('--allow-case', action='append', default=[], help='明确同意改写或移除指定的原验收场景，可重复')
    approval.set_defaults(func=cmd_approve)
