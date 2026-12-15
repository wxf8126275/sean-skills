#!/usr/bin/env python3
"""新建、接入和迭代项目。自由需求由 Sean 宿主分析和实现。"""

import argparse
import json
import re
import sys
from pathlib import Path

import sean_existing
import sean_iterations
import sean_project
import sean_scaffold
import sean_verify
import sean_workflow as workflow

DESCRIPTIONS = {
    "android-todo": r"(?:(?:安卓|android)待办(?:事项)?(?:清单)?(?:app|应用)?|待办(?:事项)?(?:清单)?(?:安卓|android)应用)",
    "todo": r"(?:个人)?待办(?:事项)?(?:清单)?(?:网站|网页|系统)?",
    "pet-booking": r"宠物预约(?:登记)?(?:网站|网页|系统)?(?:[，,]用户可以预约[，,]管理员(?:管理|处理)预约)?",
}


def find_root(target: str | None) -> Path:
    """显式目录优先。从子目录接手时只查最近的工程，不跨仓库。"""
    if target is not None:
        return Path(target).resolve()
    cwd = Path.cwd()
    for candidate in (cwd, *cwd.parents):
        paths = sean_project.project_paths(candidate)
        if paths.project.exists() or paths.blueprint.exists():
            return candidate
        if (candidate / '.git').exists() or (candidate / 'docs/.sean').exists():
            return candidate
    return cwd


def existing_action(request: str) -> str:
    """独立脚本只识别常用说法。自由表达、审核、回退交由宿主结合上下文处理。"""
    text = request.strip().rstrip('。！!？?').lower()
    if text in ('继续', '继续开发', '恢复开发', 'resume'):
        return 'resume'
    if text in ('进度', '查看进度', '项目进度', '查看状态', '目前做到哪了', '做到哪了', 'status'):
        return 'status'
    if re.search(r'[？?]|能否|能不能|可以吗|如何|怎么|是否|讨论|建议|考虑|通过|批准|回退|恢复|回滚|撤销|另建|新项目|先别|暂不|不要|只看', request):
        return 'ask'
    if re.search(r'修复|修正|闪退|崩溃|报错|没有更新|未更新|不生效|失败|无法|\bbug\b', text):
        return 'bug'
    if re.match(r'^(?:请|帮我)?(?:增加|添加|新增|加上|支持|扩展)', text):
        return 'enhance'
    if re.search(r'重新设计|改版|重做.*(?:界面|首页)|(?:布局|风格|整体界面)', text):
        return 'redesign'
    if re.search(r'修改|调整|简化|改成|改为|改一下|改大|放到|放在|移到|增大|缩小', text):
        return 'adjust'
    return 'ask'


def read_source(args) -> tuple[dict, str | None]:
    if args.blueprint:
        raw = sys.stdin.read() if args.blueprint == "-" else Path(args.blueprint).read_text(encoding="utf-8")
        return json.loads(raw), None
    example = args.example
    if args.description:
        subject = re.sub(r"^(?:我要|我想|请|帮我)?(?:做|建|创建|开发)?(?:一个|个)?", "", args.description.strip()).rstrip("。")
        example = next((name for name, pattern in DESCRIPTIONS.items() if re.fullmatch(pattern, subject, re.I)), None)
    if not example:
        raise ValueError("请在 AI 宿主中运行 sean build 生成蓝图，或传入 --blueprint 文件。独立脚本支持 --example todo / pet-booking / android-todo。")
    profile = "android-java" if example == "android-todo" else "web-fullstack"
    path = sean_project.PROFILES_DIR / profile / "examples" / example / "blueprint.json"
    return json.loads(path.read_text(encoding="utf-8")), example


def initialize(root: Path, args) -> None:
    non_empty = root.exists() and (not root.is_dir() or any(item.name != ".git" for item in root.iterdir()))
    if non_empty and not args.adopt:
        raise ValueError("目标目录非空，拒绝覆盖。已有代码库请由 AI 分析后用 build 接入")
    blueprint, example = read_source(args)
    errors = sean_project.import_blueprint(root, blueprint, adopt=args.adopt)
    if errors:
        raise ValueError("\n".join(errors[:5]))
    project = sean_project.load_project(root)
    project["build"] = {
        "example": example,
        "request": args.description,
        "prepared": bool(args.adopt),
        "adopted": bool(args.adopt),
    }
    # 只有明确指定的内置示例默认自动试跑。
    mode = args.mode or ('auto' if args.example else 'collab')
    project['workflow'] = workflow.new(mode, adopted=args.adopt)
    if not args.adopt:
        ignore = sean_project.PROFILES_DIR / blueprint['profile'] / 'scaffold/.gitignore'
        with (root / '.gitignore').open('xb') as handle:
            handle.write(ignore.read_bytes())
    workflow.write_mode(root, mode, adopted=args.adopt)
    sean_project.save_project(root, project)


def prepare(root: Path) -> None:
    project = sean_project.load_project(root)
    build = project.get("build")
    if not build:
        raise ValueError("这里只能恢复由 sean_build.py 创建的工程")
    if build["prepared"] or build.get('adopted'):
        return
    example = build.get("example")
    if example is not None and example not in DESCRIPTIONS:
        raise ValueError("示例名不合法")
    sean_scaffold.scaffold(root, force=True, example=example)
    team = root / "docs/team"
    team.mkdir(parents=True, exist_ok=True)
    for name, source in (("conventions.md", sean_project.SKILL_ROOT / "templates/team/conventions.md"),
                         ("onboarding.md", root / "AGENTS.md")):
        destination = team / name
        if destination.resolve() != destination:
            raise ValueError(f"项目文档不支持符号链接 {destination}")
        if not destination.exists():
            with destination.open("x", encoding="utf-8") as handle:
                handle.write(source.read_text(encoding="utf-8"))
    project = sean_project.load_project(root)
    project["build"]["prepared"] = True
    sean_project.save_project(root, project)


def route(root: Path, args) -> str:
    paths = sean_project.project_paths(root)
    existing = paths.project.exists() or paths.blueprint.exists()
    if args.adopt and not args.blueprint:
        raise ValueError('接入已有代码库需要 AI 生成完整蓝图后通过 --blueprint 传入')
    if args.adopt and existing:
        raise ValueError('已有项目状态或蓝图，请用 sean build 继续，不能重复接入')
    if args.adopt and (args.description is not None or args.change or args.impact or args.major):
        if not args.change or not (args.description or '').strip():
            raise ValueError('接入时记录修改需求须同时提供 --change 和修改说明')
        return 'create'
    if args.inspect:
        if args.mode or args.change or args.impact or args.major or args.scaffold_only:
            raise ValueError('只读分析不能附带写入选项')
        return 'inspect'
    if args.change or args.impact or args.major:
        if not existing or not args.description or not args.description.strip():
            raise ValueError('变更需要已有 build 工程和修改说明')
    if args.example or args.blueprint:
        return 'create'  # 显式初始化始终检查目录是否为空
    if args.mode and (existing or args.resume):
        raise ValueError('继续或修改时沿用项目的审核模式，不能覆盖')
    if not existing and not args.resume and sean_existing.populated(root):
        text = args.description or ''
        if not text or existing_action(text) == 'status' or re.search('接管|接入|分析.*项目', text):
            return 'inspect'
    if args.description is None:
        if not existing:
            raise ValueError('当前目录没有 build 工程。请描述新项目，或指定已有工程目录')
        return 'resume'
    if not existing:
        return 'create'
    action = args.change or existing_action(args.description)
    if action == 'ask':
        raise ValueError('未修改工程。请在 AI 宿主中使用 sean build 说明意图，另建项目请指定空目录')
    if action in ('resume', 'status') and (args.impact or args.major):
        raise ValueError('查询或继续不能附加变更参数')
    return action


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", help="指定目标目录，默认从当前目录向上查找工程")
    source = parser.add_mutually_exclusive_group()
    parser.add_argument("description", nargs="?", help="示例描述或已有项目的修改意见。省略时继续当前工程")
    source.add_argument("--example", choices=DESCRIPTIONS)
    source.add_argument("--blueprint", help="完整蓝图 JSON 路径，- 表示从标准输入读取")
    source.add_argument("--resume", action="store_true", help="检查当前源码，继续验收和交付")
    source.add_argument('--inspect', action='store_true', help='只读分析项目类型、技术栈及候选命令')
    parser.add_argument("--adopt", action="store_true", help="接入已有代码库，保留现有文件并使用传入蓝图")
    change = parser.add_argument_group('宿主记录增量需求，保存快照后由宿主修改文件')
    change.add_argument('--change', choices=sean_iterations.CHANGE_TYPES, help='宿主根据上下文判断的变更类型')
    change.add_argument('--impact', default='', help='影响范围和回归计划')
    change.add_argument('--major', action='store_true', help='从产品方案重新审核')
    parser.add_argument("--scaffold-only", action="store_true", help="仅生成工程，随后由宿主实现业务和验收场景")
    modes = parser.add_mutually_exclusive_group()
    for mode, help_text in [('collab', '确认方案和必要的原型'), ('auto', '跳过常规审核，接入仍需确认验收范围'),
                            ('strict', '额外确认技术计划和交付')]:
        modes.add_argument('--' + mode, dest='mode', action='store_const', const=mode, help=help_text)
    args = parser.parse_args(argv)
    if args.description is not None and (args.example or args.resume or args.inspect or (args.blueprint and not args.adopt)):
        parser.error('仅在首次接入并记录修改需求时，才能同时指定蓝图与修改说明')
    try:
        root = find_root(args.project_root)
        action = route(root, args)
        if action == 'inspect':
            print(json.dumps(sean_existing.inspect(root), ensure_ascii=False, indent=2))
            return 0
        if action == 'status':
            if not sean_project.project_paths(root).project.is_file():
                paths = sean_project.project_paths(root)
                if paths.blueprint_md.is_file():
                    print('没有本机项目状态，未执行恢复或验收')
                    print(f'可查看方案 {paths.blueprint_md.relative_to(root)}')
                    print('使用 sean build 继续时会检查能否安全恢复')
                    return 0
            return sean_project.cmd_status(argparse.Namespace(project_root=root))
        if action == 'create':
            initialize(root, args)
            if args.adopt and args.change:
                sean_iterations.record_change(root, args.change, args.description, impact=args.impact,
                                              major=args.major, initial=True)
        elif not sean_project.project_paths(root).project.exists():
            sean_project.restore_project(root)
            print("已从蓝图恢复工程，保留现有文件，需重新验收")
        if action in sean_iterations.CHANGE_TYPES:
            return sean_iterations.record_change(root, action, args.description, impact=args.impact, major=args.major)
        entry = workflow.review(root)
        if entry:
            print(workflow.describe(entry))
            return 0
        report = sean_project.load_project(root).get('workflow', {}).get('prototype_check', {})
        if report.get('status') == 'skipped':
            print('浏览器原型未走查，' + report['reason'])
        prepare(root)
        if args.scaffold_only:
            project = sean_project.load_project(root)
            print(f"{project['status']}  {root}")
            if project['build'].get('adopted'):
                print('沿用已有工程，按技术计划开发并用 --resume 运行项目验收')
                return 0
            suite = "Acceptance.java" if project["type"] == "app" else "acceptance.js"
            print(f"补齐业务与 tests/{suite} 后用 --resume 继续")
            return 0
        state = sean_project.load_project(root)
        strict = state.get('workflow', {}).get('mode') == 'strict'
        reuse = strict and state['status'] == 'VERIFIED' and not sean_project.status(root)['stale']
        if not reuse and sean_verify.main(["--project-root", str(root)]):
            print("BLOCKED  修复后以 --resume 继续，不覆盖已有文件", file=sys.stderr)
            return 1
        if strict:
            entry = workflow.review(root, delivery=True)
            if entry:
                print(workflow.describe(entry))
                return 0
        result = sean_project.deliver(root)
        if not result["ok"]:
            raise ValueError("\n".join(result["errors"]))
        blueprint = sean_project.load_blueprint(root)
        if blueprint['profile'] == 'existing':
            print(f'DELIVERED  {root}  已通过蓝图所列验收，按清单打包')
            print('项目运行方式', blueprint['delivery']['start_command'])
        elif blueprint["type"] == "app":
            print(f"BUILT  {root}  调试签名已验证，设备未验收")
            print("APK  docs/.sean/app-debug.apk")
        else:
            print(f"DELIVERED  {root}  本地验收通过")
            print(f"在项目目录运行 {blueprint['delivery']['start_command']}")
            print("打开 http://127.0.0.1:8000/")
        print("交付包 docs/.sean/delivery.zip")
        print("范围外内容  " + "、".join(blueprint["scope"]["out"]))
        return 0
    except (OSError, ValueError, sean_scaffold.ScaffoldError) as exc:
        print(f"构建未完成  {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("已中断，使用 --resume 继续", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
