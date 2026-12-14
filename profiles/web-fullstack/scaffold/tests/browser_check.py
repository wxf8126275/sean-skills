"""Run business scenarios against a local test-only server and an isolated Chrome profile."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.server import App, make_handler


def check_browser(directory: Path, cases: list[str], browser: str) -> None:
    application = App(str(directory / "browser.db"), str(ROOT / "app/entities.json"))
    complete = threading.Event()
    result = {}

    class ScenarioHandler(make_handler(application)):
        def do_GET(self):
            resources = {"/__check": "runner.html", "/__cases.js": "acceptance.js"}
            if self.path not in resources:
                return super().do_GET()
            resource = resources[self.path]
            body = (ROOT / "tests" / resource).read_text(encoding="utf-8")
            if resource == "runner.html":
                body = body.replace("__CASE_IDS__", json.dumps(cases))
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8" if resource.endswith("html")
                             else "text/javascript; charset=utf-8")
            self.end_headers()
            self.wfile.write(body.encode())

        def do_POST(self):
            if self.path != "/__result":
                return super().do_POST()
            result.update(self._body())
            self._json(204, None)
            complete.set()

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), ScenarioHandler) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        command = [browser, "--headless", "--no-first-run", "--disable-background-networking",
                   "--disable-dev-shm-usage", "--window-size=1280,900",
                   f"--user-data-dir={directory / 'chrome'}", f"http://127.0.0.1:{server.server_port}/__check"]
        with tempfile.TemporaryFile() as log, subprocess.Popen(command, stdout=log, stderr=log) as process:
            try:
                for attempt in range(600):
                    if complete.wait(timeout=0.1):
                        break
                    if process.poll() is not None:
                        log.seek(max(0, log.tell() - 800))
                        raise SystemExit("浏览器启动失败 " + log.read().decode(errors="replace"))
                if result.get("passed") != cases or result.get("error"):
                    raise SystemExit("tests/acceptance.js " + result.get("error", "浏览器场景执行超时"))
            finally:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                server.shutdown()
                thread.join()


def main() -> None:
    blueprint = json.loads((ROOT / "docs/project/blueprint.json").read_text(encoding="utf-8"))
    cases = [case["id"] for case in blueprint["acceptance"]]
    test = ROOT / "tests/acceptance.js"
    if not test.is_file() or test.read_text(encoding="utf-8").strip() == "window.scenarios = {};":
        raise SystemExit("请补齐 tests/acceptance.js 的业务场景 " + " ".join(cases))
    candidates = [os.environ["SEAN_BROWSER"]] if os.getenv("SEAN_BROWSER") else [
        "google-chrome", "chromium", "chromium-browser", "chrome", "msedge",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
    browser = next((shutil.which(name) for name in candidates if shutil.which(name)), None)
    if not browser:
        raise SystemExit("未找到 Chrome 或 Chromium，请用 SEAN_BROWSER 指定可执行文件后重试")
    with tempfile.TemporaryDirectory() as temporary:
        check_browser(Path(temporary), cases, browser)
    print("BROWSER OK", *cases)


if __name__ == "__main__":
    main()
