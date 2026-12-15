"""操作级交互约定与声明式原型走查，不改变原有页面层级。"""
from __future__ import annotations

CONTROL_ACTIONS = {'click', 'fill', 'select', 'check'}
ASSERTIONS = {'text', 'value', 'checked', 'visible', 'count', 'hash'}
STEP_ARGUMENTS = {
    'click': {'selector'}, 'fill': {'selector', 'value'}, 'select': {'selector', 'value'},
    'check': {'selector', 'checked'}, 'assert': ASSERTIONS | {'selector'}, 'wait': {'ms'},
    'reload': set(), 'back': set(), 'forward': set(),
}


def validate(data: dict, page_routes: list[dict]) -> list[str]:
    errors = []
    pages = {p['id']: p for p in data['pages']}
    flows = {f['id']: f for f in data['flows']}
    cases = {c['id']: c for c in data['acceptance']}
    entities = {e['name']: {f['name'] for f in e['fields']} for e in data['data']['entities']}
    routes = {r['key']: r for r in page_routes}
    viewers = {(r['page'], role) for r in page_routes for role in r['roles']}
    ids = set()
    for item in data.get('interactions', []):
        prefix = f"$.interactions[{item['id']}]"
        if item['id'] in ids:
            errors.append(f"{prefix}: 重复 id")
        ids.add(item['id'])
        flow = flows.get(item['flow'])
        if not flow:
            errors.append(f"{prefix}: 未知流程 {item['flow']}")
        entity = item.get('entity', (flow or {}).get('entity'))
        if entity and entity not in entities:
            errors.append(f'{prefix}: 未知实体 {entity}')
        for field in item.get('fields', []):
            if field not in entities.get(entity, set()):
                errors.append(f'{prefix}: 未匹配实体字段 {field}')
        if item['presentation'] == 'page' and 'page' not in item:
            errors.append(f'{prefix}: 独立页面需要 page')
        for key in ('page', 'return_to'):
            if key not in item:
                continue
            if item[key] not in pages:
                errors.append(f'{prefix}.{key}: 未知页面 {item[key]}')
            elif flow and routes and (item[key], flow['actor']) not in viewers:
                errors.append(f'{prefix}.{key}: 操作者无法访问页面 {item[key]}')
        for case_id in item['cases']:
            case = cases.get(case_id)
            if not case:
                errors.append(f'{prefix}: 未知场景 {case_id}')
            elif case['flow'] != item['flow']:
                errors.append(f'{prefix}: 场景 {case_id} 不属于流程 {item["flow"]}')
            elif 'walkthrough' not in case:
                errors.append(f'{prefix}: 场景 {case_id} 缺少真实业务走查 walkthrough')

    for case in data['acceptance']:
        walk = case.get('walkthrough')
        if walk is None:
            continue
        prefix = f"$.acceptance[{case['id']}].walkthrough"
        if 'start' in walk:
            row = routes.get(walk['start'])
            if not row:
                errors.append(f"{prefix}: 未知地址 {walk['start']}")
            elif case['flow'] in flows and flows[case['flow']]['actor'] not in row['roles']:
                errors.append(f'{prefix}: 操作者无法访问起始地址')
        steps = walk['steps']
        controls = [i for i, s in enumerate(steps) if s['action'] in CONTROL_ACTIONS]
        if not controls:
            errors.append(f'{prefix}: 至少需要一次真实业务操作')
        elif not any(s['action'] == 'assert' for s in steps[controls[-1] + 1:]):
            errors.append(f'{prefix}: 最后一次操作后需要业务断言')
        total_wait = 0
        for index, step in enumerate(steps):
            at = f'{prefix}.steps[{index}]'
            action = step['action']
            extra = step.keys() - STEP_ARGUMENTS[action] - {'action'}
            if extra:
                errors.append(f"{at}: {action} 不支持参数 {', '.join(sorted(extra))}")
            if action in CONTROL_ACTIONS and 'selector' not in step:
                errors.append(f'{at}: {action} 需要 selector')
            if action in ('fill', 'select') and 'value' not in step:
                errors.append(f'{at}: {action} 需要 value')
            if action == 'check' and 'checked' not in step:
                errors.append(f'{at}: check 需要 checked')
            if action == 'assert':
                if not ASSERTIONS.intersection(step):
                    errors.append(f'{at}: 缺少可观察的业务断言')
                if ASSERTIONS.intersection(step) - {'hash'} and 'selector' not in step:
                    errors.append(f'{at}: DOM 断言需要 selector')
                if 'selector' in step and not (ASSERTIONS.intersection(step) - {'hash'}):
                    errors.append(f'{at}: selector 需要对应的 DOM 断言')
                if 'hash' in step and step['hash'] not in routes:
                    errors.append(f'{at}: 未知地址 {step["hash"]}')
                if step.get('count', 0) < 0:
                    errors.append(f'{at}: count 不能为负数')
            if action == 'wait':
                delay = step.get('ms', -1)
                if not 0 <= delay <= 5000:
                    errors.append(f'{at}: 等待 ms 应在 0 到 5000 之间')
                total_wait += max(0, delay)
        if total_wait > 15000:
            errors.append(f'{prefix}: 单个场景的显式等待总计不能超过 15000 ms')

    journey_ids = set()
    entity_names = {entity['name'] for entity in data['data']['entities']}
    for journey in data.get('journeys', []):
        prefix = f"$.journeys[{journey['id']}]"
        if journey['id'] in journey_ids:
            errors.append(f'{prefix}: 重复 id {journey["id"]}')
        journey_ids.add(journey['id'])
        for entity in journey.get('entities', []):
            if entity not in entity_names:
                errors.append(f'{prefix}: 未知数据实体 {entity}')
        seen_cases = set()
        for case_id in journey['cases']:
            if case_id in seen_cases:
                errors.append(f'{prefix}: 重复场景 {case_id}')
            seen_cases.add(case_id)
            case = cases.get(case_id)
            if not case:
                errors.append(f'{prefix}: 未知场景 {case_id}')
                continue
            if 'walkthrough' not in case:
                errors.append(f'{prefix}: 场景 {case_id} 缺少真实业务走查 walkthrough')
                continue
            flow = flows.get(case['flow'])
            if not flow:
                continue
            if 'start' not in case['walkthrough']:
                candidates = [row for row in page_routes
                              if row['page'] == flow['page'] and flow['actor'] in row['roles']]
                if len(candidates) != 1:
                    errors.append(f'{prefix}: 场景 {case_id} 需要 walkthrough.start 指定唯一对象地址')
    return errors


def operation_details(item: dict) -> list[str]:
    lines = [f"- 流程 `{item['flow']}`，操作 `{item['kind']}`，呈现 `{item['presentation']}`",
             f"- 选择依据 {item['reason']}", f"- 目标对象 {item['target']}"]
    if item.get('entity'):
        lines.append('- 数据实体 ' + item['entity'])
    if item.get('fields'):
        lines.append('- 表单字段 ' + '、'.join(item['fields']))
    for key, label in [('page', '操作页面'), ('return_to', '完成后返回'), ('submit', '提交'),
                       ('success', '成功反馈'), ('failure', '失败处理'), ('cancel', '取消与离开'),
                       ('effect', '数据影响')]:
        if key in item:
            lines.append(f'- {label} {item[key]}')
    return [*lines, '- 真实业务场景 ' + '、'.join(item['cases'])]


def markdown(data: dict) -> list[str]:
    lines = []
    journeys = data.get('journeys', [])
    if journeys:
        roles = {role['id']: role['name'] for role in data['roles']}
        entity_labels = {entity['name']: entity['label'] for entity in data['data']['entities']}
        flows = {flow['id']: flow for flow in data['flows']}
        cases = {case['id']: case for case in data['acceptance']}
        lines += ['', '## 业务旅程', '',
                  '按顺序连续执行真实业务场景。跨角色时保留原型模拟数据，验证对象能交接到下一位操作者。', '']
        for journey in journeys:
            actors = [flows[cases[case_id]['flow']]['actor'] for case_id in journey['cases']]
            handoffs = [roles[actor] for index, actor in enumerate(actors)
                        if index == 0 or actor != actors[index - 1]]
            lines += [f"### {journey['name']} · `{journey['id']}`", '',
                      f"- 目标 {journey['goal']}"]
            if journey.get('entities'):
                lines.append('- 关联对象 ' + '、'.join(entity_labels[key] for key in journey['entities']))
            lines.append('- 角色交接 ' + ' → '.join(handoffs))
            for index, case_id in enumerate(journey['cases'], 1):
                case = cases[case_id]
                actor = flows[case['flow']]['actor']
                lines.append(f"{index}. {roles[actor]} · `{case_id}` · {case['given']} → {case['when']} → {case['then']}")
            lines.append('')
    if data.get('interactions'):
        lines += ['', '## 操作交互', '']
        for item in data['interactions']:
            lines += [f"### {item['label']} · `{item['id']}`", '', *operation_details(item), '']
    walks = [c for c in data['acceptance'] if 'walkthrough' in c]
    if walks:
        lines += ['', '### 真实业务走查', '', '下列步骤操作实际业务控件，场景演示按钮单独报告。', '']
        for case in walks:
            walk = case['walkthrough']
            lines += [f"#### {case['id']}", '', '- 起始地址 ' + walk.get('start', '流程当前页面')]
            for step in walk['steps']:
                details = ', '.join(f'{k}={v!r}' for k, v in step.items() if k != 'action')
                lines.append(f"- `{step['action']}` {details}".rstrip())
            lines.append('')
    return lines
