"""操作设计和真实原型操作拥有独立、可复查的证据。"""
import copy
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_sean_navigation import booking
from web_fixture import BROWSER

import sean_planning as planning
import sean_project as project
import sean_walkthrough as walkthrough
import sean_workflow as workflow
import sean_navigation as navigation


def interactive_booking():
    data = booking()
    data['acceptance'][0]['walkthrough'] = {
        'start': '#booking',
        'steps': [
            dict(action='click', selector='#new-booking'),
            dict(action='fill', selector='#pet', value='真实预约'),
            dict(action='click', selector='#save-pet'),
            dict(action='assert', selector='#pets li', count=1, text='真实预约'),
            dict(action='reload'),
            dict(action='assert', selector='#pets li', count=1, text='真实预约'),
        ],
    }
    data['interactions'] = [dict(
        id='create-booking', flow='create-booking', kind='create', presentation='modal', label='新建预约',
        reason='少量字段，完成后继续查看预约列表', target='当前用户的新预约', fields=['pet_name'],
        submit='保存预约', success='列表显示新预约', failure='保留输入并显示字段错误',
        cancel='未修改时直接关闭，已修改时确认放弃', effect='成功后新增一条预约，取消不写入',
        return_to='booking', cases=['A1'])]
    return data


def booking_handoff():
    data = interactive_booking()
    data['acceptance'] = data['acceptance'][:1]
    data['flows'].append(dict(
        id='review-booking', name='接手并查看预约', actor='admin', page='admin',
        steps=['打开待处理预约', '确认用户提交的预约'],
        acceptance='管理员能看到并处理用户刚提交的预约'))
    data['acceptance'].append(dict(
        id='A2', flow='review-booking', given='用户已提交预约', when='管理员打开待处理预约',
        then='管理员看到同一条预约', walkthrough={
            'start': '#admin',
            'steps': [dict(action='click', selector='#load-bookings'),
                      dict(action='assert', selector='#inbox li', count=1, text='真实预约')],
        }))
    data['journeys'] = [dict(
        id='booking-handoff', name='用户提交后由管理员接手',
        goal='验证用户创建的预约能在管理员视角出现', entities=['booking'], cases=['A1', 'A2'])]
    return data


# 独立的实际业务控件。演示按钮保持原样，不能替它完成真实操作。
BUSINESS = '''<script>
(() => {
  function attach() {
    const panel = document.querySelector('[data-route="#booking"]');
    if (!panel || panel.querySelector('#business')) return;
    const box = document.createElement('div'); box.id = 'business';
    box.innerHTML = '<button id="new-booking">新建</button><dialog aria-label="新建预约"><label>宠物<input id="pet"></label><button id="save-pet">保存预约</button></dialog><ul id="pets"></ul>';
    panel.prepend(box);
    const rows = () => JSON.parse(localStorage.getItem('real-pets') || '[]');
    const show = () => {
      box.querySelector('#pets').replaceChildren(...rows().map(name => {
        const li = document.createElement('li'); li.textContent = name; return li;
      }));
    };
    const dialog = box.querySelector('dialog');
    box.querySelector('#new-booking').onclick = () => dialog.showModal();
    box.querySelector('#save-pet').onclick = () => {
      const input = box.querySelector('input');
      dialog.close();
      localStorage.setItem('real-pets', JSON.stringify([...rows(), input.value])); show();
    };
    show();
  }
  new MutationObserver(attach).observe(document.querySelector('main'), {childList:true, subtree:true});
  attach();
})();
</script>'''


ADMIN_BUSINESS = '''<script>
(() => {
  function attach() {
    const panel = document.querySelector('[data-route="#admin"]');
    if (!panel || panel.querySelector('#business-admin')) return;
    const box = document.createElement('section'); box.id = 'business-admin';
    box.innerHTML = '<button id="load-bookings">查看待处理预约</button><ul id="inbox"></ul>';
    panel.prepend(box);
    box.querySelector('#load-bookings').onclick = () => {
      const rows = JSON.parse(localStorage.getItem('real-pets') || '[]');
      box.querySelector('#inbox').replaceChildren(...rows.map(name => {
        const li = document.createElement('li'); li.textContent = name; return li;
      }));
    };
  }
  new MutationObserver(attach).observe(document.querySelector('main'), {childList:true, subtree:true});
  attach();
})();
</script>'''


class InteractionCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = interactive_booking()
        self.path = self.root / planning.prototype_dir(self.data) / 'index.html'

    def test_contract_validates_and_plan_explains_operation_lifecycle(self):
        self.assertEqual(project.validate_blueprint(self.root, self.data), [])
        text = project.render_markdown(self.data)
        for phrase in ('操作交互', '新建预约', 'modal', '少量字段', '已修改时确认放弃',
                       '取消不写入', '真实业务走查', '#pet', 'reload'):
            self.assertIn(phrase, text)

    def test_journey_contract_validates_and_plan_shows_role_handoff(self):
        data = booking_handoff()
        self.assertEqual(project.validate_blueprint(self.root, data), [])
        text = project.render_markdown(data)
        for phrase in ('业务旅程', '用户提交后由管理员接手', '关联对象 预约', 'A1', 'A2', '宠物主人 → 管理员'):
            self.assertIn(phrase, text)
        technical = planning.technical_plan(data)
        self.assertIn('连续业务回归旅程', technical)
        self.assertIn('管理员 · `A2`', technical)

    def test_journeys_reject_unknown_duplicate_and_demo_only_cases(self):
        changes = [
            (lambda d: d['journeys'][0].update(entities=['missing']), '未知数据实体 missing'),
            (lambda d: d['journeys'][0].update(cases=['A1', 'A99']), '未知场景 A99'),
            (lambda d: d['journeys'][0].update(cases=['A1']), 'cases'),
            (lambda d: d['journeys'][0].update(cases=['A1', 'A1']), '重复场景 A1'),
            (lambda d: d['acceptance'][1].pop('walkthrough'), '缺少真实业务走查'),
            (lambda d: d['journeys'].append(copy.deepcopy(d['journeys'][0])), '重复 id booking-handoff'),
        ]
        for mutate, expected in changes:
            with self.subTest(expected=expected):
                data = booking_handoff()
                mutate(data)
                self.assertIn(expected, '\n'.join(project.validate_blueprint(self.root, data)))

    def test_bad_operation_references_are_rejected(self):
        for change, message in [
            ({'flow': 'missing'}, '未知流程'), ({'fields': ['missing']}, '未匹配实体字段'),
            ({'return_to': 'missing'}, '未知页面'), ({'page': 'missing'}, '未知页面'),
            ({'cases': ['A99']}, '未知场景'), ({'presentation': 'page'}, 'page'),
            ({'entity': 'missing'}, '未知实体'),
        ]:
            with self.subTest(change=change):
                data = copy.deepcopy(self.data)
                data['interactions'][0].update(change)
                self.assertIn(message, '\n'.join(project.validate_blueprint(self.root, data)))
        data = copy.deepcopy(self.data)
        data['interactions'] *= 2
        self.assertIn('重复 id', '\n'.join(project.validate_blueprint(self.root, data)))
        del self.data['acceptance'][0]['walkthrough']
        self.assertIn('真实业务走查', '\n'.join(project.validate_blueprint(self.root, self.data)))

    def test_walkthrough_requires_actions_assertions_and_valid_routes(self):
        for walk, message in [
            ({'start': '#missing', 'steps': self.data['acceptance'][0]['walkthrough']['steps']}, '未知地址'),
            ({'steps': [dict(action='click', selector='#save-pet')]}, '断言'),
            ({'steps': [dict(action='assert', selector='#pets', count=1)]}, '业务操作'),
            ({'steps': [dict(action='assert', selector='#pets', count=0),
                        dict(action='click', selector='#new-booking')]}, '操作后'),
            ({'steps': [dict(action='fill', selector='#pet'), dict(action='assert', selector='#pets', count=1)]}, 'value'),
            ({'steps': [dict(action='wait', ms=90000)]}, '等待'),
            ({'steps': [dict(action='assert', selector='#pets')]}, '断言'),
        ]:
            with self.subTest(walk=walk):
                data = copy.deepcopy(self.data)
                data['acceptance'][0]['walkthrough'] = walk
                self.assertIn(message, '\n'.join(project.validate_blueprint(self.root, data)))

    def test_single_page_business_walkthrough_requires_a_browser(self):
        data = copy.deepcopy(self.data)
        data['pages'] = [dict(id='booking', name='预约页', purpose='查看预约', roles=['user', 'admin'])]
        self.path.parent.mkdir(parents=True)
        self.path.write_text(planning.prototype(data) + BUSINESS, encoding='utf-8')
        with patch.dict(os.environ, {'SEAN_BROWSER': 'missing-browser'}):
            with self.assertRaisesRegex(ValueError, 'SEAN_BROWSER'):
                walkthrough.check(data, self.path.parent, [self.path])

    def test_legacy_business_walkthrough_uses_the_same_review_gate(self):
        data = copy.deepcopy(self.data)
        for page in data['pages']:
            for key in ('kind', 'parent', 'param', 'action', 'samples', 'links'):
                page.pop(key, None)
        self.assertEqual(project.import_blueprint(self.root, data), [])
        state = project.load_project(self.root)
        state['workflow'] = workflow.new('collab')
        workflow.write_mode(self.root, 'collab')
        project.save_project(self.root, state)
        entry = workflow.review(self.root)
        workflow.approve(self.root, 'plan', entry['version'], 'test')
        with patch.object(walkthrough, 'check', side_effect=ValueError('业务控件未实现')) as run:
            with self.assertRaisesRegex(ValueError, '业务控件未实现'):
                workflow.review(self.root)
            run.assert_called_once()
        with patch.object(walkthrough, 'check', return_value=dict(status='pass', behavior_cases=['A1'])):
            entry = workflow.review(self.root)
            self.assertEqual(entry['walkthrough']['behavior_cases'], ['A1'])
        with patch.object(walkthrough, 'engine_fingerprint', return_value='upgraded'):
            with self.assertRaisesRegex(ValueError, '走查已过期'):
                workflow.approve(self.root, 'prototype', entry['version'], 'test')

    def test_case_revision_shows_changed_behavior_assertion(self):
        before = copy.deepcopy(self.data['acceptance'][0])
        self.data['acceptance'][0]['walkthrough']['steps'][-1]['text'] = '更新后的预约'
        entry = dict(stage='plan', version='test', artifact='plan', changed_cases=['A1'],
                     previous=[before], blueprint=self.data)
        self.assertIn('更新后的预约', workflow.describe(entry))

    def test_technical_plan_includes_interaction_choice_and_return_destination(self):
        text = planning.technical_plan(self.data)
        for expected in ('新建预约', 'modal', '列表显示新预约', '已修改时确认放弃', '返回 booking'):
            self.assertIn(expected, text)

    def test_invalid_step_arguments_are_not_ignored(self):
        for index, key, value in [(1, 'text', '不应被忽略'), (0, 'value', '值'), (4, 'selector', '#pet')]:
            with self.subTest(key=key):
                data = copy.deepcopy(self.data)
                data['acceptance'][0]['walkthrough']['steps'][index][key] = value
                self.assertIn(key, '\n'.join(project.validate_blueprint(self.root, data)))

    def test_interaction_must_have_an_accessible_object(self):
        for page in self.data['pages'][3:]:
            page['roles'] = ['admin', 'user']
        for sample in self.data['pages'][4]['samples']:
            sample['roles'] = ['admin']
        self.data['pages'][0].pop('links')
        self.data['interactions'][0]['return_to'] = 'order'
        self.assertIn('return_to', '\n'.join(project.validate_blueprint(self.root, self.data)))

    def test_object_samples_keep_their_role_scope_in_child_routes(self):
        self.data['pages'][4]['samples'][1]['roles'] = ['user']
        rows = navigation.routes(self.data)
        self.assertEqual(next(r for r in rows if r['key'] == '#order?storeId=2&orderId=41')['roles'], ['user'])
        self.data['pages'][4]['samples'][1]['roles'] = ['missing']
        self.assertIn('角色', '\n'.join(project.validate_blueprint(self.root, self.data)))

    def test_inaccessible_child_objects_are_reported_without_crashing(self):
        # 门店只对 user 可见，订单层只允许 admin，没有父对象可进入下一层。
        self.data['pages'][3]['roles'] = ['user', 'admin']
        self.data['pages'][4]['roles'] = ['user', 'admin']
        for row in self.data['pages'][4]['samples']:
            row['roles'] = ['user']
        self.data['pages'][5]['roles'] = ['admin']
        self.data['pages'][6]['roles'] = ['admin']
        self.data['pages'][7]['roles'] = ['admin']
        self.data['pages'][8]['roles'] = ['admin']
        self.assertIn('父对象', '\n'.join(project.validate_blueprint(self.root, self.data)))

    def test_cache_includes_checker_version(self):
        report = dict(status='pass', widths=[1440, 1024, 390, 320], roles=['user', 'admin'],
                      cases=['A1', 'A2'], behavior_cases=['A1'], demo_cases=['A2'], routes=9, engine='one')
        self.path.parent.mkdir(parents=True)
        self.path.write_text(planning.prototype(self.data), encoding='utf-8')
        flow = {}
        with patch.object(walkthrough, 'check', return_value=report) as run:
            with patch.object(walkthrough, 'engine_fingerprint', return_value='one', create=True):
                workflow.check_prototype(self.root, flow, self.data, prepare=True)
                workflow.check_prototype(self.root, flow, self.data, prepare=True)
                self.assertEqual(run.call_count, 1)
            with patch.object(walkthrough, 'engine_fingerprint', return_value='two', create=True):
                workflow.check_prototype(self.root, flow, self.data, prepare=True)
                self.assertEqual(run.call_count, 2)

    @unittest.skipUnless(BROWSER, '需要 Chrome 或 Chromium')
    def test_real_controls_are_exercised_and_isolated_from_demo_evidence(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text(planning.prototype(self.data) + BUSINESS, encoding='utf-8')
        report = walkthrough.check(self.data, self.path.parent, [self.path])
        self.assertEqual(report['behavior_cases'], ['A1'])
        self.assertEqual(report['demo_cases'], ['A2'])
        self.assertTrue(report['engine'])
        text = workflow.describe(dict(stage='prototype', version='test', artifact='prototype', walkthrough=report))
        self.assertIn('1 个真实业务场景', text)
        self.assertIn('1 个演示场景', text)

    @unittest.skipUnless(BROWSER, '需要 Chrome 或 Chromium')
    def test_cross_role_journey_keeps_created_data_between_business_cases(self):
        data = booking_handoff()
        self.path.parent.mkdir(parents=True)
        self.path.write_text(planning.prototype(data) + BUSINESS + ADMIN_BUSINESS, encoding='utf-8')
        report = walkthrough.check(data, self.path.parent, [self.path])
        self.assertEqual(report['journeys'], [dict(
            id='booking-handoff', name='用户提交后由管理员接手', entities=['booking'], cases=['A1', 'A2'],
            roles=['user', 'admin'], handoffs=['宠物主人 → 管理员'])])
        self.assertEqual(report['behavior_cases'], ['A1', 'A2'])
        self.assertEqual(report['demo_cases'], [])
        description = workflow.describe(dict(stage='prototype', version='test', artifact='prototype', walkthrough=report))
        self.assertIn('1 条连续业务旅程', description)
        self.assertIn('宠物主人 → 管理员', description)

    @unittest.skipUnless(BROWSER, '需要 Chrome 或 Chromium')
    def test_demo_button_cannot_satisfy_real_walkthrough(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text(planning.prototype(self.data), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'A1.*#new-booking'):
            walkthrough.check(self.data, self.path.parent, [self.path])

    @unittest.skipUnless(BROWSER, '需要 Chrome 或 Chromium')
    def test_inline_form_cannot_pass_a_modal_contract(self):
        self.path.parent.mkdir(parents=True)
        inline = (BUSINESS.replace('<dialog ', '<div id="inline" ').replace('</dialog>', '</div>')
                  .replace('dialog.showModal()', 'null').replace('dialog.close();', ''))
        self.path.write_text(planning.prototype(self.data) + inline, encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'create-booking.*modal'):
            walkthrough.check(self.data, self.path.parent, [self.path])

    @unittest.skipUnless(BROWSER, '需要 Chrome 或 Chromium')
    def test_drawer_has_to_be_on_the_agreed_page(self):
        self.path.parent.mkdir(parents=True)
        item = self.data['interactions'][0]
        item.update(presentation='drawer', page='booking')
        self.path.write_text(planning.prototype(self.data) + BUSINESS.replace('<dialog ', '<dialog data-drawer '),
                             encoding='utf-8')
        self.assertEqual(walkthrough.check(self.data, self.path.parent, [self.path])['status'], 'pass')
        item['page'] = 'stores'
        with self.assertRaisesRegex(ValueError, 'create-booking.*drawer'):
            walkthrough.check(self.data, self.path.parent, [self.path])

    @unittest.skipUnless(BROWSER, '需要 Chrome 或 Chromium')
    def test_demo_fields_are_excluded_from_business_operations(self):
        self.path.parent.mkdir(parents=True)
        self.data['interactions'] = []
        self.data['acceptance'][0]['walkthrough']['steps'] = [
            dict(action='fill', selector='input[name=pet_name]', value='假证据'),
            dict(action='assert', selector='input[name=pet_name]', value='假证据')]
        self.path.write_text(planning.prototype(self.data), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'A1.*pet_name'):
            walkthrough.check(self.data, self.path.parent, [self.path])

    @unittest.skipUnless(BROWSER, '需要 Chrome 或 Chromium')
    def test_legacy_page_layout_executes_behavior_checks(self):
        data = copy.deepcopy(self.data)
        data['pages'] = [dict(id='booking', name='预约页', purpose='查看预约', roles=['user', 'admin']),
                         dict(id='history', name='历史页', purpose='查看记录', roles=['user', 'admin'])]
        self.path.parent.mkdir(parents=True)
        self.path.write_text(planning.prototype(data) + BUSINESS, encoding='utf-8')
        self.assertEqual(walkthrough.check(data, self.path.parent, [self.path])['behavior_cases'], ['A1'])

    @unittest.skipUnless(BROWSER, '需要 Chrome 或 Chromium')
    def test_tab_reveals_real_object_link(self):
        data = booking()
        data['pages'][4]['samples'][1]['reveal'] = '#north-tab'
        self.path.parent.mkdir(parents=True)
        js = """<script>
        new MutationObserver(() => {
          const panel = document.querySelector('[data-route="#stores"]');
          if (!panel || panel.querySelector('#north-tab')) return;
          const link = panel.querySelector('a[href="#store?storeId=2"]');
          link.style.display = 'none';
          const tab = document.createElement('button');
          tab.id = 'north-tab'; tab.textContent = '北区';
          tab.onclick = () => link.style.display = '';
          panel.prepend(tab);
        }).observe(document.querySelector('main'), {childList:true, subtree:true});
        </script>"""
        self.assertEqual(project.validate_blueprint(self.root, data), [])
        self.path.write_text(planning.prototype(data) + js, encoding='utf-8')
        self.assertEqual(walkthrough.check(data, self.path.parent, [self.path])['status'], 'pass')

    @unittest.skipUnless(BROWSER, '需要 Chrome 或 Chromium')
    def test_assertions_detect_broken_save_and_ambiguous_controls(self):
        self.path.parent.mkdir(parents=True)
        for script, message in [
            (BUSINESS.replace("localStorage.setItem('real-pets', JSON.stringify([...rows(), input.value])); show();", 'show();'), 'A1'),
            (BUSINESS.replace('<input id="pet">', '<input id="pet"><input id="pet">'), '唯一'),
        ]:
            with self.subTest(message=message):
                self.path.write_text(planning.prototype(self.data) + script, encoding='utf-8')
                with self.assertRaisesRegex(ValueError, message):
                    walkthrough.check(self.data, self.path.parent, [self.path])


if __name__ == '__main__':
    unittest.main()
