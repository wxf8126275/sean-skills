# Sean 6.4 · 用一句话开始软件项目

在已加载 Sean 的 AI 编程助手里，日常只用 **`sean build`**。你描述需求，AI 先给出可审核的方案，在同一个工程里完成原型、开发、测试、交付和后续修改。

## 新建项目

选择空目录。在对话里输入第一行，看到对应版本后再逐步回复。也可以直接说「方案通过」或提出修改意见。

```text
sean build "做一个 Android 记账 APP，支持收支记录和月度统计"
sean build "方案通过"
sean build "首页先显示本月结余，收支记录放在下面"
sean build "原型通过"
```

默认先看产品方案，再体验可交互原型。确认原型后 AI 自动拆任务、补测试、开发、评审改动并验收。等待审核时，单说「继续」只会展示当前待审稿。

方案里可以直接审页面层级。比如「账本 → 家庭账本 → 收支明细 → 编辑记录」，从月报也能进入对应记录。需要多人协作时，方案还会把多个角色的操作串成一条业务旅程，例如「学员提交考试 → 教师查看成绩」，并核对前一角色产生的数据能否被后一角色使用。原型只把当前角色的一级模块放进主导航。登录、注册各自独立，业务区不提供演示账号切换。手机端按模块数量和标题长度选择底栏或折叠菜单。Sean 会走查对象切换、刷新、前进后退、角色可见性和桌面及手机布局。旅程使用隔离的浏览器模拟数据，正式业务功能和服务端权限单独验收。

方案还会说明关键操作的交互选择。少量输入且需要保留列表上下文时可用弹窗，需要对照原内容时可用抽屉，复杂编辑和多步骤任务使用独立页面，轻量修改可用行内控件。危险删除展示具体对象与后果，并验证取消。原型阶段操作实际表单，检查失败保留输入、未保存内容保护和成功后的数据变化，分别报告真实业务走查与场景演示。

旧方案和已定制原型继续沿用。需要把旧版平铺菜单改成分层导航时，在目标工程里直接说 `sean build "按业务层级改版原型，保留现有功能和样式，检查刷新与返回"`。

## 接入已有代码库

直接在原仓库发起请求。可以先看分析，也可以直接提修改需求。

```text
sean build "只分析这个项目的技术栈和测试方式，先别修改"
sean build "修复删除记录后月度统计没有更新的问题"
```

AI 先核对源码、仓库约定和测试。首次接入会展示影响范围、准备执行的命令、预期成功标记和交付文件。确认后沿用原架构和测试。普通修复跳过原型，涉及界面改版时再审原型。只分析不会写文件或运行仓库脚本。

接入后保留原来的 README、AGENTS 和 Git 配置。Sean 在 `docs/.sean/` 内创建本地忽略规则，避免把审批记录、日志、快照和产物加入 Git。这个目录应保留在本机。仅在可信目录运行测试，测试具备当前用户权限。

## 继续、修改和回退

新建和接入后用法相同，已交付的项目也可继续调整。

```text
sean build
sean build "查看进度"
sean build "把新增按钮改成记一笔"
sean build "增加月度预算和超支提醒"
sean build "重新设计首页"
sean build "查看历史"
sean build "回退到 S1"
```

AI 会结合当前阶段决定是否需要重审。小修复保留有效确认，新增能力补方案和用例，改版回到原型。每轮调整前保存本地快照。回退先预览覆盖范围，确认后备份当前版本再恢复。保留新增文件，数据库、密钥和未受管文件需要单独备份。

| 协作方式 | 需要你确认的内容 |
|---|---|
| 默认 | 新项目的方案与原型，已有仓库的接入方案，后续受影响的阶段 |
| `sean build --strict "需求"` | 额外确认技术计划和交付结果 |
| `sean build --auto "需求"` | 跳过常规审核，仍需确认首次接入、接入命令或文件清单变化，以及已保护场景的修改或删除 |

模式在创建或接入时选择。验收失败会停下并保留现场。自动模式不会自动发布、上架或清空数据。

## 支持与交付范围

| 工程 | 实际验收 | 交付结果 |
|---|---|---|
| 新建 Web · `web-fullstack` | Python、SQLite、原生前端。静态、单元、HTTP 与真实浏览器测试，业务场景在 `tests/acceptance.js` | `DELIVERED` 表示本机验收和源码打包成功 |
| 新建 Android · `android-java` | 原生 Java。`tests/Acceptance.java` 在 JVM 上测试，构建并验证调试签名 | `BUILT` 提供调试 APK。设备状态 `UNTESTED`，真机体验需单独验证 |
| 已有仓库 · `existing` | 运行经确认的原生测试命令，核对退出码和输出标记。场景编号来自方案映射，AI 仍须核实断言 | `DELIVERED` 按明确清单交付源码和测试，可能需要原仓库及其依赖 |

`docs/project/blueprint.md` 查看方案，`docs/project/implementation.md` 查看任务，原型入口在 `prototype/<项目名>/index.html`。`docs/.sean/delivery.zip` 包含 `DELIVERY.md` 验收报告和 `HANDOFF.md` 交接说明。实际部署、商店发布、其他新建技术栈需单独评估。

## 安装与试跑

将完整仓库放到 AI 宿主的技能目录下，目录名为 `sean`，确保宿主可以读取 `SKILL.md` 及附属文件、执行本地脚本。项目脚本使用 Python 3.11+ 标准库。新版多页面原型走查和 Web 验收需要 Chrome 或 Chromium，可设置 `SEAN_BROWSER`。Android 需 JDK、Android SDK Platform 35 和 Build Tools 35.0.0。

`sean build` 是 AI 对话入口。终端脚本负责确定性的检查和构建，任意需求的理解、原型定制与业务编码由 AI 完成。以下命令在技能仓库根目录执行，演示目标需为空或不存在。

```bash
python3 scripts/sean_build.py --project-root ../demo-web --example todo
python3 scripts/sean_build.py --project-root ../demo-android --example android-todo
python3 scripts/sean_build.py --project-root ../my-existing-repo --inspect
```

显式内置示例默认自动试跑，附加 `--collab` 可逐步查看审核过程。测试 Sean 自身可运行 `python3 -m unittest discover -s tests -q -f -b`。

[完整工作流程](docs/workflow.md) · [设计与决策](docs/design.md) · [AI 执行指南](references/cmd-build.md)

## License

MIT
