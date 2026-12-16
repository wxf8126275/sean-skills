"""从项目蓝图提供可编辑的原型和实施计划，不生成业务代码。"""
from __future__ import annotations

import hashlib
import html
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import sean_project as project
import sean_dispatch as dispatch
import sean_proto
import sean_navigation as navigation
import sean_interactions as interactions

TECHNICAL = 'docs/project/implementation.md'


def prototype_dir(blueprint: dict) -> str:
    return f"prototype/{blueprint['name']}"


@dataclass
class FlowTask(dispatch.Task):
    flow: str = ''
    cases: list[str] = field(default_factory=list)


def task_waves(data: dict) -> list[dispatch.Wave]:
    """按已校验的流程生成任务。进度按稳定的 flow ID 保存，不维护另一套任务表。"""
    ids = {item['id']: i for i, item in enumerate(data['flows'], 1)}
    deps = project.dependencies(data)
    tasks = []
    for item in data['flows']:
        name = item['id']
        cases = [case for case in data['acceptance'] if case['flow'] == name]
        tasks.append(FlowTask(id=ids[name], name=item['name'], flow=name,
                              depends_on=[ids[key] for key in deps[name]],
                              steps=item['steps'], cases=[case['id'] for case in cases],
                              acceptance=item['acceptance']))
    return dispatch.group_waves(tasks)


def technical_plan(blueprint: dict) -> str:
    web = blueprint['type'] == 'web'
    profile = project.execution_profile(blueprint)
    tests = 'tests/acceptance.js' if web else 'tests/Acceptance.java'
    model = '、'.join(e['label'] for e in blueprint['data']['entities'])
    lines = [f"# {blueprint['title']} · 技术方案与任务", '',
             '## 工程与数据', '',
             ('- Python + SQLite，原生 HTML/CSS/JS。服务端负责鉴权和输入校验。'
              if web else '- 原生 Java。业务类独立于 Activity，本地记录在重新启动后复测。'),
             f'- 数据对象：{model}。结构变化先验证旧数据兼容、迁移和恢复。',
             f'- 界面与业务：{"app/static/、app/server.py、app/db.py" if web else "app/src/MainActivity.java、app/src/"}。',
             f'- 场景测试：{tests}。每批先复现失败，再实现及回归。', '',
             '## 分批实施', '']
    if profile['name'] == 'existing':
        lines = [lines[0], '', '## 原工程', '', '- 沿用仓库架构、数据和现有测试。',
                 '- 受管文件：' + '、'.join(blueprint['delivery']['artifacts']),
                 '- 先复现失败，再实现和回归。', '', '## 分批实施', '']
    deps = project.dependencies(blueprint)
    cases = {c['id']: c for c in blueprint['acceptance']}
    for wave in task_waves(blueprint):
        for task in wave.tasks:
            lines += [f"### 第 {wave.number} 批 · {task.name} (`{task.flow}`)", '',
                      '- 依赖 ' + ('、'.join(deps[task.flow]) or '无'),
                      '- ' + ' → '.join(task.steps), '- ' + task.acceptance]
            for key in task.cases:
                case = cases[key]
                lines.append(f"- {key}  {case['given']} → {case['when']} → {case['then']}")
            for item in blueprint.get('interactions', []):
                if item['flow'] == task.flow:
                    lines += ['', f"#### {item['label']} · `{item['id']}`", '', *interactions.operation_details(item)]
            lines.append('')
    journeys = blueprint.get('journeys', [])
    if journeys:
        roles = {role['id']: role['name'] for role in blueprint['roles']}
        flows = {flow['id']: flow for flow in blueprint['flows']}
        by_case = {case['id']: case for case in blueprint['acceptance']}
        lines += ['## 连续业务回归旅程', '']
        for journey in journeys:
            lines += [f"### {journey['name']} · `{journey['id']}`", '',
                      f"- 目标 {journey['goal']}"]
            if journey.get('entities'):
                labels = {entity['name']: entity['label'] for entity in blueprint['data']['entities']}
                lines.append('- 关联对象 ' + '、'.join(labels[name] for name in journey['entities']))
            for index, case_id in enumerate(journey['cases'], 1):
                case = by_case[case_id]
                actor = flows[case['flow']]['actor']
                lines.append(f"{index}. {roles[actor]} · `{case_id}` · {case['when']} → {case['then']}")
            lines.append('')
    lines += ['## 全量回归', '', ' → '.join(step['name'] for step in profile['verify']),
              '本机验收后按清单生成源码包。' if profile['name'] != 'android-java' else
              '单独记录设备安装和交互测试，调试签名不用于发布。', '']
    return '\n'.join(lines)


def handoff(data: dict, verification: dict, flow: dict) -> str:
    """交接只引用公开方案及本次证据。原始反馈、测试日志和审核人留在本地。"""
    lines = [f"# {data['title']} · 开发交接", '', data['summary'], '', '## 范围与任务', '',
             *['- ' + item for item in data['scope']['in']]]
    for change in flow.get('changes', []):
        if change['status'] == 'open' or change.get('fingerprint') == verification['fingerprint']:
            lines.append(f"- 本轮变更 {change['kind']}，本地快照 {change['snapshot']}")
    for wave in task_waves(data):
        for task in wave.tasks:
            lines.append(f"- 第 {wave.number} 批 · {task.name} (`{task.flow}`) · {' '.join(task.cases)}")
    lines += ['', '## 运行与回归', '', '    ' + data['delivery']['start_command'], '',
              '交付范围 ' + '、'.join(data['delivery']['artifacts']), '']
    lines.extend(f"- {step['cmd']} · 退出码 {step['exit']}" for step in verification['steps'])
    lines += ['', '详细验收记录见 `DELIVERY.md`。继续修改时用 `sean build` 描述需求。', '',
              '## 边界', '', *['- ' + item for item in data['scope']['out']]]
    if data['profile'] == 'android-java':
        lines.append('- 调试包未做设备验收。')
    if data['profile'] == 'existing':
        lines.append('- 按方案把测试命令关联到场景。未验证清单外文件，使用时需保留原仓库环境。')
    return '\n'.join(lines) + '\n'


def prototype(blueprint: dict) -> str:
    """生成一个可离线打开的原型，只嵌入页面交互所需数据。"""
    model = {k: blueprint[k] for k in ('name', 'roles', 'pages', 'flows', 'acceptance')}
    model.update(routes=navigation.routes(blueprint), entities=blueprint['data']['entities'])
    model['interactions'] = blueprint.get('interactions', [])
    templates = project.SKILL_ROOT / 'templates'
    template = (templates / 'project-prototype.html').read_text(encoding='utf-8')
    values = {'TITLE': html.escape(blueprint['title']), 'TYPE': blueprint['type'],
              'MODEL': json.dumps(model, ensure_ascii=False).replace('<', r'\u003c'),
              'STYLE': (templates / 'project-prototype.css').read_text(encoding='utf-8'),
              'SCRIPT': (templates / 'project-prototype.js').read_text(encoding='utf-8')}
    return re.sub(r'\{\{(\w+)\}\}', lambda match: values[match[1]], template)


def safe_path(root: Path, rel: str) -> Path:
    root = root.resolve()
    path = root / rel
    if not path.is_relative_to(root) or path.resolve() != path or path.is_symlink():
        raise ValueError(f'无效路径或符号链接 {rel}')
    return path


def ensure_draft(root: Path, flow: dict, stage: str, blueprint: dict) -> None:
    """只更新仍与生成稿相同的文件。宿主定制的内容保留供复核。"""
    is_proto = stage == 'prototype'
    rel = prototype_dir(blueprint) + '/index.html' if is_proto else TECHNICAL
    path = safe_path(root, rel)
    drafts = flow.setdefault('drafts', {})
    current = project.file_checksum(path)
    if current and current != drafts.get(stage):
        return
    if current and is_proto and not navigation.structured(blueprint) and not flow.get('prototype_template'):
        # 升级技能本身不应改写 v6.0 待审或已审稿。
        return
    if not current and stage in drafts:
        raise ValueError(f'缺少 {rel}，请恢复或补齐后再审核')
    contents = prototype(blueprint) if is_proto else technical_plan(blueprint)
    checksum = hashlib.sha256(contents.encode()).hexdigest()
    if current != checksum:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents, encoding='utf-8')
    drafts[stage] = checksum
    if is_proto:
        flow['prototype_template'] = '6.4'


def prototype_files(root: Path, blueprint: dict) -> list[Path]:
    base = safe_path(root, prototype_dir(blueprint))
    if not (base / 'index.html').is_file():
        raise ValueError(f'缺少原型入口 {base}/index.html')
    paths = []
    interactive = False
    for path in sorted(base.rglob('*')):
        if path.is_symlink():
            raise ValueError(f'原型不支持符号链接 {path.name}')
        if not path.is_file():
            continue
        paths.append(path)
        if path.suffix == '.js':
            interactive |= 'addEventListener' in path.read_text(encoding='utf-8')
        if path.suffix != '.html':
            continue
        body = path.read_text(encoding='utf-8')
        links = sean_proto.links_in(body)
        for link in links:
            dest = (path.parent / link).resolve()
            if not dest.is_relative_to(base) or not dest.is_file():
                raise ValueError(f'原型死链或越界 {path.name} → {link}')
        interactive |= bool(sean_proto.gate.html_metrics(path)['bindings'] or
                            any(link.endswith('.html') for link in links))
    if not interactive:
        raise ValueError('请补齐可交互原型，至少需要页面跳转或交互绑定')
    return paths
