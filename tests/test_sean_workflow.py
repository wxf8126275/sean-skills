"""整项目审核、跨进程恢复和增量变更。"""
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from test_sean_project import sample_blueprint
from web_fixture import BROWSER

import sean_project

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'


class WorkflowCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / '新 工程'

    def invoke(self, script, *args, expected=0, stdin=None):
        command = [sys.executable, str(SCRIPTS / script), '--project-root', str(self.root), *args]
        p = subprocess.run(command, capture_output=True, text=True, input=stdin, timeout=60)
        out = p.stdout + p.stderr
        self.assertEqual(p.returncode, expected, out[-1000:])
        self.assertNotIn('Traceback', out)
        return out

    def build(self, *args, **kwargs):
        return self.invoke('sean_build.py', *args, **kwargs)

    def project(self, *args, **kwargs):
        return self.invoke('sean_project.py', *args, **kwargs)

    def flow(self):
        return sean_project.load_project(self.root)['workflow']

    def pending(self, stage):
        flow = self.flow()
        review = flow['reviews'][-1]
        self.assertEqual(review['stage'], stage)
        self.assertEqual(review['status'], 'pending')
        return review['version']

    def approve(self, stage, *args, version=None, expected=0):
        version = version or self.pending(stage)
        return self.project('approve', stage, '--version', version, '--by', '需求方', *args, expected=expected)

    def start(self, mode='--collab', example='todo'):
        self.build('--example', example, mode, '--scaffold-only')
        self.approve('plan')
        self.build('--resume', '--scaffold-only')

    def scaffold(self, mode='--collab'):
        self.start(mode)
        self.approve('prototype')
        self.build('--resume', '--scaffold-only')
        if mode == '--strict':
            self.approve('technical')
            self.build('--resume', '--scaffold-only')
        self.assertTrue((self.root / 'app/server.py').is_file())

    def test_new_blueprint_waits_at_plan_and_resume_cannot_skip_it(self):
        out = self.build('--blueprint', '-', stdin=json.dumps(sample_blueprint()))
        version = self.pending('plan')
        self.assertIn(version, out)
        self.assertIn('blueprint.md', out)
        self.assertIn(version, self.build('--resume'))
        self.assertIn(version, self.project('status'))
        self.assertEqual(len(self.flow()['reviews']), 1)
        self.build('--resume', '--auto', expected=1)
        self.invoke('sean_scaffold.py', '--force', expected=1)
        self.assertIn('plan', self.project('verify', expected=1))
        self.assertIn('plan', self.project('deliver', expected=1))
        self.approve('prototype', version=version, expected=1)
        self.assertFalse((self.root / 'app').exists())
        self.assertFalse((self.root / 'prototype').exists())
        self.assertEqual(self.pending('plan'), version)

    def test_only_reviewed_version_can_be_approved(self):
        self.build('--example', 'todo', '--collab')
        version = self.pending('plan')
        path = self.root / 'docs/project/blueprint.json'
        data = sean_project.load_blueprint(self.root)
        data['summary'] += ' 支持键盘操作。'
        path.write_text(json.dumps(data), encoding='utf-8')
        self.approve('plan', version=version, expected=1)
        self.build('--resume')
        self.assertNotEqual(version, self.pending('plan'))
        self.assertIn(data['summary'], path.with_suffix('.md').read_text(encoding='utf-8'))
        self.approve('plan', version=version, expected=1)
        self.approve('plan')
        self.assertEqual(self.flow()['reviews'][-1]['by'], '需求方')
        self.assertFalse((self.root / 'app').exists())

    def test_prototype_includes_pages_and_is_bound_to_all_assets(self):
        self.start(example='pet-booking')
        version = self.pending('prototype')
        folder = self.root / 'prototype/pet-booking'
        page = folder / 'index.html'
        body = page.read_text(encoding='utf-8')
        for word in ('预约登记', '门店处理', '宠物昵称', 'addEventListener'):
            self.assertIn(word, body)
        self.assertFalse((self.root / 'app').exists())
        (folder / 'theme.css').write_text('body {color: teal}')
        self.approve('prototype', version=version, expected=1)
        self.project('review')
        self.approve('prototype')
        self.build('--resume', '--scaffold-only')
        self.assertIn('A3', (self.root / 'docs/project/implementation.md').read_text(encoding='utf-8'))
        (folder / 'theme.css').write_text('body {color: blue}')
        self.assertIn('prototype', self.project('verify', expected=1))
        self.build('--resume')
        self.pending('prototype')
        self.assertIn('plan', self.flow()['approvals'])

    def test_reject_broken_prototype_and_preserve_customizations(self):
        self.start()
        page = self.root / 'prototype/todo/index.html'
        page.write_text('<a href="missing.html">继续</a>', encoding='utf-8')
        self.project('review', expected=1)
        self.build('--resume', expected=1)
        self.assertIn('missing.html', page.read_text(encoding='utf-8'))
        self.assertFalse((self.root / 'app').exists())

    def test_strict_technical_review_and_upstream_change(self):
        self.start('--strict', 'android-todo')
        self.approve('prototype')
        self.build('--resume')
        version = self.pending('technical')
        path = self.root / 'docs/project/implementation.md'
        self.assertIn('Acceptance.java', path.read_text(encoding='utf-8'))
        path.write_text(path.read_text(encoding='utf-8') + '\n补充设备测试。', encoding='utf-8')
        self.approve('technical', version=version, expected=1)
        self.project('review')
        self.approve('technical')
        self.build('--resume', '--scaffold-only')
        src = self.root / 'app/src/MainActivity.java'
        before = src.read_bytes()
        data = sean_project.load_blueprint(self.root)
        data['goals'].append('补充目标')
        self.assertFalse(sean_project.import_blueprint(self.root, data))
        self.build('--resume')
        self.pending('plan')
        self.assertFalse(self.flow()['approvals'])
        self.assertEqual(src.read_bytes(), before)

    def test_auto_does_not_wait_for_approval(self):
        self.build('--example', 'todo', '--auto', '--scaffold-only')
        self.assertTrue((self.root / 'app/server.py').exists())
        self.assertEqual(self.flow()['mode'], 'auto')
        self.assertFalse(self.flow()['approvals'])
        self.assertTrue((self.root / 'docs/project/implementation.md').exists())
        self.build('--resume', '--strict', expected=1)
        self.build('--example', 'todo', '--strict', '--auto', expected=2)

    @unittest.skipUnless(BROWSER, '需要 Chrome 或 Chromium')
    def test_strict_delivery_requires_review_of_current_verified_build(self):
        self.scaffold('--strict')
        self.build('--resume')
        version = self.pending('delivery')
        self.assertEqual(sean_project.load_project(self.root)['status'], 'VERIFIED')
        archive = self.root / 'docs/.sean/delivery.zip'
        self.assertFalse(archive.exists())
        self.assertIn('delivery', self.project('deliver', expected=1))
        self.assertIn(version, self.build('--resume'))
        source = self.root / 'app/server.py'
        source.write_bytes(source.read_bytes() + b'\n')
        self.approve('delivery', version=version, expected=1)
        self.build('--resume')
        self.assertNotEqual(version, self.pending('delivery'))
        self.approve('delivery')
        self.assertIn('DELIVERED', self.build('--resume'))
        with zipfile.ZipFile(archive) as bundle:
            self.assertFalse(any('.sean/' in item for item in bundle.namelist()))
        self.project('verify')
        self.project('deliver', expected=1)

    def test_adjust_before_approval_is_feedback_and_records_history(self):
        self.build('--collab', '--example', 'todo')
        first = self.pending('plan')
        self.project('adjust', '突出离线使用')
        self.approve('plan', version=first, expected=1)
        self.assertFalse((self.root / 'app').exists())
        data = sean_project.load_blueprint(self.root)
        data['summary'] += ' 支持离线使用。'
        self.assertEqual(sean_project.import_blueprint(self.root, data), [])
        self.project('review')
        self.assertNotEqual(first, self.pending('plan'))
        out = self.project('history')
        self.assertIn(first, out)
        self.assertIn('突出离线使用', out)
        self.assertIn('S1', out)
        self.assertIn('blueprint.json', self.project('rollback', first))

    def test_build_feedback_revises_current_prototype_without_initializing_again(self):
        self.start(example='android-todo')
        version = self.pending('prototype')
        approved = self.flow()['approvals']
        page = self.root / 'prototype/android-todo/index.html'
        before = page.read_bytes()
        out = self.build('把按钮放在底部', '--change', 'adjust', '--impact', '只改原型布局')
        self.assertIn('S1', out)
        item = self.flow()['changes'][-1]
        self.assertEqual((item['kind'], item['stage'], item['impact']), ('adjust', 'prototype', '只改原型布局'))
        self.assertEqual(approved, self.flow()['approvals'])
        self.assertEqual(page.read_bytes(), before)
        self.approve('prototype', version=version, expected=1)
        page.write_bytes(before + b'<!-- adjusted -->')
        self.project('review')
        self.assertNotEqual(version, self.pending('prototype'))
        self.assertFalse((self.root / 'app').exists())

    def test_build_queries_resume_and_ambiguous_requests_cannot_approve_or_record_edits(self):
        self.start()
        version = self.pending('prototype')
        state = sean_project.load_project(self.root)
        for args in ((), ('继续',), ('--resume',), ('目前做到哪了？',)):
            self.assertIn(version, self.build(*args))
        for text in ('原型通过', '能不能增加预算功能？', '回到上个版本', '做一个新的 Android APP'):
            self.build(text, expected=1)
        self.assertEqual(state, sean_project.load_project(self.root))
        self.assertFalse((self.root / 'docs/.sean/snapshots').exists())
        self.assertFalse((self.root / 'app').exists())

    def test_build_routes_existing_project_edits_to_earliest_affected_stage(self):
        self.scaffold('--strict')
        approved = self.flow()['approvals']
        self.build('记账操作太繁琐了，简化一下')
        self.assertEqual(self.flow()['changes'][-1]['kind'], 'adjust')
        self.assertEqual(self.flow()['approvals'], approved)
        self.build('整体界面改成简约风格')
        self.assertEqual(self.flow()['changes'][-1]['kind'], 'redesign')
        self.assertEqual(list(self.flow()['approvals']), ['plan'])
        self.build('增加预算管理功能')
        self.assertEqual(self.flow()['changes'][-1]['kind'], 'enhance')
        self.assertFalse(self.flow()['approvals'])
        self.build('把增加按钮放在底部', '--change', 'adjust')
        self.assertEqual(self.flow()['changes'][-1]['stage'], 'plan')
        self.assertEqual(self.flow()['mode'], 'strict')
        self.assertIn('plan', self.build('--resume', '--scaffold-only'))
        self.assertTrue((self.root / 'app/server.py').exists())

    def test_build_host_can_escalate_a_change_and_protect_the_existing_cases(self):
        self.scaffold()
        self.build('--change', 'adjust', '--major', '--impact', '涉及权限和持久化', '--', '改为多人协作')
        self.assertEqual(self.flow()['changes'][-1]['stage'], 'plan')
        self.assertFalse(self.flow()['approvals'])
        data = sean_project.load_blueprint(self.root)
        data['acceptance'].pop()
        self.assertFalse(sean_project.import_blueprint(self.root, data))
        self.assertIn('A3', self.build('--scaffold-only'))
        self.approve('plan', expected=1)

    def test_build_existing_rejects_mode_overrides_and_inconsistent_markers_before_writes(self):
        self.scaffold('--strict')
        state = sean_project.load_project(self.root)
        self.build('增加预算管理功能', '--auto', expected=1)
        self.build('--example', 'todo', expected=1)
        self.build('--blueprint', '-', stdin=json.dumps(sample_blueprint()), expected=1)
        marker = self.root / 'docs/project/workflow.json'
        marker.write_text('{"mode":"auto"}', encoding='utf-8')
        self.build('增加预算管理功能', expected=1)
        self.assertEqual(sean_project.load_project(self.root), state)
        self.assertFalse((self.root / 'docs/.sean/snapshots').exists())

    def test_build_edits_restored_sources_with_fresh_approvals_required(self):
        import shutil
        self.scaffold('--strict')
        src = self.root / 'app/server.py'
        src.write_bytes(b'custom source')
        shutil.rmtree(self.root / 'docs/.sean')
        self.build('修复登录错误', '--change', 'bug')
        self.assertEqual(src.read_bytes(), b'custom source')
        self.assertEqual(self.flow()['mode'], 'strict')
        self.assertEqual(self.flow()['approvals'], {})
        self.assertEqual(self.flow()['changes'][-1]['stage'], 'plan')
        self.assertIn('plan', self.build('--resume', '--scaffold-only'))

    def test_build_can_record_a_repair_before_an_invalid_prototype_is_fixed(self):
        self.start()
        page = self.root / 'prototype/todo/index.html'
        page.write_text('<a href="missing.html">返回</a>', encoding='utf-8')
        self.build('修复原型返回按钮', '--change', 'bug')
        self.assertEqual(self.flow()['changes'][-1]['stage'], 'prototype')
        self.assertIn('missing.html', page.read_text(encoding='utf-8'))
        self.assertTrue((self.root / 'docs/.sean/snapshots/S1.zip').is_file())

    def test_build_from_restored_partial_plan_records_feedback_without_assuming_approval(self):
        import shutil
        self.build('--example', 'todo', '--collab')
        shutil.rmtree(self.root / 'docs/.sean')
        self.build('补充离线使用范围', '--change', 'adjust', '--impact', '只改方案')
        self.assertFalse((self.root / 'app').exists())
        self.assertFalse(sean_project.load_project(self.root)['build']['prepared'])
        self.assertEqual(self.flow()['changes'][-1]['stage'], 'plan')
        self.assertFalse(self.flow()['approvals'])

    def test_build_refuses_to_restore_a_partial_plan_with_project_files(self):
        import shutil
        self.build('--example', 'todo', '--collab')
        shutil.rmtree(self.root / 'docs/.sean')
        (self.root / 'app').mkdir()
        source = self.root / 'app/server.py'
        source.write_text('custom source', encoding='utf-8')
        self.build('补充离线使用范围', '--change', 'adjust', '--impact', '只改方案', expected=1)
        self.assertEqual(source.read_text(encoding='utf-8'), 'custom source')
        self.assertFalse((self.root / 'docs/.sean').exists())

    def test_build_status_without_local_state_only_reads_available_documents(self):
        import shutil
        self.scaffold()
        shutil.rmtree(self.root / 'docs/.sean')
        out = self.build('查看进度')
        self.assertIn('blueprint.md', out)
        self.assertFalse((self.root / 'docs/.sean').exists())

    def test_adjust_preserves_confirmations_but_enhance_and_redesign_reopen_reviews(self):
        self.scaffold()
        approvals = self.flow()['approvals']
        output = self.project('adjust', '增大字号', '--impact', '仅修改 CSS')
        self.assertIn('S1', output)
        self.assertEqual(self.flow()['approvals'], approvals)
        self.assertIn('仅修改 CSS', self.project('status'))
        self.project('redesign', '调整首页布局')
        self.assertEqual(list(self.flow()['approvals']), ['plan'])
        page = self.root / 'prototype/todo/index.html'
        page.write_bytes(page.read_bytes() + b'<!-- new -->')
        self.project('review')
        self.approve('prototype')
        self.project('enhance', '添加提醒')
        self.assertFalse(self.flow()['approvals'])
        self.assertIn('plan', self.project('verify', expected=1))
        self.assertTrue((self.root / 'app/server.py').is_file())

    def test_case_removal_is_visible_and_needs_explicit_scope_confirmation(self):
        self.scaffold()
        self.project('adjust', '调整范围')
        data = sean_project.load_blueprint(self.root)
        data['acceptance'].pop()
        data['acceptance'][0]['then'] = '改为其他规则'
        self.assertFalse(sean_project.import_blueprint(self.root, data))
        output = self.build('--resume', '--scaffold-only')
        self.assertIn('A1', output)
        self.assertIn('A3', output)
        self.approve('plan', expected=1)
        self.approve('plan', '--allow-case', 'A1', expected=1)
        self.approve('plan', '--allow-case', 'A1', '--allow-case', 'A3')
        self.build('--resume', '--scaffold-only')
        self.pending('prototype')
        self.assertNotIn('A3', (self.root / 'docs/project/blueprint.md').read_text(encoding='utf-8'))

    def test_default_natural_language_and_scaffold_only_preserve_review(self):
        self.build('做一个待办清单网站', '--scaffold-only')
        self.pending('plan')
        self.assertFalse((self.root / 'app').exists())
        self.assertFalse(self.flow()['approvals'])
        self.build('修正保存失败提示')
        self.build('--resume', '--scaffold-only')
        self.pending('plan')

    def test_rollback_requires_preview_and_preserves_data_and_extra_files(self):
        self.scaffold()
        code = self.root / 'app/server.py'
        before = code.read_bytes()
        db = self.root / 'data/app.db'
        db.parent.mkdir()
        db.write_bytes(b'initial')
        secret = self.root / 'app/private.p12'
        secret.write_bytes(b'not project source')
        self.project('adjust', '修改错误提示')
        backup = self.root / 'docs/.sean/snapshots/S1.zip'
        with zipfile.ZipFile(backup) as bundle:
            self.assertIn('app/server.py', bundle.namelist())
            self.assertNotIn('app/private.p12', bundle.namelist())
            self.assertNotIn('data/app.db', bundle.namelist())
        code.write_bytes(b'new implementation')
        db.write_bytes(b'new records')
        extra = self.root / 'app/new.py'
        extra.write_bytes(b'new file')
        preview = self.project('rollback', 'S1')
        self.assertIn('app/server.py', preview)
        self.assertIn('app/new.py', preview)
        self.assertEqual(code.read_bytes(), b'new implementation')
        token = preview.split('--current ')[1].split()[0]
        code.write_bytes(b'later edits')
        self.project('rollback', 'S1', '--execute', '--current', token, expected=1)
        self.assertEqual(code.read_bytes(), b'later edits')
        token = self.project('rollback', 'S1').split('--current ')[1].split()[0]
        self.project('rollback', 'S1', '--execute', '--current', token)
        self.assertEqual(code.read_bytes(), before)
        self.assertEqual(db.read_bytes(), b'new records')
        self.assertEqual(extra.read_bytes(), b'new file')
        self.assertIsNone(sean_project.load_project(self.root)['verification'])
        self.assertIn('S2', self.project('history'))
        with zipfile.ZipFile(backup.with_name('S2.zip')) as bundle:
            self.assertEqual(bundle.read('app/server.py'), b'later edits')

    def test_snapshot_and_rollback_reject_links_and_corruption(self):
        self.scaffold()
        outside = self.root.parent / 'outside'
        outside.mkdir()
        link = self.root / 'docs/.sean/snapshots'
        link.symlink_to(outside, target_is_directory=True)
        self.project('snapshot', expected=1)
        self.assertFalse(list(outside.iterdir()))
        link.unlink()
        self.project('snapshot')
        target = self.root / 'app/server.py'
        target.unlink()
        target.symlink_to(outside / 'code.py')
        self.project('rollback', 'S1', expected=1)
        self.assertFalse(list(outside.iterdir()))
        target.unlink()
        (link / 'S1.zip').write_bytes(b'bad')
        self.project('rollback', 'S1', expected=1)
        self.project('rollback', '../S1', expected=1)

    @unittest.skipUnless(BROWSER, '需要 Chrome 或 Chromium')
    def test_build_after_delivery_records_bug_then_revalidates_edited_source(self):
        self.scaffold()
        self.assertIn('DELIVERED', self.build('--resume'))
        state = sean_project.load_project(self.root)
        self.assertIn('DELIVERED', self.build('查看进度'))
        self.assertEqual(sean_project.load_project(self.root), state)
        src = self.root / 'app/static/app.js'
        before = src.read_bytes()
        request = '删除记录后统计数据没有更新'
        self.assertIn('S1', self.build(request))
        change = self.flow()['changes'][-1]
        self.assertEqual((change['kind'], change['request'], change['status']), ('bug', request, 'open'))
        self.assertEqual(self.flow()['approvals'], state['workflow']['approvals'])
        self.assertNotIn('package', sean_project.load_project(self.root))
        self.assertIsNone(sean_project.load_project(self.root)['verification'])
        self.assertEqual(src.read_bytes(), before)
        with zipfile.ZipFile(self.root / 'docs/.sean/snapshots/S1.zip') as saved:
            self.assertEqual(saved.read('app/static/app.js'), before)
        self.assertIn('尚未修改', self.build('--resume', expected=1))
        src.write_bytes(before + b'\n// updated\n')
        self.assertIn('DELIVERED', self.build('--resume'))
        self.assertEqual(self.flow()['changes'][-1]['status'], 'completed')

    @unittest.skipUnless(BROWSER, '需要 Chrome 或 Chromium')
    def test_real_incremental_change_invalidates_package_and_requires_fresh_tests(self):
        self.scaffold()
        self.build('--resume')
        self.project('bug', '界面反馈调整')
        state = sean_project.load_project(self.root)
        self.assertIsNone(state['verification'])
        self.assertNotIn('package', state)
        self.project('deliver', expected=1)
        code = self.root / 'app/static/app.js'
        content = code.read_bytes()
        code.write_bytes(b'throw new Error("oops")')
        self.build('--resume', expected=1)
        self.assertEqual(self.flow()['phase'], 'BLOCKED')
        code.write_bytes(content + b'\n')
        self.assertIn('DELIVERED', self.build('--resume'))
        self.assertEqual(self.flow()['changes'][-1]['status'], 'completed')
        token = self.project('rollback', 'S1').split('--current ')[1].split()[0]
        self.project('rollback', 'S1', '--execute', '--current', token)
        self.assertEqual(code.read_bytes(), content)
        self.project('deliver', expected=1)
        self.assertIn('DELIVERED', self.build('--resume'))

    def test_one_task_list_for_review_execution_and_status(self):
        data = json.loads((SCRIPTS.parent / 'profiles/web-fullstack/examples/pet-booking/blueprint.json').read_text())
        data['flows'][1]['depends_on'] = ['missing']
        self.assertIn('missing', self.build('--blueprint', '-', stdin=json.dumps(data), expected=1))
        data['flows'][1]['depends_on'] = ['request']
        data['flows'][0]['depends_on'] = ['confirm']
        self.assertIn('循环', self.build('--blueprint', '-', stdin=json.dumps(data), expected=1))
        data['flows'][0]['depends_on'] = []
        data['flows'].reverse()
        self.build('--blueprint', '-', '--auto', '--scaffold-only', stdin=json.dumps(data))
        self.assertFalse((self.root / 'docs/.sean/state.json').exists())
        plan = (self.root / 'docs/project/implementation.md').read_text()
        self.assertLess(plan.index('`request`'), plan.index('`confirm`'))
        self.assertIn('依赖 request', plan)
        status = self.build('查看进度')
        self.assertIn('第 1 批', status)
        self.assertIn('request [A1 A3]', status)
        self.assertIn('confirm [A2]', status)

    def test_module_progress_cannot_replace_acceptance(self):
        self.start(example='pet-booking')
        self.project('progress', 'request', '--red', 'A1 missing', '--green', 'A1 passed', expected=1)
        self.approve('prototype')
        self.build('--resume', '--scaffold-only')
        self.project('progress', 'unknown', '--red', 'missing', '--green', 'passed', expected=1)
        self.project('progress', 'request', '--red', 'A1 missing', '--green', 'A1 passed')
        out = self.project('status')
        self.assertIn('request', out)
        self.assertIn('A1 passed', out)
        self.assertIn('confirm', out)
        self.project('deliver', expected=1)
        self.project('bug', '修复表单提示')
        self.assertIn('需复测', self.project('status'))
        self.assertIn('尚未修改', self.project('verify', expected=1))
        self.assertEqual(self.flow()['changes'][0]['status'], 'open')

    def test_restore_corrupt_blueprint_without_restoring_old_evidence(self):
        self.scaffold()
        self.project('snapshot')
        path = self.root / 'docs/project/blueprint.json'
        saved = path.read_bytes()
        path.write_bytes(b'{')
        token = self.project('rollback', 'S1').split('--current ')[1].split()[0]
        self.project('rollback', 'S1', '--execute', '--current', token)
        self.assertEqual(path.read_bytes(), saved)
        self.assertIsNone(sean_project.load_project(self.root)['verification'])

    @unittest.skipUnless(BROWSER, '需要 Chrome 或 Chromium')
    def test_checkout_and_archives_keep_mode_without_inheriting_approval(self):
        import shutil
        self.scaffold()
        self.assertIn('DELIVERED', self.build('--resume'))
        restored = self.root.parent / 'restored'
        with zipfile.ZipFile(self.root / 'docs/.sean/delivery.zip') as bundle:
            bundle.extractall(restored)
        shutil.rmtree(self.root / 'docs/.sean')
        for directory in (self.root, restored):
            self.root = directory
            self.build('--resume', '--scaffold-only')
            self.assertEqual(self.flow()['mode'], 'collab')
            self.assertFalse(self.flow()['approvals'])
            self.pending('plan')
            self.project('verify', expected=1)

    def test_damaged_or_inconsistent_mode_file_cannot_silently_switch_to_auto(self):
        self.scaffold('--strict')
        marker = self.root / 'docs/project/workflow.json'
        marker.write_text('{"mode":"auto"}', encoding='utf-8')
        self.build('--resume', '--scaffold-only', expected=1)
        self.project('verify', expected=1)
        self.assertEqual(self.flow()['mode'], 'strict')

    @unittest.skipUnless(BROWSER, '需要 Chrome 或 Chromium')
    def test_auto_protects_previously_delivered_cases(self):
        self.build('--example', 'todo', '--auto')
        self.project('enhance', '更新行为')
        data = sean_project.load_blueprint(self.root)
        data['acceptance'].pop()
        self.assertFalse(sean_project.import_blueprint(self.root, data))
        self.assertIn('A3', self.build('--resume'))
        self.approve('plan', expected=1)
        self.approve('plan', '--allow-case', 'A3')
        self.build('--resume', '--scaffold-only')
        self.assertEqual(self.flow()['phase'], 'IMPLEMENTING')

    @unittest.skipUnless(BROWSER, '需要 Chrome 或 Chromium')
    def test_prototype_clicks_work_offline(self):
        import shutil
        import os
        self.start(example='pet-booking')
        page = self.root / 'prototype/pet-booking/index.html'
        script = """<script>
        const ownerOnly = document.querySelector('#page-booking') && !document.querySelector('[data-page="page-desk"]');
        const detail = {role:'staff', entry:false};
        window.dispatchEvent(new CustomEvent('sean:role', {detail}));
        const second = document.querySelector('#page-desk');
        second.querySelector('input').value = 'Cookie';
        second.querySelector('[data-result]').click();
        if (ownerOnly && detail.applied && !document.querySelector('[data-role], #page-booking') && second.getClientRects().length &&
            document.querySelector('output').textContent.includes('已确认') &&
            document.querySelector('output').textContent.includes('Cookie')) {
            document.body.dataset.result = 'ok';
        }
        </script>"""
        source = page.read_text(encoding='utf-8')
        page.write_text(source.replace('</html>', script + '</html>'), encoding='utf-8')
        browser = os.getenv('SEAN_BROWSER') or next(shutil.which(name) for name in
            ('google-chrome', 'chromium', 'chromium-browser', 'chrome', 'msedge',
             '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome') if shutil.which(name))
        args = [browser, '--headless', '--disable-gpu', '--disable-background-networking',
                '--user-data-dir=' + str(self.root.parent / 'browser-profile'), '--dump-dom', page.as_uri()]
        result = subprocess.run(args, capture_output=True, text=True, timeout=25)
        self.assertEqual(result.returncode, 0, result.stderr[-400:])
        self.assertIn('<body data-result="ok">', result.stdout)

    def test_private_state_is_ignored_before_first_review(self):
        self.build('--example', 'todo', '--collab')
        self.assertIn('docs/.sean/', (self.root / '.gitignore').read_text())
        self.assertFalse((self.root / 'app').exists())

    def test_failed_snapshot_does_not_change_workflow(self):
        self.build('--example', 'todo', '--scaffold-only')
        before = self.flow()
        link = self.root / 'docs/.sean/snapshots'
        link.symlink_to(self.root.parent, target_is_directory=True)
        self.project('adjust', '改变按钮', expected=1)
        self.assertTrue((self.root / 'docs/project/workflow.json').exists())
        self.assertEqual(self.flow(), before)
        self.build('--resume', '--scaffold-only')

    def test_revised_plan_shows_old_and_new_behavior_and_keeps_versions(self):
        self.scaffold()
        current = sean_project.load_blueprint(self.root)
        old = current['acceptance'][0]['then']
        current['acceptance'][0]['then'] = '新事项放在列表顶部'
        self.project('adjust', '新增项目置顶', '--major')
        self.assertEqual(sean_project.import_blueprint(self.root, current), [])
        output = self.project('review')
        self.assertIn(old, output)
        self.assertIn('新事项放在列表顶部', output)
        self.assertIn('新事项放在列表顶部', self.project('status'))
        self.approve('plan', '--allow-case', 'A1')
        self.assertIn(old, self.project('history', '--version', self.flow()['reviews'][0]['version']))

    def test_rollback_tracks_declared_asset_after_it_is_removed_from_blueprint(self):
        self.scaffold()
        current = sean_project.load_blueprint(self.root)
        rel = 'app/static/catalog.json'
        path = self.root / rel
        path.write_bytes(b'[1]')
        current['delivery']['artifacts'].append(rel)
        self.assertEqual(sean_project.import_blueprint(self.root, current), [])
        self.project('snapshot')
        current['delivery']['artifacts'].pop()
        self.assertEqual(sean_project.import_blueprint(self.root, current), [])
        path.write_bytes(b'[2]')
        token = self.project('rollback', 'S1').split('--current ')[1].split()[0]
        path.write_bytes(b'[3]')
        self.project('rollback', 'S1', '--execute', '--current', token, expected=1)
        self.assertEqual(path.read_bytes(), b'[3]')
        token = self.project('rollback', 'S1').split('--current ')[1].split()[0]
        self.project('rollback', 'S1', '--execute', '--current', token)
        self.assertEqual(path.read_bytes(), b'[1]')
        self.assertIn(rel, self.project('rollback', 'S2'))
