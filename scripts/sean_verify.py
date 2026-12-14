#!/usr/bin/env python3
"""确定性验收：按 profile 执行命令，落证据，决定 VERIFIED / BLOCKED。

验收不是「AI 说好了」，而是：
    命令实际执行 → 退出码 + 输出尾部 + 耗时 + 代码指纹 + git head
证据与当前指纹不一致 → 过期 → 不允许交付。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import sean_project
import sean_workflow
import sean_iterations

MAX_TAIL = 4000
DEFAULT_TIMEOUT = 300


class VerifyError(RuntimeError):
    """验收无法开始（缺蓝图/项目状态等）。"""


def _tail(text: str, limit: int = MAX_TAIL) -> str:
    text = text or ""
    return text[-limit:]


def run_step(root: Path, step: dict) -> dict:
    cmd = step.get("cmd")
    if not isinstance(cmd, list) or not cmd or not all(isinstance(part, str) for part in cmd):
        raise VerifyError(f"步骤 {step.get('id')} 的 cmd 必须是非空字符串数组")
    timeout = int(step.get("timeout", DEFAULT_TIMEOUT))
    started = time.monotonic()
    output = ""
    allowed = {"PATH", "HOME", "USERPROFILE", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL", "SEAN_BROWSER"}
    if "tools/android.py" in cmd:
        allowed.update({"ANDROID_HOME", "ANDROID_SDK_ROOT", "JAVA_HOME"})
    env = {key: value for key, value in os.environ.items() if key in allowed}
    env["PYTHONPATH"] = str(root)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUTF8"] = "1"
    argv = [sys.executable, *cmd[1:]] if cmd[0] == "python3" else cmd
    try:
        with tempfile.TemporaryFile() as log:
            proc = subprocess.Popen(argv, cwd=root, stdout=log, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, env=env, start_new_session=os.name == "posix")
            try:
                exit_code = proc.wait(timeout=timeout)
            except (KeyboardInterrupt, subprocess.TimeoutExpired) as exc:
                if os.name == "posix":
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                else:
                    proc.kill()
                proc.wait()
                if isinstance(exc, KeyboardInterrupt):
                    raise
                exit_code = 124
            log.seek(max(0, log.tell() - MAX_TAIL * 4))
            output = log.read().decode("utf-8", "replace")
            if exit_code == 124:
                output += f"\n超时 {timeout}s"
            pattern = step.get("success_pattern")
            if exit_code == 0 and pattern and not re.search(pattern, output, re.MULTILINE):
                exit_code = 1
                output += "\n未发现非空测试结果"
    except FileNotFoundError:
        exit_code = 127
        output = f"命令不存在：{cmd[0]}"
    except OSError as exc:
        exit_code = 126
        output = str(exc)
    duration = round(time.monotonic() - started, 2)
    return {
        "id": step.get("id", cmd[0]),
        "name": step.get("name", step.get("id", cmd[0])),
        "cmd": " ".join(cmd),
        "required": bool(step.get("required", True)),
        "exit": exit_code,
        "duration_s": duration,
        "output_tail": _tail(str(output)),
    }


def _git_head(root: Path) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip() or None


def _requires_errors(profile: dict) -> list[str]:
    errors: list[str] = []
    for item in profile.get("requires") or []:
        match = re.match(r"^python>=(\d+)\.(\d+)$", str(item).strip())
        if not match:
            continue
        need = (int(match.group(1)), int(match.group(2)))
        if sys.version_info[:2] < need:
            errors.append(
                f"环境不满足 {item}（当前 Python "
                f"{sys.version_info.major}.{sys.version_info.minor}）"
            )
    return errors


def _entities_mismatch(root: Path, blueprint: dict) -> str | None:
    """蓝图改了数据模型而 app/entities.json 未同步时，禁止验收通过。"""
    path = root / "app" / "entities.json"
    if not path.is_file():
        return None
    try:
        actual = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return f"app/entities.json 无法解析：{exc}"
    expected = {"entities": blueprint["data"]["entities"]}
    if actual != expected:
        return ("app/entities.json 与蓝图数据模型不一致："
                "在项目目录执行 sean_project.py render --sync-entities，处理既有数据库迁移后重新 verify")
    return None


def verify(root: Path, profile_name: str | None = None) -> dict:
    root = root.resolve()
    try:
        project = sean_project.load_project(root)
        sean_workflow.require_ready(root, project)
        sean_iterations.require_updated(root, project)
    except (OSError, ValueError) as exc:
        raise VerifyError(str(exc)) from exc

    if flow := project.get('workflow'):
        sean_workflow.invalidate(flow, 'delivery')
        flow['phase'] = 'VERIFYING'

    def block(errors: list[str]) -> dict:
        if flow:
            flow['phase'] = 'BLOCKED'
        project.update(status="BLOCKED", blocked_reason=errors[0], verification=None, delivered_at=None)
        sean_project.save_project(root, project)
        return {"ok": False, "errors": errors, "verification": None, "project": project}

    try:
        blueprint = sean_project.load_blueprint(root)
        errors = sean_project.validate_blueprint(root, blueprint)
        if errors:
            return block(errors)
        profile_name = profile_name or blueprint["profile"]
        if profile_name != blueprint["profile"] or profile_name != project["profile"]:
            return block(["profile 与项目或蓝图不一致"])
        # 检查实际将要执行的这份蓝图，不能只依赖准备阶段读取的文件。
        if profile_name == 'existing' and (flow or {}).get('delivery_scope') != sean_workflow.digest(blueprint['delivery']):
            return block(['验收命令或交付范围已变化，请重新确认 plan'])
        profile = sean_project.execution_profile(blueprint)
        env_errors = _requires_errors(profile)
        if env_errors:
            return block(env_errors)
        mismatch = _entities_mismatch(root, blueprint) if profile["type"] == "web" else None
        if mismatch:
            return block([mismatch])
        for item in blueprint["delivery"]["artifacts"]:
            if profile_name == 'existing' and (not (root / item).is_file() or (root / item).resolve() != root / item):
                return block([f'已声明的文件缺失或路径不安全 {item}'])
            if item != "data/app.db" and not (root / item).exists():
                return block([f"缺少已声明的交付文件 {item}"])
        steps = profile["verify"]
        if not steps:
            return block([f"profile {profile_name} 没有 verify 步骤"])
        project.update(status="VERIFYING", verification=None, delivered_at=None, blocked_reason=None)
        if profile["type"] == "app":
            project["device_status"] = "UNTESTED"
        sean_project.save_project(root, project)
        stamp = sean_project.now_iso()
        fingerprint = sean_project.fingerprint(root)
        if sean_project.load_blueprint(root) != blueprint:
            return block(['验收准备期间蓝图发生变化，请重新核对方案'])
        git_head = _git_head(root)
        results = []
        failed = []
        for step in steps:
            result = run_step(root, step)
            if 'success' in step and result['exit'] == 0:
                if re.search(r'(?im)^(?:Ran 0 tests?\b|No tests ran\b|No tests found\b)', result['output_tail']):
                    result.update(exit=1, output_tail='测试集为空\n' + result['output_tail'])
                elif step['success'] in result['output_tail']:
                    result['cases'] = step['cases']
                else:
                    result.update(exit=1, output_tail='未找到已约定的测试成功标记\n' + result['output_tail'])
            if step.get("case_marker") and result["exit"] == 0:
                cases = [case["id"] for case in blueprint["acceptance"]]
                if " ".join([step["case_marker"], *cases]) in result["output_tail"].splitlines():
                    result["cases"] = cases
                else:
                    result.update(exit=1, output_tail="未返回完整的蓝图验收结果")
            if step["id"] == "apk" and result["exit"] == 0:
                result["sha256"] = sean_project.file_checksum(root / "docs/.sean/app-debug.apk")
                if not result["sha256"]:
                    result.update(exit=1, output_tail="缺少调试 APK")
            results.append(result)
            if result["required"] and result["exit"] != 0:
                failed.append(result["id"])
                break
        if fingerprint != sean_project.fingerprint(root):
            failed.append("验收期间代码变化")
    except (OSError, ValueError, VerifyError) as exc:
        return block([str(exc)])
    except KeyboardInterrupt:
        block(["验收被中断，可重新运行 verify"])
        raise

    passed = not failed
    verification = {
        "run_at": stamp,
        "status": "pass" if passed else "fail",
        "complete": len(results) == len(steps),
        "profile": profile_name,
        "git_head": git_head,
        "fingerprint": fingerprint,
        "steps": results,
        "failed": failed,
    }
    project["verification"] = verification
    project["status"] = "VERIFIED" if passed else "BLOCKED"
    if flow:
        flow['phase'] = project['status']
    project["blocked_reason"] = None if passed else f"验收失败：{', '.join(failed)}"
    project["delivered_at"] = None
    sean_project.save_project(root, project)
    return {"ok": passed, "verification": verification, "project": project}


def cmd_verify(args) -> int:
    root = Path(args.project_root)
    try:
        res = verify(root, args.profile)
    except VerifyError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    if not res.get("verification"):
        for err in (res.get("errors") or [])[:5]:
            print(err, file=sys.stderr)
        print("FAIL: 验收未开始", file=sys.stderr)
        return 1

    verification = res["verification"]
    print(f"验收: {verification['profile']} · git={verification.get('git_head') or '-'} "
          f"· {len(verification['steps'])} 步")
    for step in verification["steps"]:
        mark = "✓" if step["exit"] == 0 else "✗"
        print(f"  {mark} {step['id']:<8} exit {step['exit']:<3} {step['duration_s']}s")
    if res["ok"]:
        print(f"PASS: 证据指纹 {verification['fingerprint'][:19]}…")
        if res['project'].get('workflow', {}).get('mode') == 'strict':
            print('下一步：sean_project.py review')
        else:
            print("下一步：sean_project.py deliver")
        return 0

    print(f"FAIL: {', '.join(verification['failed'])}", file=sys.stderr)
    for step in verification["steps"]:
        if step["id"] in verification["failed"]:
            print(f"--- {step['id']} 输出尾部 ---", file=sys.stderr)
            print("\n".join(step["output_tail"].splitlines()[-20:]), file=sys.stderr)
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sean_verify.py", description="运行项目验收并落证据")
    parser.add_argument("--project-root", default=".", help="项目根目录（默认 cwd）")
    parser.add_argument("--profile", default=None, help="检查 profile 与蓝图一致")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return cmd_verify(args)


if __name__ == "__main__":
    raise SystemExit(main())
