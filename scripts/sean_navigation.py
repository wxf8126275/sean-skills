"""页面层级独立于开发依赖。按样例展开有效地址，避免跨对象拼接或默选第一条。"""
from __future__ import annotations

import graphlib
from urllib.parse import urlencode

KINDS = {'entry': '独立入口', 'main': '主导航', 'sub': '二级入口', 'detail': '详情', 'step': '流程页', 'modal': '弹窗'}


def structured(data: dict) -> bool:
    return any(page.keys() & {'kind', 'parent', 'param', 'action', 'samples', 'links'} for page in data['pages'])


def _route(page, params, parent=None, sample=None, parent_roles=None):
    return {'page': page['id'], 'key': '#' + page['id'] + ('?' + urlencode(params) if params else ''),
            'params': params, 'parent': parent, 'label': (sample or {}).get('label', page['name']),
            'summary': (sample or {}).get('summary', ''), 'links': [],
            'reveal': (sample or {}).get('reveal'),
            'roles': [r for r in page['roles'] if r in (parent_roles or page['roles'])
                      and r in (sample or {}).get('roles', page['roles'])]}


def routes(data: dict) -> list[dict]:
    """编译方案和原型共用的地址表。旧版不推断业务父级，按已有角色分开入口。"""
    if not structured(data):
        return [_route(page, {}) for page in data['pages']]
    pages = {page['id']: page for page in data['pages']}
    tree = graphlib.TopologicalSorter()
    for key, page in pages.items():
        kind, parent = page.get('kind'), page.get('parent')
        if not kind:
            raise ValueError(f'{key} 缺少 kind，请标明所有页面的层级')
        if kind in ('main', 'entry'):
            if parent or 'param' in page:
                raise ValueError(f'{key} 顶层入口不能有 parent 或对象参数')
            tree.add(key)
        else:
            if not parent:
                raise ValueError(f'{key} 缺少 parent，无法从上级进入')
            if parent not in pages:
                raise ValueError(f'{key} 未知父页面 {parent}')
            if not set(page['roles']) <= set(pages[parent]['roles']):
                raise ValueError(f'{key} 的角色无法从父页面 {parent} 进入')
            tree.add(key, parent)
        if ('param' in page) != ('samples' in page):
            raise ValueError(f'{key} 的 param 和 samples 须同时提供')
    for role in data['roles']:
        if not any(role['id'] in page['roles'] and 'parent' not in page for page in pages.values()):
            raise ValueError(f"角色 {role['id']} 没有可用入口")
    try:
        order = list(tree.static_order())
    except graphlib.CycleError as exc:
        raise ValueError('页面层级存在循环 ' + ' → '.join(exc.args[1])) from exc

    by_page = {}
    for key in order:
        page = pages[key]
        if 'parent' not in page:
            by_page[key] = [_route(page, {})]
            continue
        parents = by_page[page['parent']]
        if not parents:
            raise ValueError(f'{key} 没有可访问的父对象')
        param = page.get('param')
        if not param:
            by_page[key] = [_route(page, row['params'], row['key'], parent_roles=row['roles'])
                            for row in parents if set(page['roles']).intersection(row['roles'])]
            if not by_page[key]:
                raise ValueError(f'{key} 没有可从父对象进入的角色')
            continue
        if param in parents[0]['params']:
            raise ValueError(f'{key} 重复参数 {param}')
        rows = by_page[key] = []
        for sample in page['samples']:
            match = next((row for row in parents if row['params'] == sample.get('context', {})), None)
            if not match:
                raise ValueError(f"{key} 样例 {sample['id']} 的 context 未匹配父级对象")
            sample_roles = set(sample.get('roles', page['roles']))
            if not sample_roles <= set(page['roles']):
                raise ValueError(f"{key} 样例 {sample['id']} 包含未知或越权角色")
            if not sample_roles.intersection(match['roles']):
                raise ValueError(f"{key} 样例 {sample['id']} 没有可从父对象进入的角色")
            params = {**match['params'], param: sample['id']}
            if any(row['params'] == params for row in rows):
                raise ValueError(f'{key} 重复样例 {params}')
            rows.append(_route(page, params, match['key'], sample, match['roles']))

    for key, page in pages.items():
        for link in page.get('links', []):
            target = link['to']
            if target not in pages:
                raise ValueError(f'{key} 快捷入口指向未知页面 {target}')
            if not set(page['roles']).intersection(pages[target]['roles']):
                raise ValueError(f'{key} → {target} 没有可访问的共同角色')
            match = next((row for row in by_page[target] if row['params'] == link.get('params', {})), None)
            if not match:
                raise ValueError(f'{key} → {target} 的 params 缺失或未匹配目标对象')
            for row in by_page[key]:
                if row['key'] == match['key'] or match['parent'] == row['key'] or any(
                        item['key'] == match['key'] for item in row['links']):
                    raise ValueError(f'{key} → {target} 请勿重复当前页或已有入口')
                row['links'].append({'key': match['key'], 'label': link['label']})
    return [row for key in pages for row in by_page[key]]


def markdown(data: dict) -> list[str]:
    if not structured(data):
        return []
    pages = {p['id']: p for p in data['pages']}
    roles = {r['id']: r['name'] for r in data['roles']}
    lines = ['', '## 页面层级与返回路径', '', '主导航按角色展示。子页面继承上级对象，浏览器后退回到实际来源。', '']

    def branch(parent=None, depth=0):
        for key, page in pages.items():
            if page.get('parent') != parent:
                continue
            indent = '    ' * depth
            label = page.get('action', page['name'])
            back = f" · 入口 {label} · 上级返回 {pages[parent]['name']}" if parent else ''
            viewers = '、'.join(roles[r] for r in page['roles'])
            lines.append(f"{indent}- **{page['name']}**（{KINDS[page['kind']]}）· {viewers}{back}")
            for sample in page.get('samples', []):
                params = {**sample.get('context', {}), page['param']: sample['id']}
                scope = ' · ' + '、'.join(roles[r] for r in sample['roles']) if 'roles' in sample else ''
                reveal = f" · 展开入口 `{sample['reveal']}`" if 'reveal' in sample else ''
                lines.append(f"{indent}    - {sample['label']} · `{urlencode(params)}`{scope}{reveal}")
            for link in page.get('links', []):
                dest = pages[link['to']]
                viewers = '、'.join(roles[r] for r in page['roles'] if r in dest['roles'])
                params = f" · `{urlencode(link['params'])}`" if link.get('params') else ''
                lines.append(f"{indent}    - 快捷入口 {link['label']} → {dest['name']}{params} · {viewers}"
                             f" · 后退返回来源 {page['name']}")
            branch(key, depth + 1)

    branch()
    return lines
