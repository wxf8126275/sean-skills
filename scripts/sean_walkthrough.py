"""在临时浏览器中按蓝图走查原型。仅在生成或重新提审时调用，不参与业务验收。"""
from __future__ import annotations

import json
import hashlib
import mimetypes
import os
import shutil
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import sean_navigation as navigation

WIDTHS = [1440, 1024, 390, 320]
CHECK = Path(__file__).resolve().with_name('sean_walkthrough.js')
ENGINE_VERSION = '6.4'


def engine_fingerprint() -> str:
    """检查逻辑升级后，旧的通过缓存需要重新执行。"""
    parts = [ENGINE_VERSION.encode(), Path(__file__).read_bytes(), CHECK.read_bytes(),
             Path(navigation.__file__).read_bytes()]
    return hashlib.sha256(b'\0'.join(parts)).hexdigest()


def check(blueprint: dict, base: Path, files: list[Path]) -> dict:
    candidates = [os.environ['SEAN_BROWSER']] if os.getenv('SEAN_BROWSER') else [
        'google-chrome', 'chromium', 'chromium-browser', 'chrome', 'msedge',
        '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome']
    browser = next((shutil.which(name) for name in candidates if shutil.which(name)), None)
    if not browser:
        message = '未找到 Chrome 或 Chromium，请设置 SEAN_BROWSER 后用 --resume 重试'
        if len(blueprint['pages']) == 1 and not any('walkthrough' in c for c in blueprint['acceptance']):
            return {'status': 'skipped', 'reason': message}
        raise ValueError('原型走查未完成，' + message)
    model = {key: blueprint[key] for key in ('roles', 'pages', 'flows', 'acceptance')}
    model['journeys'] = blueprint.get('journeys', [])
    model.update(routes=navigation.routes(blueprint), widths=WIDTHS, interactions=blueprint.get('interactions', []))
    script = 'const model = ' + json.dumps(model, ensure_ascii=False) + ';\n' + CHECK.read_text(encoding='utf-8')
    # 只提供已检查的原型文件，不映射工作区或本机状态。浏览器使用全新配置。
    resources = {'/preview/' + path.relative_to(base).as_posix():
                 (mimetypes.guess_type(path.name)[0] or 'application/octet-stream', path.read_bytes())
                 for path in files}
    resources['/'] = ('text/html', b'<!doctype html><meta charset=utf-8><script defer src="/check.js"></script>')
    resources['/check.js'] = ('text/javascript', script.encode())
    finished = threading.Event()
    result = {}

    class Handler(BaseHTTPRequestHandler):
        def handle(self):
            try:
                super().handle()
            except ConnectionError:
                pass  # 刷新、切换视口或关闭浏览器时会取消未完成的加载。

        def do_GET(self):
            resource = resources.get(unquote(urlsplit(self.path).path))
            if not resource:
                self.send_error(404)
                return
            mime, content = resource
            self.send_response(200)
            self.send_header('Content-Type', mime + '; charset=utf-8')
            self.send_header('Content-Security-Policy', "default-src 'self' 'unsafe-inline' data:; "
                             "object-src 'none'; connect-src 'self'; form-action 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(content)

        def do_POST(self):
            if self.path != '/result':
                self.send_error(404)
                return
            result.update(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
            self.send_response(204)
            self.end_headers()
            finished.set()

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server, tempfile.TemporaryDirectory() as tmp:
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        command = [browser, '--headless', '--no-first-run', '--disable-background-networking',
                   '--disable-dev-shm-usage', '--window-size=1600,1050', '--user-data-dir=' + tmp,
                   f'http://127.0.0.1:{server.server_port}/']
        with subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as process:
            thread.start()
            try:
                delay = sum(s.get('ms', 0) if s['action'] == 'wait' else 100 for c in blueprint['acceptance']
                            for s in c.get('walkthrough', {}).get('steps', []))
                timeout = 40 + delay * len(WIDTHS) / 1000
                for _ in range(int(timeout * 10)):
                    if finished.wait(.1):
                        break
                    if process.poll() is not None:
                        raise ValueError('原型走查浏览器启动失败，请检查 SEAN_BROWSER')
            finally:
                process.terminate()
                try:
                    process.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                server.shutdown()
                thread.join()
    flows = {flow['id']: flow for flow in blueprint['flows']}
    cases = {case['id']: case for case in blueprint['acceptance']}
    role_names = {role['id']: role['name'] for role in blueprint['roles']}
    journeys = []
    for journey in blueprint.get('journeys', []):
        actors = [flows[cases[case_id]['flow']]['actor'] for case_id in journey['cases']]
        journeys.append({
            'id': journey['id'],
            'name': journey['name'],
            'entities': journey.get('entities', []),
            'cases': journey['cases'],
            'roles': list(dict.fromkeys(actors)),
            'handoffs': [f'{role_names[before]} → {role_names[after]}'
                         for before, after in zip(actors, actors[1:]) if before != after],
        })
    expected = {'widths': WIDTHS, 'roles': [r['id'] for r in blueprint['roles']],
                'cases': [c['id'] for c in blueprint['acceptance']],
                'behavior_cases': [c['id'] for c in blueprint['acceptance'] if 'walkthrough' in c],
                'demo_cases': [c['id'] for c in blueprint['acceptance'] if 'walkthrough' not in c],
                'journeys': journeys}
    if result != expected:
        raise ValueError('原型走查失败，' + result.get('error', '浏览器超时或缺少场景，请核对原型入口和交互'))
    return {'status': 'pass', **expected, 'routes': len(model['routes']), 'engine': engine_fingerprint()}
