"""在临时浏览器中按蓝图走查原型。仅在生成或重新提审时调用，不参与业务验收。"""
from __future__ import annotations

import json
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

WIDTHS = [1440, 1024, 390]
CHECK = Path(__file__).resolve().with_name('sean_walkthrough.js')


def check(blueprint: dict, base: Path, files: list[Path]) -> dict:
    candidates = [os.environ['SEAN_BROWSER']] if os.getenv('SEAN_BROWSER') else [
        'google-chrome', 'chromium', 'chromium-browser', 'chrome', 'msedge',
        '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome']
    browser = next((shutil.which(name) for name in candidates if shutil.which(name)), None)
    if not browser:
        message = '未找到 Chrome 或 Chromium，请设置 SEAN_BROWSER 后用 --resume 重试'
        if len(blueprint['pages']) == 1:
            return {'status': 'skipped', 'reason': message}
        raise ValueError('原型走查未完成，' + message)
    model = {key: blueprint[key] for key in ('roles', 'pages', 'flows', 'acceptance')}
    model.update(routes=navigation.routes(blueprint), widths=WIDTHS)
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
                for _ in range(400):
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
    expected = {'widths': WIDTHS, 'roles': [r['id'] for r in blueprint['roles']],
                'cases': [c['id'] for c in blueprint['acceptance']]}
    if result != expected:
        raise ValueError('原型走查失败，' + result.get('error', '浏览器超时或缺少场景，请核对原型入口和交互'))
    return {'status': 'pass', **expected, 'routes': len(model['routes'])}
