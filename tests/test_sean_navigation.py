"""项目原型按角色和对象走查，沿用原有审核流程。"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_sean_project import sample_blueprint
from web_fixture import BROWSER

import sean_planning as planning
import sean_project as project
import sean_workflow as workflow


def booking():
    data = sample_blueprint()
    home, admin = data['pages']
    home.update(kind='main', links=[dict(to='pay', label='支付松果的订单',
                                        params={'storeId': '2', 'orderId': '41'})])
    admin.update(kind='main')
    for key, name, kind, parent in [('login', '登录', 'entry', None), ('stores', '门店', 'main', None),
                                    ('store', '门店详情', 'detail', 'stores'), ('orders', '订单', 'sub', 'store'),
                                    ('order', '预约详情', 'detail', 'orders'), ('pay', '支付', 'step', 'order'),
                                    ('help', '费用说明', 'modal', 'pay')]:
        page = dict(id=key, name=name, kind=kind, roles=['user'], purpose='查看' + name)
        if parent:
            page.update(parent=parent, action='打开' + name)
        data['pages'].append(page)
    data['pages'][4].update(param='storeId', samples=[dict(id='1', label='南店'), dict(id='2', label='北店')])
    data['pages'][6].update(param='orderId', samples=[
        dict(id='40', label='豆包', context={'storeId': '1'}),
        dict(id='41', label='松果', context={'storeId': '2'}, summary='洗护 · 15:00')])
    data['flows'][0].update(entity='booking', example={'pet_name': '松果'})
    data['acceptance'][0].update(confirm='提交预约？')
    data['acceptance'].append(dict(id='A2', flow='create-booking', given='日期已过', when='预约昨天',
                                   then='需要重新选择日期', state='error'))
    return data


class NavigationCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = booking()
        self.path = self.root / planning.prototype_dir(self.data) / 'index.html'

    def test_plan_contains_actual_paths_and_shortcut_not_task_edges(self):
        self.assertEqual(project.validate_blueprint(self.root, self.data), [])
        text = project.render_markdown(self.data)
        for fragment in ['页面层级', '返回 门店详情', 'storeId', 'orderId', '支付松果的订单', '北店', '费用说明',
                         '返回来源 预约页']:
            self.assertIn(fragment, text)
        self.assertEqual(project.dependencies(self.data), {'create-booking': []})

    def test_invalid_graphs_rejected_before_review(self):
        for index, change, message in [
            (5, {'parent': 'missing'}, '未知父页面'), (5, {'parent': 'order'}, '循环'),
            (6, {'roles': ['admin']}, '父页面'), (3, {'kind': 'sub'}, 'parent'),
            (3, {'parent': 'booking'}, 'parent'), (6, {'param': 'storeId'}, '重复参数'),
            (4, {'samples': [dict(id='1', label='南店')] * 2}, '重复样例'),
            (6, {'samples': [dict(id='1', label='南店')]}, 'context'),
            (0, {'links': [dict(to='admin', label='越权')]}, '角色'),
            (0, {'links': [dict(to='pay', label='漏参')]}, 'params'),
            (0, {'links': [dict(to='pay', label='串店', params={'storeId': '1', 'orderId': '41'})]}, 'params'),
        ]:
            with self.subTest(change=change):
                data = booking()
                data['pages'][index].update(change)
                self.assertIn(message, '\n'.join(project.validate_blueprint(self.root, data)))
        del self.data['pages'][1]['kind']
        self.assertIn('kind', '\n'.join(project.validate_blueprint(self.root, self.data)))

    def test_preserve_legacy_artifact_and_markdown(self):
        data = sample_blueprint()
        self.assertEqual(project.validate_blueprint(self.root, data), [])
        self.assertNotIn('页面层级', project.render_markdown(data))
        self.path.parent.mkdir(parents=True)
        self.path.write_text('<button onclick="alert(1)">旧的已审稿</button>', encoding='utf-8')
        old = self.path.read_bytes()
        flow = {'drafts': {'prototype': project.file_checksum(self.path)}}
        planning.ensure_draft(self.root, flow, 'prototype', data)
        self.assertEqual(old, self.path.read_bytes())

    def test_no_raw_markup_from_blueprint(self):
        self.data['pages'][4]['samples'][0]['label'] = '</script><img src="unexpected">'
        self.data['title'] = '<svg onload="bad()">'
        html = planning.prototype(self.data)
        self.assertNotIn('<svg onload=', html)
        self.assertNotIn('<img src="unexpected">', html)
        self.assertIn('storeId', html)

    def test_static_resource_check_allows_script_templates_and_rejects_dead_links(self):
        self.path.parent.mkdir(parents=True)
        body = '''<button onclick="void(0)">开始</button><script>
          const template = `<a href="${routeHash('detail', {id:1})}">详情</a>`;
          </script>'''
        self.path.write_text(body, encoding='utf-8')
        self.assertEqual(planning.prototype_files(self.root, self.data), [self.path])
        outside = self.path.parent.parent / 'outside.html'
        outside.write_text('存在的越界文件', encoding='utf-8')
        for link in ('missing.html', '../outside.html'):
            with self.subTest(link=link):
                self.path.write_text(body + f'<a href="{link}">跳转</a>', encoding='utf-8')
                with self.assertRaisesRegex(ValueError, '死链或越界'):
                    planning.prototype_files(self.root, self.data)

    def test_legacy_new_draft_updates_until_customized(self):
        data = sample_blueprint()
        flow = {}
        planning.ensure_draft(self.root, flow, 'prototype', data)
        data['title'] = '门店新版预约'
        planning.ensure_draft(self.root, flow, 'prototype', data)
        self.assertIn(data['title'], self.path.read_text(encoding='utf-8'))
        self.path.write_text('定制稿', encoding='utf-8')
        planning.ensure_draft(self.root, flow, 'prototype', self.data)
        self.assertEqual('定制稿', self.path.read_text(encoding='utf-8'))

    def test_bad_form_binding_and_no_accessible_entry(self):
        self.data['flows'][0]['example'] = {'unknown': 'test'}
        self.data['roles'].append(dict(id='reader', name='访客', description='只读'))
        errors = '\n'.join(project.validate_blueprint(self.root, self.data))
        self.assertIn('未匹配实体字段', errors)
        self.assertIn('没有可用入口', errors)

    def start(self, mode='collab'):
        self.assertEqual([], project.import_blueprint(self.root, self.data))
        state = project.load_project(self.root)
        state['workflow'] = workflow.new(mode)
        workflow.write_mode(self.root, mode)
        project.save_project(self.root, state)
        if mode != 'auto':
            entry = workflow.review(self.root)
            workflow.approve(self.root, 'plan', entry['version'], 'test')

    @unittest.skipUnless(BROWSER, '需要 Chrome 或 Chromium')
    def test_real_browser_walks_routes_and_blocks_custom_regression(self):
        self.start()
        entry = workflow.review(self.root)
        self.assertEqual(entry['stage'], 'prototype')
        report = entry['walkthrough']
        self.assertEqual(report['widths'], [1440, 1024, 390, 320])
        self.assertEqual(report['roles'], ['user', 'admin'])
        self.assertIn('A2', report['cases'])
        self.assertIn('浏览器', workflow.describe(entry))
        with patch.dict(os.environ, {'SEAN_BROWSER': 'missing-browser'}):
            self.assertEqual(workflow.review(self.root), entry)
        original = self.path.read_text(encoding='utf-8')
        for script in ['<style>@media(max-width:330px){body{min-width:790px}}</style>',
                       '<style>@media(max-width:330px){#rail a{min-height:0!important;height:24px!important}}</style>',
                       '<style>@media(max-width:330px){[data-main] a:last-child{transform:translateY(6px)}}</style>',
                       '<style>#shell.standalone #rail{display:block!important}</style>',
                       '<header><a href="#login">登录</a></header>',
                       '<select data-role><option>模拟身份</option></select>',
                       '<script>document.addEventListener("click",e=>e.stopImmediatePropagation(),true)</script>',
                       '<script>document.addEventListener("click",e=>{if(e.target.textContent==="取消")e.stopImmediatePropagation()},true)</script>',
                       '<style>.back{display:none}</style>',
                       '<style>body::after{content:"";position:fixed;inset:0;z-index:1000}</style>',
                       '<script>if(location.hash==="#orders?storeId=2")location.hash="booking"</script>',
                       '<script>if(location.hash.includes("storeId=2")) location.hash="booking"</script>']:
            with self.subTest(script=script):
                self.path.write_text(original + script, encoding='utf-8')
                with self.assertRaisesRegex(ValueError, '原型走查'):
                    workflow.review(self.root)
                self.assertTrue(self.path.read_text(encoding='utf-8').endswith(script))
                with self.assertRaises(ValueError):
                    workflow.approve(self.root, 'prototype', entry['version'], 'test')

    def test_missing_browser_cannot_silently_pass_multi_page_review(self):
        self.start()
        with patch.dict(os.environ, {'SEAN_BROWSER': 'missing-browser'}):
            with self.assertRaisesRegex(ValueError, 'SEAN_BROWSER'):
                workflow.review(self.root)
        self.assertIsNone(workflow.pending(project.load_project(self.root)['workflow']))
        self.assertTrue(self.path.exists())
        state = project.load_project(self.root)['workflow']
        self.assertEqual(state.get('drafts', {}).get('prototype'), project.file_checksum(self.path))
        self.assertNotIn('prototype_check', state)

    @unittest.skipUnless(BROWSER, '需要 Chrome 或 Chromium')
    def test_single_role_can_leave_entry_without_a_simulation_hook(self):
        self.data['roles'].pop()
        self.data['pages'].pop(1)
        self.start()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        html = planning.prototype(self.data).replace('sean:role', 'no-hook')
        self.path.write_text(html, encoding='utf-8')
        self.assertEqual(workflow.review(self.root)['walkthrough']['status'], 'pass')

    @unittest.skipUnless(BROWSER, '需要 Chrome 或 Chromium')
    def test_legacy_role_switch_survives_without_a_new_event_listener(self):
        self.data = sample_blueprint()
        for page in self.data['pages']:
            page.update(kind='main')
        self.start()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        html = planning.prototype(self.data).replace('sean:role', 'old-event')
        self.path.write_text(html + '''<select data-role><option>user</option><option>admin</option></select>
            <script>document.querySelector('[data-role]').onchange = event =>
              window.dispatchEvent(new CustomEvent('old-event', {detail:{role:event.target.value}}));
            </script>''', encoding='utf-8')
        self.assertEqual(workflow.review(self.root)['walkthrough']['status'], 'pass')

    @unittest.skipUnless(BROWSER, '需要 Chrome 或 Chromium')
    def test_distinct_entries_and_mobile_navigation_without_role_control(self):
        self.data['pages'].append(dict(id='register', name='注册', purpose='创建账号',
                                       roles=['user'], kind='entry', links=[dict(to='login', label='已有账号')]))
        self.data['pages'][2]['links'] = [dict(to='register', label='新用户注册')]
        self.start()
        entry = workflow.review(self.root)
        self.assertEqual(entry['walkthrough']['status'], 'pass')
        original = self.path.read_text(encoding='utf-8')
        self.assertNotIn('data-role', original)
        self.assertNotIn('data-entry', original)
        self.path.write_text(original + '''<style>
          @media(max-width:400px) { #rail:not(.open) {display:none!important} }
          </style>''', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, '原型走查'):
            workflow.review(self.root)

    @unittest.skipUnless(BROWSER, '需要 Chrome 或 Chromium')
    def test_entry_only_role_starts_at_root_when_children_are_listed_first(self):
        self.data = sample_blueprint()
        self.data['pages'][0].update(kind='sub', parent='login')
        self.data['pages'][1].update(kind='main')
        self.data['pages'].append(dict(id='login', name='登录入口', purpose='进入预约服务',
                                       roles=['user'], kind='entry'))
        self.start()
        entry = workflow.review(self.root)
        self.assertEqual(entry['walkthrough']['status'], 'pass')

    def test_review_shows_changed_confirmation_and_feedback(self):
        self.data['acceptance'][0].update(action='预约', feedback='预约已提交')
        self.start()
        self.data['acceptance'][0].update(confirm='确认提交吗？', feedback='等待接单')
        self.assertFalse(project.import_blueprint(self.root, self.data))
        text = workflow.describe(workflow.review(self.root))
        self.assertIn('确认提交吗？', text)
        self.assertIn('等待接单', text)
        self.assertIn('预约已提交', text)

    @unittest.skipUnless(BROWSER, '需要 Chrome 或 Chromium')
    def test_auto_checks_custom_prototype_without_adding_approval(self):
        self.data['type'] = 'app'
        self.data['profile'] = 'android-java'
        example = project.PROFILES_DIR / 'android-java/examples/android-todo/blueprint.json'
        self.data['delivery'] = json.loads(example.read_text(encoding='utf-8'))['delivery']
        self.start('auto')
        self.assertIsNone(workflow.review(self.root))
        state = project.load_project(self.root)
        self.assertEqual(state['workflow']['reviews'], [])
        self.assertEqual(state['workflow']['prototype_check']['status'], 'pass')
        self.path.write_text('<button onclick="void(0)">断开的按钮</button>', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, '原型走查'):
            workflow.review(self.root)


if __name__ == '__main__':
    unittest.main()
