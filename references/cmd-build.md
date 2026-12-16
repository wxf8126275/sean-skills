# `sean build` 统一入口

`sean build "需求或反馈"` 和自然语言跟进共用以下流程。你是宿主开发 Agent，负责理解意图、判断影响、修改文件、编写测试和交付。Python 脚本负责保存状态、检查审核、生成工程和验收打包。独立脚本仅识别部分常用说法，宿主根据语义处理自由表达。

## 先定位工程

1. 尊重用户指定的目录和当前会话已选工程。否则从工作目录向上找最近的 `docs/.sean/project.json` 或 `docs/project/blueprint.json`，止于仓库或其他 Sean 工程边界。读取目标目录适用的 `AGENTS.md`。多个候选或无法判断要另建还是改当前工程时，先确认目标。
2. `SEAN` 是本技能绝对路径，`TARGET` 是选定工程根目录。下文用这两个函数简写宿主实际执行的命令。

```bash
sean_project_command() { python3 "$SEAN/scripts/sean_project.py" --project-root "$TARGET" "$@"; }
sean_build_command() { python3 "$SEAN/scripts/sean_build.py" --project-root "$TARGET" "$@"; }
```

3. 运行 `sean_build_command --inspect` 只读识别。需要从子目录自动定位时，先用 `python3 "$SEAN/scripts/sean_build.py" --inspect`，以返回的 `root` 设置 `TARGET`。`managed=true` 表示已有本机状态或蓝图，先运行 `sean_build_command "查看进度"`，结合当前蓝图、待审版本、正在做的调整和测试报告判断下一步。即使已 `DELIVERED` 或 `BUILT`，仍在同一工程增量开发。缺本机状态时，状态查询只展示现有资料，不恢复、不验收；继续或修改时才按文末规则尝试恢复。状态冲突或工程不完整时说明问题，禁止覆盖或另起工程。
4. `managed=false` 且 `kind=existing` 时按下节接入原工程。只读咨询停在分析结论。用户明确新建时使用指定的空目录，默认使用空工作目录或一个未占用的子目录。不要在 skill 源码里生成演示工程。

## 根据意图选择下一步

| 用户输入 | 宿主行动 |
|---|---|
| `sean build "做一个记账 APP"`，目标为新项目 | 按下文形成蓝图，开始方案审核 |
| `sean build`、`sean build --resume`、“继续” | 恢复未完成事项。待审时展示当前稿，已交付且无变更时给出体验入口。无项目时询问要做什么 |
| `sean build "目前做到哪了"`、查看历史、咨询想法 | 只读状态或历史并回答。缺本机状态时说明可用资料，不写入状态、不触发验收 |
| `sean build "原型通过"`、直接回复“方案通过”等 | 按「继续与反馈」核对当前展示版本。带修改意见时先处理修改 |
| `sean build "增加月度预算"`、改动现有功能、体验后报错 | 按「增量调整」判断范围。先保存快照，再改当前工程 |
| `sean build "恢复到上个版本"` | 查历史，按「历史与回退」预览范围，等待明确确认 |

直接指定 `sean project status|validate|verify|deliver|review|history|snapshot` 时只运行对应操作。不要让用户选择内部命令。每轮简述当前阶段、实际可查看的成果、下一步需要的决定。仅在目标或影响范围不清时追问。

## 已有普通代码库首次接入

1. 核对识别结果中的技术栈、入口、依赖清单、测试目录和候选命令。结合仓库说明、适用约定及目标模块的实现和测试确认现状。涉及已有数据时梳理读写、迁移、备份与恢复。发现多个应用时选择与需求对应的根目录。不执行发现的脚本，不读取本地密钥。
2. 用户只要求分析时，报告可行方案和不确定项后结束。明确提出接入或开发时，按下文生成完整蓝图，使用 `profile=existing`，参考 [已有工程蓝图](existing-blueprint.json)。保留实际语言、框架、目录和测试。`type` 选 `web`、`app`、`cli` 或 `service`。没有页面时用命令或 API 表示入口，没有新数据模型可用空的 `data.entities`。解释原行为、要改变的行为、兼容要求和回归范围。
3. `delivery.start_command` 写原工程的使用方法。`delivery.checks` 中每项写实际命令参数数组 `cmd`、关联的 `cases` 编号和测试通过时输出尾部能稳定找到的 `success`。例如先分析测试，再选用实际用例数或测试套件的成功小结。检查覆盖全部验收编号，避免空测试、固定输出、管道和需要交互的脚本。编号是关联声明，逐一核对真实断言。没有测试时先规划要补的测试和执行方式。
4. `delivery.artifacts` 逐项填写仓库内的相对文件路径，包括要改的源码、原测试、计划新增文件和必要的非敏感依赖配置。只支持受管类型的普通文件。排除目录、链接、密钥、数据库、生产数据和本地配置。接入不会修改原 `.gitignore`，提醒用户将 `docs/.sean/` 排除在版本控制和对外共享之外。已有同名受管文件时保留现场，核对归属。

5. 有明确修改需求时，按「增量调整」判断 `KIND`、`IMPACT` 和 `REQUEST`，接入时一次记录原话、影响与快照，直接提交首版方案。若只请求接入，省略从 `--change` 开始的参数。接入只创建项目说明和本机记录。即使指定 `--auto`，首次接入也要确认验收命令、成功标记和交付范围。只在用户信任的仓库运行测试，它们具有当前用户权限。

```bash
sean_build_command --adopt --blueprint "$BLUEPRINT" --collab --scaffold-only \
  --change "$KIND" --impact "$IMPACT" -- "$REQUEST"
```

6. 确认后运行 `sean_build_command --resume --scaffold-only` 获取技术计划。普通接入默认跳过原型，界面改版按 `redesign` 处理。严禁用新建模板、强制脚手架或同步实体覆盖原项目。按原仓库规范补失败测试和实现，最后用 `sean_build_command --resume` 验收打包。每项测试需退出码为零且有约定标记，报告执行结果及未覆盖部分。清单包用于配合原仓库交接，不承诺离开仓库可独立运行。

## 新建时选择平台

- 两个模板均使用 Python 3.11+。只在可信项目中运行，项目测试拥有当前用户的文件权限。
- 网站和浏览器应用选 `web-fullstack`，使用 SQLite 和原生 HTML/CSS/JS。验收需要 Chrome 或 Chromium，可通过 `SEAN_BROWSER` 指定可执行文件。
- 原生 Android 单模块应用选 `android-java`，使用 JDK、本机 SDK Platform 35 和 Build Tools 35.0.0，SDK 路径可由 `ANDROID_HOME` 指定。先检查工具是否可用。缺 SDK 时仍可创建工程，用 JDK 完成业务测试。
- 用户只说 APP 时，结合使用场景确定目标平台。若平台影响交付且无法判断，先问清 Android、iOS 或跨端需求。其他新建技术栈先说明模板边界，按真实工具链规划实现和验收，不能宣称已提供模板。分别报告可执行产物与设备验证结果。缺 SDK、签名或发布权限时明确未验证的部分，继续完成可独立交付的内容。

## 形成蓝图

从原话提取使用者、首版核心操作、数据持久化、权限和验收条件。只集中询问会改变业务或工程选择且没有合理默认值的问题。信息足够时生成方案。用 `scope.in` 和 `scope.out` 写明范围，记录默认假设和未解决的外部依赖。不要把默认值写成用户签署的 `FROZEN`。

新建 Web、APP 或改版时读取[页面与原型指南](navigation.md)。先从用户任务推导各角色的主导航、对象详情、子模块、流程和返回路径。给每个页面写 `kind`，子页写 `parent`，按需写入对象样例与快捷入口。梳理跨模块跳转和刷新后的对象定位，写入对应的验收用例。对跨角色、跨模块或依赖同一业务对象的目标，按需用 `journeys[]` 将多个 `acceptance` 按真实先后顺序连接，并声明关联实体。`flows[].depends_on` 只安排开发顺序。普通接入、CLI 和服务无需补页面树。

需要账号体系时，把登录和注册分别建成独立的 `entry` 页面，使用不同地址，互相提供链接。业务导航只列可访问的一级模块，移除登录、注册和账号切换控件。退出回登录页，验证匿名访问、历史返回和刷新。按[页面与原型指南](navigation.md)准备原型走查身份，不在正式应用引入模拟入口。

方案里写清桌面与手机的导航形式、首屏主操作、列表和表单排布。定制后实际查看 390 × 844 和 320 × 568 的截图，核对长标题、最后一行操作、弹窗、触控区域和底部安全区。

在 `interactions[]` 中描述本次界面涉及的关键新增、编辑、删除和其他写操作。按任务复杂度、上下文和风险选用 `inline/modal/drawer/page/confirm`，写清选择依据、目标对象、字段、提交、成功、失败、取消与未保存内容、数据影响及返回路径。独立长表单在页面树中声明实际页面。弹窗和抽屉可留在当前页面。新项目先形成这些约定，已有项目保留原交互并按本次改动补齐，CLI 和服务无需补交互规格。

为关联场景补 `acceptance[].walkthrough`，操作实际业务控件并断言列表、字段、数量、当前对象或刷新后的结果。覆盖关键成功、校验失败、取消和未保存内容的路径。跨角色旅程中的每个场景都写 `walkthrough`，在后续角色步骤断言同一对象的可见性和状态。保留既有场景 ID、业务条件和有效断言。生成模板会展示交互约定，宿主继续实现具体界面与数据行为，走查通过后再提审。场景演示按钮、真实业务控件和连续旅程分别报告，生产权限与服务端持久化仍由正式业务测试验收。

首次生成原型底稿后，若走查提示缺少业务控件，脚本会保留稿件。继续在该文件实现已约定的控件、选择器和数据行为，移除对应占位说明，再运行 `sean_project_command review`。无需重新初始化、重复快照或重新确认未变化的方案。不要删除走查条件或将演示控件重标为业务控件。

以 `schemas/project-blueprint.schema.json` 为字段契约，为本次请求生成独立蓝图。每条 `flows` 都有角色可访问的页面和至少一个验收场景。每条 `acceptance` 用 `A1`、`A2` 等编号，写清前提、用户动作和可观察结果。新增、权限限制、失败分支和重启后持久化按需要分别列出。蓝图里的角色不会自动生成权限逻辑。按业务顺序排列流程。可用 `flows[].depends_on` 列出前置流程 ID，省略时依次执行，空数组表示无依赖。`journeys[].cases` 至少连接两个真实业务场景，顺序就是连续执行顺序。旅程场景共享隔离的浏览器模拟数据，走查结束后统一清理。旧蓝图不必补 `journeys`。用相同 ID 关联技术计划、任务进度、回归与交接。

- Web 参考 `profiles/web-fullstack/examples/todo/blueprint.json`。`type` 用 `web`，`profile` 用 `web-fullstack`，保留 `delivery.health_url`。
- Android 参考 `profiles/android-java/examples/android-todo/blueprint.json`。`type` 用 `app`，`profile` 用 `android-java`，省略 `health_url`。`data` 描述业务对象，持久化方式由宿主按需求实现。
- `delivery.start_command` 沿用所选模板的命令。`delivery.artifacts` 填工程相对路径，如 `app/`、`tests/`、`README.md`。额外 JSON 资源逐一列出。Android 调试 APK 自动加入交付包。本机数据库和调试密钥不随包分发。
- 实体名、字段名用小写字母开头的 snake_case（2–32 位）。保留实体 `meta` 和 `sqlite_` 前缀，保留字段 `id` 和 `created_at`。字段类型见 schema。
- 用 `--blueprint -` 从标准输入读取，或使用目标目录外的临时文件传入完整 JSON。目标目录须为空、仅含 `.git` 或尚未创建。执行后检查返回码，处理错误，继续开发。

## 选择协作方式

新建时始终传模式，包括精确匹配的演示项目。默认 `--collab`，用户指定时用 `--auto` 或 `--strict`。已有工程沿用原模式。用 `--scaffold-only` 将业务开发与最终验收分开。

```bash
sean_build_command --blueprint "$BLUEPRINT" --collab --scaffold-only
```

| 模式 | 等待用户确认 | 其余步骤 |
|---|---|---|
| 默认 `--collab` | 产品方案 `plan`、可交互原型 `prototype` | 自动拆任务、按模块开发并验收 |
| `--strict` | 同上，另审技术计划 `technical`、验收结果 `delivery` | 每次只确认一个版本 |
| `--auto` | 常规阶段无需人工确认 | 自检方案、原型和计划，直接开发、验收和打包 |

全部模式都保留既有验收场景。涉及移除或改写已保护场景时，列出具体差异，取得逐项确认。自动模式不授予额外的数据删除、部署或发布权限。

只有用户明确要示例或范围完全一致时，用 `--example todo`、`--example pet-booking` 或 `--example android-todo` 替代 `--blueprint "$BLUEPRINT"`。预约示例用两个共享视图，不区分账号。用户需要登录或权限隔离时按自定义需求实现并在服务端检查。

## 继续与反馈

1. 收到「等待确认」即使退出码是 0，也只能展示当前稿、接受修改和等待用户答复。普通的“继续”只恢复进度。状态中已有相同的未完成变更时，接着完成它，避免重复快照。已有未实施的反馈时先修订对应文件，再提审。其余未完成工作按阶段用 `sean_build_command --resume --scaffold-only` 取得下一稿或继续实施。
2. `plan` 展示 `docs/project/blueprint.md` 和版本号，概括用户、目标、核心路径、权限、数据、首版边界和可验证结果。用紧凑的树展示页面归属，举例说明从哪进入具体对象、完成后回到哪。概括关键操作使用弹窗、抽屉、行内或独立页面的原因及失败、取消处理。存在 `journeys` 时逐步说明共享对象、角色交接及各步结果。核对角色、页面、流程与验收用例的对应关系。明确假设和未决项。接入仓库同时列出原生命令、成功标记和受管文件。
3. `prototype` 在 `prototype/<name>/index.html` 生成离线初稿。按[页面与原型指南](navigation.md)定制符合产品场景的高保真界面并亲自操作，完成实际业务控件和对应 `walkthrough`。核对弹窗焦点、键盘关闭、草稿保护、重复提交和成功后的数据变化。跨角色旅程要连续验证前一角色创建或更新的对象能否被下一角色正确读取。每次定制后运行 `sean_project_command review`，检查浏览器结果并修复。仅向用户展示最终待审版本、入口、体验路径、真实业务场景数、演示场景数、旅程数和未覆盖项。`--auto` 也执行定制、走查和复测，然后直接开发。原型模拟不能替代业务验收。
4. `technical` 以 `docs/project/implementation.md` 为底稿。落实技术选型、权限边界、数据迁移、模块依赖、测试和交付风险。按需补充后 `sean_project_command review`。部署或设备限制单列。
5. `delivery` 在严格模式中，展示 `sean_project_command status` 的验收结果、实际可体验内容、变更范围和仍未验证之处。用户确认后执行 `sean_build_command --resume`，复用同一份有效证据打包。源码或 APK 变化后先重验，重新提交审核。

用户可以直接回复“方案通过”“原型通过”等。只在能对应刚展示的具体阶段、版本且用户明确同意时，执行以下确认。`BY` 是实际确认人或“当前用户”，`VERSION` 使用展示时的完整值。无法对应版本时展示最新稿。用户提出修改则走增量调整，不记录通过。命令遇到版本不符时重新展示，不要换个版本号自动重试。

```bash
sean_project_command approve "$STAGE" --version "$VERSION" --by "$BY"
# plan、prototype 或 technical 通过后，取下一稿或建立工程
sean_build_command --resume --scaffold-only
```

批准 `plan` 前，如有改写、删除的场景，逐项列出旧行为和新行为。仅为用户明确允许的 ID 追加 `--allow-case A1` 等选项，可重复。新增能力优先添加新 ID。批准仅适用于本次送审版本。`sean_project_command review` 刷新当前稿，方案修改后重新确认下游，单改原型保留产品方案的确认。

## 增量调整

对照用户期望、原始需求和已有场景，确认哪些行为保留、哪些改动。宿主选择 `KIND`，将原话放入 `REQUEST`，受影响的流程、文件、数据风险和回归范围放入 `IMPACT`。用户只说想法先讨论，明确要改再执行。

| 用户输入示例 | KIND | 处理方式 |
|---|---|---|
| `sean build "把记账按钮的文字改成记一笔"` | `adjust` | 待审时改当前稿，开发或交付后小改直接实施 |
| `sean build "增加预算管理功能"` | `enhance` | 更新蓝图、补场景、按模式重审方案 |
| `sean build "首页重新布局，突出本月收支"` | `redesign` | 保留产品目标，修改并重审原型 |
| `sean build "删除记录后统计数据没有更新"` | `bug` | 先复现并补失败用例，修复后回归旧场景 |

修改工程文件**之前**执行一次下列命令。快照失败时保留现场，先排除阻塞。命令成功仅表示记录需求，宿主继续完成对应修改。

```bash
sean_build_command --change "$KIND" --impact "$IMPACT" -- "$REQUEST"
```

涉及业务规则、核心路径、角色权限、持久化、架构或范围变化时在 `--` 前加 `--major`，回到产品方案。多项反馈从最早受影响的阶段处理。仅调整配色、文案或修复已有行为时保留已确认方案。只要蓝图或已批准原型变化，仍重新核对版本。已完成的模块按影响范围复测。已有仓库如果需扩大文件范围，先把新增路径和测试纳入蓝图，确认版本后再改这些文件。

修订方案时改 `docs/project/blueprint.json`，人读稿由脚本渲染。执行 `sean_project_command review` 取得新版，并按「继续与反馈」处理。实现阶段保留用户源码、已定制的原型、数据与已有有效测试。调整命令记录需求和快照，宿主负责修改文件。完成后 `sean_build_command --resume` 全量验收。无法复现或缺依赖时保留现场，说明阻塞与恢复方式。

### 历史与回退

`sean project history` 查看审核版本、调整和快照。用 `sean project history --version <方案版本>` 查看历史产品方案。`sean project snapshot` 手动备份。`sean project rollback S1` 先预览，方案版本 `v…` 只还原蓝图及人读稿。向用户说明会被覆盖、会保留的文件，只有用户明确授权该预览范围才运行 `sean_project_command rollback "$ID" --execute --current "$TOKEN"`。内容变化重新预览。执行前会自动备份，恢复后检查新增文件和数据兼容性，重新审核变更稿、验收并打包。

快照限工程说明、蓝图和技术计划、受管源码、测试、工具及原型资源。模板工程的额外 JSON 仅纳入声明的资源和 Web 实体定义。接入仓库仅含明确清单、方案、技术计划和项目原型。快照不恢复数据库、签名密钥、Git 历史、本地审核记录或验收证据，不移除新增文件。涉及真实数据时单独处理备份和迁移。

## 实现业务和用例

在已进入实施阶段并具备工程后，按 `implementation.md` 的流程和验收编号分批开发。每批先看到业务断言失败，完成后跑相关回归，提供可体验入口。若收到反馈，按上文调整。当用户要求逐模块体验时，在相应模块暂停。需求拆解和按模块执行都使用同一份项目状态。每批对照验收编号核实实际断言，用下面的命令记录真实失败和通过结果。

```bash
sean_project_command progress "$FLOW_ID" --red "$FAILURE" --green "$TEST_RESULT"
```

### Web

1. 先写业务测试、接口检查和 `tests/acceptance.js`，验证尚未实现的行为确实失败。可在目标目录运行 `python3 tests/browser_check.py`。空用例或缺少依赖引起的报错不算业务 RED。
2. 按需求实现数据、接口、业务规则、页面和交互，替换不适用的通用表格。权限检查放在服务端。涉及结构变更时先更新蓝图并完成相应审核，再用 `python3 "$SEAN/scripts/sean_project.py" --project-root "$TARGET" render --sync-entities` 更新 `app/entities.json` 和人读版。这个命令不修改数据库。对已有数据单独编写并验证迁移，检查旧记录能否正常读取。不要用删除原数据库来通过验收。
3. 更新 `README.md`、`AGENTS.md` 和必要的交接记录。改蓝图后用 `sean_project.py --project-root "$TARGET" render` 同步人读版。检查验收用例确实覆盖用户原话，特别是页面能否执行写操作、数据是否按预期保存和重新加载。

`tests/acceptance.js` 在测试页面中定义 `window.scenarios`，按蓝图顺序在同一个临时数据库上运行。每个 ID 对应一个异步函数。`query` 查实际站点 iframe 内的 DOM，`open()` 重新加载首页，`wait` 等待界面更新，每个场景至少一次 `check` 检查真实结果。下面的用例演示新增图书，选择器和断言要按具体项目编写。

```js
window.scenarios = {
  async A1({query, wait, open, check}) {
    await wait(() => query("#field-title"));
    query("#field-title").value = "山海经";
    query("#create-form button").click();
    await wait(() => query("#tbody tr"), "新书未显示");
    await open();
    await wait(() => query("#tbody tr"));
    check(query("#tbody td").textContent === "山海经", "刷新后书名不符");
  },
};
```

### Android

1. 在生成的 `tests/Acceptance.java` 编写业务断言。按蓝图顺序覆盖每个场景，用 `python3 tools/android.py test` 运行。先观察业务断言确实失败。仅当所有断言通过，才在最后一行输出 `UNIT OK` 和以空格分隔的场景编号，参见 `profiles/android-java/examples/android-todo/tests/Acceptance.java`。
2. 在 `app/src/` 实现可独立测试的 Java 业务类，在 `MainActivity.java` 中实现原生界面、交互和存储。JVM 用例不加载 Activity。根据用户需要检查空状态、错误提示、重新打开、删除后状态等。同步蓝图和工程说明。
3. 用 `python3 tools/android.py build` 验证 APK 编译、对齐和调试签名。若用户授权且有可用测试设备，可安装并逐项操作，单独记录机型、场景和结果。JVM 通过本身不能证明页面可用。

## 代码评审与交接

每批开发后由宿主自动检查当前变更。对照原始反馈、确认的范围和原型，结合代码差异检查验收断言、异常路径、权限、数据一致性、依赖和未声明的交付文件。保留他人的改动。发现问题要先修复再回归。向用户说明评审发现、风险或无法验证之处，自动测试通过不代表已经完成人工审查。

交付包中的 `HANDOFF.md` 汇总范围、任务、场景、运行方式、限制和回归步骤。`DELIVERY.md` 记录本次验收证据。交付前检查清单能覆盖实际修改并去除任何敏感信息。无需用户另发评审或交接指令。

## 验收、修复与交付

```bash
python3 "$SEAN/scripts/sean_build.py" --project-root "$TARGET" --resume
python3 "$SEAN/scripts/sean_project.py" --project-root "$TARGET" status
```

- `--resume` 补齐中断的初始化。沿用审核模式。通过前置审核后验收当前源码，保留用户修改。若缺少 `docs/.sean/project.json`，可从完整工程恢复本机状态；也可从只有有效蓝图、人读稿和协作模式文件的纯方案稿恢复为未准备工程。纯方案恢复不生成源码、不继承审批或验收结论。其他不完整工程拒绝恢复。恢复后按需开发和验收。若原型未随包保存，重新生成、定制和确认。已接入工程按模式文件和完整交付清单恢复，重新确认接入范围，不沿用本机证据。单独验收用 `sean_project.py verify`，单独打包用 `sean_project.py deliver`。
- Web 按 `static → unit → e2e → browser` 检查。HTTP 测试启动本机服务，对每个实体增删改查并重启检查持久化。浏览器测试使用独立临时目录，报告通过的场景 ID。
- Android 按 `unit → apk` 检查。通过后 `docs/.sean/app-debug.apk` 和 ZIP 根目录的 `app-debug.apk` 应一致。模板使用本机调试签名，不含发布密钥。
- 遇到失败读取首个失败步骤的输出尾部，修复实现再试。缺浏览器、JDK 或 SDK 时保留工程和失败证据，明确所缺工具和恢复命令。
- `docs/.sean/project.json` 只允许通过项目脚本更新。模块进度不能代替项目验收。`BLOCKED`、缺证据、源码指纹过期或交付包校验失败时，修复后重新运行。打包后不要再修改源码或蓝图，修改后重新验收。
- 返回工程路径、实际启动或安装方法、验收结果、`docs/.sean/delivery.zip` 和明确的未完成项。Web 的 `DELIVERED` 表示本机验收和打包成功。Android 的 `BUILT` 表示调试包构建成功，脚本的设备状态为 `UNTESTED`。部署和上架需另行授权及验证。
