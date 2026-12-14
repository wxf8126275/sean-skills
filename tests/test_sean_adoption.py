"""普通代码库接入、迭代与交付。所有命令都在隔离的实际工程中运行。"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from test_sean_project import sample_blueprint
import sean_verify

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'


class AdoptionCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / ' existing project '
        (self.root / 'src').mkdir(parents=True)
        (self.root / 'tests').mkdir()
        (self.root / '.git').mkdir()
        (self.root / 'README.md').write_text('原有说明')
        (self.root / 'AGENTS.md').write_text('保留原技术栈')
        (self.root / '.env').write_text('local only')
        self.source = self.root / 'src/prices.py'
        self.source.write_text('def total(values): return len(values)\n')
        self.test = self.root / 'tests/test_total.py'
        self.test.write_text('import unittest\nfrom src.prices import total\n'
                             'class PriceTest(unittest.TestCase):\n'
                             '    def test_sum(self): self.assertEqual(total([3, 4]), 7)\n')
        self.data = sample_blueprint()
        self.data.update(name='prices', title='合计', type='cli', profile='existing',
                         summary='按单价统计总额', goals=['计算合计'], data={'entities': []},
                         scope={'in': ['合计价格'], 'out': ['货币转换']},
                         roles=[{'id': 'user', 'name': '用户', 'description': '计算总价'}],
                         pages=[{'id': 'cli', 'name': '命令行', 'purpose': '计算总价', 'roles': ['user']}],
                         flows=[{'id': 'total', 'name': '合计', 'actor': 'user', 'page': 'cli',
                                 'steps': ['传入价格', '查看合计'], 'acceptance': '返回正确总额'}],
                         acceptance=[{'id': 'A1', 'flow': 'total', 'given': '两个价格 3 和 4',
                                      'when': '计算总价', 'then': '返回 7'}],
                         delivery={'start_command': 'python3 -m src.prices',
                                   'artifacts': ['src/prices.py', 'tests/test_total.py', 'README.md'],
                                   'checks': [{'cmd': ['python3', '-m', 'unittest', 'discover', '-s', 'tests'],
                                               'cases': ['A1'], 'success': 'Ran 1 test'}]})

    def command(self, *args, script='sean_build.py', expected=0, data=None, cwd=None):
        proc = subprocess.run([sys.executable, str(SCRIPTS / script), *args], cwd=cwd or self.root,
                              input=json.dumps(data) if data is not None else None,
                              capture_output=True, text=True, timeout=20)
        out = proc.stdout + proc.stderr
        # 失败的业务测试可以输出自己的 traceback，Sean 不能崩溃。
        self.assertNotRegex(out, r'File "[^"]*/scripts/sean_\w+\.py", line \d+')
        self.assertEqual(proc.returncode, expected, out[-800:])
        return out

    def project(self, *args, **kwargs):
        return self.command(*args, script='sean_project.py', **kwargs)

    def adopt(self, *args, **kwargs):
        return self.command('--adopt', '--blueprint', '-', *args, data=self.data, **kwargs)

    def state(self):
        return json.loads((self.root / 'docs/.sean/project.json').read_text())

    def approve(self, stage):
        entry = self.state()['workflow']['reviews'][-1]
        self.assertEqual((entry['stage'], entry['status']), (stage, 'pending'))
        self.project('approve', stage, '--version', entry['version'], '--by', '用户')

    def test_inspect_is_read_only_and_selects_repo_from_subdirectory(self):
        (self.root / 'package.json').write_text(json.dumps({'scripts': {'test': 'never run me', 'start': 'dev'}}))
        before = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        for args in [('--inspect',), (), ('分析并接管这个项目',), ('查看进度',)]:
            out = self.command(*args, cwd=self.root / 'src')
            for expected in ('Python', 'package.json', 'tests', 'src', 'npm test', 'npm start'):
                self.assertIn(expected, out)
            self.assertNotIn('never run me', out)
            self.assertNotIn('local only', out)
        self.assertEqual({p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}, before)
        self.assertFalse((self.root / 'docs').exists())
        new = self.root.parent / 'new'
        self.assertIn('new', self.command('--project-root', str(new), '--inspect'))
        self.assertFalse(new.exists())

    def test_first_request_and_snapshot_share_the_first_review(self):
        request = '修复总额计算错误'
        self.adopt('--change', 'bug', expected=1)
        self.assertFalse((self.root / 'docs').exists())
        out = self.adopt('--change', 'bug', '--impact', '合计 A1', '--', request)
        self.assertIn('等待确认 plan v1-', out)
        self.assertIn('S1', out)
        state = self.state()
        self.assertEqual(len(state['workflow']['reviews']), 1)
        self.assertEqual(state['workflow']['changes'][0]['request'], request)
        self.assertEqual(state['workflow']['changes'][0]['impact'], '合计 A1')
        self.assertIn('等待确认 plan v1-', self.command('继续'))
        with zipfile.ZipFile(self.root / 'docs/.sean/snapshots/S1.zip') as snapshot:
            self.assertEqual(snapshot.read('src/prices.py'), self.source.read_bytes())
        self.approve('plan')
        self.command('--resume', '--scaffold-only')
        self.assertIn('尚未修改', self.command('--resume', expected=1))
        self.source.write_text('def total(values): return sum(values)\n')
        self.assertIn('DELIVERED', self.command('--resume'))
        self.assertEqual(len(self.state()['workflow']['reviews']), 1)

    def test_adopt_review_run_deliver_and_rollback_actual_repo(self):
        self.assertIn('等待确认 plan', self.adopt('--scaffold-only'))
        self.assertIn('unittest', (self.root / 'docs/project/blueprint.md').read_text())
        self.assertFalse(self.state()['workflow']['approvals'])
        self.assertIn('plan', self.project('verify', expected=1))
        self.assertIn('plan', self.command('继续'))
        self.approve('plan')
        self.command('--resume', '--scaffold-only')
        self.assertFalse((self.root / 'prototype').exists())
        self.assertFalse((self.root / 'app').exists())
        self.assertFalse((self.root / 'docs/.sean/state.json').exists())
        plan = (self.root / 'docs/project/implementation.md').read_text()
        self.assertIn('unittest', plan)
        self.assertNotIn('MainActivity', plan)
        self.assertIn('total', self.command('查看进度'))
        self.command('--force', script='sean_scaffold.py', expected=1)
        self.assertIn('S1', self.command('修复总额计算错误'))
        with zipfile.ZipFile(self.root / 'docs/.sean/snapshots/S1.zip') as snapshot:
            self.assertIn('src/prices.py', snapshot.namelist())
            self.assertNotIn('.env', snapshot.namelist())
        self.assertIn('尚未修改', self.command('--resume', expected=1))
        self.test.write_text(self.test.read_text() + '\n')
        self.assertIn('2 != 7', self.command('--resume', expected=1))
        self.assertEqual(self.state()['status'], 'BLOCKED')
        self.source.write_text('def total(values): return sum(values)\n')
        self.project('progress', 'total', '--red', '2 != 7', '--green', '1 passed')
        result = self.command('--resume')
        self.assertIn('DELIVERED', result)
        self.assertNotIn('127.0.0.1', result)
        self.assertIn('completed', self.project('history'))
        with zipfile.ZipFile(self.root / 'docs/.sean/delivery.zip') as bundle:
            self.assertEqual(bundle.read('src/prices.py'), self.source.read_bytes())
            self.assertIn('tests/test_total.py', bundle.namelist())
            self.assertNotIn('.env', bundle.namelist())
            self.assertNotIn('AGENTS.md', bundle.namelist())
            self.assertIn('unittest', bundle.read('DELIVERY.md').decode())
            self.assertNotIn('SQLite', bundle.read('DELIVERY.md').decode())
            handoff = bundle.read('HANDOFF.md').decode()
            for text in ('合计', 'total', 'A1', 'src/prices.py', 'unittest', '货币转换', 'bug'):
                self.assertIn(text, handoff)
            self.assertNotIn('2 != 7', handoff)
            self.assertNotIn('local only', handoff)
        self.assertEqual((self.root / 'README.md').read_text(), '原有说明')
        self.assertEqual((self.root / 'AGENTS.md').read_text(), '保留原技术栈')
        preview = self.project('rollback', 'S1')
        self.assertIn('src/prices.py', preview)
        self.project('rollback', 'S1', '--execute', '--current', preview.split('--current ')[1].split()[0])
        self.assertIn('len(values)', self.source.read_text())
        self.assertIsNone(self.state()['verification'])

    def test_adopt_strict_rechecks_changed_commands_and_delivery(self):
        self.source.write_text('def total(values): return sum(values)\n')
        self.adopt('--strict')
        self.approve('plan')
        self.assertIn('technical', self.command('--resume'))
        self.approve('technical')
        self.assertIn('delivery', self.command('--resume'))
        self.assertFalse((self.root / 'docs/.sean/delivery.zip').exists())
        self.approve('delivery')
        self.assertIn('DELIVERED', self.command('--resume'))
        self.source.write_text('def total(values): return 0\n')
        self.project('deliver', expected=1)
        self.data['delivery']['checks'][0]['cmd'] = ['python3', '-m', 'unittest', 'discover']
        (self.root / 'docs/project/blueprint.json').write_text(json.dumps(self.data))
        self.assertIn('plan', self.project('verify', expected=1))
        self.assertIn('plan', self.command('--resume'))

    def test_verify_binds_the_exact_approved_check_even_if_blueprint_changes_during_setup(self):
        self.adopt('--auto')
        self.approve('plan')
        self.command('--scaffold-only')

        def change_after_review(*args):
            self.data['delivery']['checks'][0]['cmd'] = ['python3', '-m', 'unittest']
            (self.root / 'docs/project/blueprint.json').write_text(json.dumps(self.data))

        with patch.object(sean_verify.sean_iterations, 'require_updated', side_effect=change_after_review), \
                patch.object(sean_verify, 'run_step', return_value={'id': 'check-1', 'exit': 1, 'required': True}) as run:
            result = sean_verify.verify(self.root)
            run.assert_not_called()
            self.assertFalse(result['ok'])

    def test_delivery_requires_the_success_marker_in_recorded_output(self):
        self.source.write_text('def total(values): return sum(values)\n')
        self.adopt()
        self.approve('plan')
        self.command('--resume', '--scaffold-only')
        self.project('verify')
        state = self.state()
        state['verification']['steps'][0]['output_tail'] = 'Ran 0 tests'
        (self.root / 'docs/.sean/project.json').write_text(json.dumps(state))
        self.project('deliver', expected=1)
        self.assertFalse((self.root / 'docs/.sean/delivery.zip').exists())

    def test_scope_expansion_snapshots_newly_managed_files_before_development(self):
        self.source.write_text('def total(values): return sum(values)\n')
        new_module = self.root / 'src/messages.py'
        new_module.write_text('text = "old"\n')
        self.adopt('--auto')
        self.approve('plan')
        self.command('--resume', '--scaffold-only')
        self.command('增加合计说明')
        self.data['delivery']['artifacts'].append('src/messages.py')
        (self.root / 'docs/project/blueprint.json').write_text(json.dumps(self.data))
        self.command('--resume')
        self.approve('plan')
        self.command('--resume', '--scaffold-only')
        self.assertIn('尚未修改', self.command('--resume', expected=1))
        new_module.write_text('text = "new"\n')
        self.assertIn('DELIVERED', self.command('--resume'))
        with zipfile.ZipFile(self.root / 'docs/.sean/snapshots/S2.zip') as snapshot:
            self.assertIn(b'old', snapshot.read('src/messages.py'))

    def test_adopt_auto_cannot_execute_unreviewed_code_or_skip_restore(self):
        self.assertIn('等待确认 plan', self.adopt('--auto'))
        self.assertIsNone(self.state()['verification'])
        self.approve('plan')
        self.command('--resume', '--scaffold-only')
        shutil.rmtree(self.root / 'docs/.sean')
        self.assertIn('等待确认 plan', self.command('--resume'))
        self.assertTrue(self.state()['build']['adopted'])
        self.assertFalse(self.state()['workflow']['approvals'])
        self.assertFalse((self.root / 'app').exists())

    def test_adopt_ui_review_only_when_requested(self):
        self.data['type'] = 'web'
        self.adopt()
        self.approve('plan')
        self.command('重新设计首页')
        self.assertIn('等待确认 prototype', self.command('--resume'))
        self.approve('prototype')
        self.command('--scaffold-only')
        self.assertEqual(self.state()['workflow']['phase'], 'IMPLEMENTING')
        shutil.rmtree(self.root / 'docs/.sean')
        self.command('--resume')
        self.approve('plan')
        self.assertIn('等待确认 prototype', self.command('--resume'))

    def test_auto_rechecks_delivery_changes_but_not_editorial_changes(self):
        self.adopt('--auto')
        self.approve('plan')
        self.data['summary'] = '按价格表计算合计'
        path = self.root / 'docs/project/blueprint.json'
        path.write_text(json.dumps(self.data))
        self.assertNotIn('等待确认', self.command('--resume', '--scaffold-only'))
        self.data['delivery']['artifacts'].remove('README.md')
        path.write_text(json.dumps(self.data))
        self.assertIn('等待确认 plan', self.command('--resume'))
        self.approve('plan')
        self.data['delivery']['checks'][0]['success'] = 'OK'
        path.write_text(json.dumps(self.data))
        self.assertIn('等待确认 plan', self.command('--resume'))

    def test_manifest_only_edit_and_repeated_rollback(self):
        self.adopt()
        self.approve('plan')
        self.command('--scaffold-only')
        self.command('调整合计金额')
        path = self.root / 'docs/project/blueprint.json'
        self.data['delivery']['artifacts'].remove('src/prices.py')
        path.write_text(json.dumps(self.data))
        self.command('--resume')
        self.approve('plan')
        self.assertIn('尚未修改', self.command('--resume', expected=1))
        self.source.write_text('after = True\n')
        for name in ['S1', 'S2']:
            preview = self.project('rollback', name)
            self.project('rollback', name, '--execute', '--current', preview.split('--current ')[1].split()[0])
        self.assertIn('after = True', self.source.read_text())

    def test_adoption_rejects_directory_and_symlink_components(self):
        (self.root / 'link').symlink_to(self.root.parent, target_is_directory=True)
        (self.root / 'other.py').symlink_to(self.root / 'missing.py')
        (self.root / 'folder.js').mkdir()
        for path in ['link/other.py', 'other.py', 'folder.js', 'README.md/file.js']:
            self.data['delivery']['artifacts'] = [path]
            self.adopt(expected=1)
            self.assertFalse((self.root / 'docs').exists())

    def test_rejects_empty_duplicate_and_conflicting_adoption_before_writing(self):
        empty = self.root.parent / 'empty'
        empty.mkdir()
        self.adopt('--project-root', str(empty), expected=1)
        self.assertEqual(list(empty.iterdir()), [])
        self.command('--blueprint', '-', data=self.data, expected=1)
        marker = self.root / 'docs/project/workflow.json'
        marker.parent.mkdir(parents=True)
        marker.write_text('original')
        self.adopt(expected=1)
        self.assertEqual(marker.read_text(), 'original')
        self.assertFalse((self.root / 'docs/.sean').exists())
        marker.unlink()
        self.adopt()
        before = self.state()
        self.adopt('--strict', expected=1)
        self.assertEqual(self.state(), before)

    def test_invalid_artifact_or_missing_check_leaves_no_state(self):
        for path in ('../outside.py', '/tmp/elsewhere.py', 'src/', '.env', 'src/local.db',
                     'docs/.sean/project.json', 'src/secret.pem', 'DELIVERY.md', 'HANDOFF.md',
                     'production/config.json', 'credentials.json', 'local.properties', 'src/secrets.yml'):
            self.data['delivery']['artifacts'] = [path]
            self.adopt(expected=1)
            self.assertFalse((self.root / 'docs').exists())
        self.data['delivery']['artifacts'] = ['src/prices.py']
        for checks in ([], [{'cmd': ['true'], 'cases': ['A2'], 'success': 'pass'}]):
            self.data['delivery']['checks'] = checks
            self.adopt(expected=1)
            self.assertFalse((self.root / 'docs').exists())

    def test_zero_tests_do_not_create_delivery(self):
        self.data['delivery']['checks'][0]['cmd'] = ['python3', '-m', 'unittest', 'discover', '-s', 'src']
        self.data['delivery']['checks'][0]['success'] = 'OK'
        self.adopt()
        self.approve('plan')
        self.command('--resume', expected=1)
        self.assertEqual(self.state()['status'], 'BLOCKED')
        self.assertFalse((self.root / 'docs/.sean/delivery.zip').exists())

    @unittest.skipUnless(shutil.which('git'), '需要 Git')
    def test_adoption_keeps_local_snapshots_and_review_records_out_of_git(self):
        subprocess.run(['git', 'init', '--quiet'], cwd=self.root, check=True)
        self.adopt()
        self.command('修复总额计算错误')
        result = subprocess.run(['git', 'status', '--porcelain', '--untracked-files=all'],
                                cwd=self.root, capture_output=True, text=True, check=True)
        self.assertIn('docs/project/blueprint.json', result.stdout)
        self.assertNotIn('docs/.sean/', result.stdout)
        self.assertFalse((self.root / '.gitignore').exists())
