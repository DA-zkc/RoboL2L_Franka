> 2026-11-21 网页设备面板：拿到控制权后保留本服务控制权，模式切换不再自动归还。执行报红先撤销运动授权、核对原生停止原因；控制器故障先请求 Programming，随即开放 Desk 操作，录像收尾不阻塞面板，也不进入执行后采图或模型复盘。Execution 按钮现在一次确认“切 Execution + 核验并启用 FCI”，其他设备操作仍独立确认；任何失败分步报告，不自动续跑或回位，特殊现场恢复仍不可省略。以当前流程文档为准。

> 2026-11-21 无运动例外：未下发任何动作且 Runtime 实测关节/速度/夹爪均未变化的失败轮，可在复盘后跳过人工复位授权，读取新观测重新生成下一版。故障、暂停、未知证据和已派发动作均不能跳过；仍最多 8 次。详见当前流程文档。

> 2026-11-21 流程修订：下文旧版“人工已复位再确认”语义已更新。首轮确认初始场景；后续失败后等待人工授权，Runtime 回到首次记录的初始关节位置并核验，然后读取新观测、写并执行下一版。道具与夹爪由人工准备；回位失败/暂停不继续。以 [当前流程](single-task-experiment.md) 和代码为准。

# 单任务实机实验：上下文、已确认流程与智能体交接

日期：2026-11-19。本文用于让下一位智能体继续优化当前实现。

**目标项目：`/home/solution/RoboL2L-Franka-single-arm-player`。仅授权代码改造与软件验证，未授权启动真机实验。**

先读本文，再读 [使用说明](single-task-experiment.md)、项目 [AGENTS.md](../AGENTS.md) 和相关源码。
本文区分用户已确认的设计、当前实际实现和待复核建议，不把建议当作用户已批准的新要求。

## 1. 用户要做什么

用户要求参考 RoboL2L main 的 Player 核心流程，让 Agent 对一个实机任务编写程序、执行、
根据失败反馈修改程序，最多尝试 8 次。这里是**物理实验执行器**，不是训练框架。

用户的关键原话：

> 但是这不应该我来规定，而是效仿player，它们怎么做，我们就怎么做。

随后用户明确同意以下流程并要求实现：

> 那就按这个流程改造实机分支，把开始实验、初始状态记录、人工确认复位、agent根据反馈改代码和最多8次尝试串起来，先做软件验证，不要启动真机。把这一部分的面板放到现有面板的第三个栏目。

后续追加：

> 模型api配置可能要保留很多个，你应该让我们可以取名字

其余明确要求：

- 可选择使用 Codex 额度，或者 API（Claude / ChatGPT）。
- 模型配置长期保存，记住 Base URL 和 API key，不要仅保存在临时会话中。
- 用户明确允许 API key 明文保存，详见后面的任务级规则例外。
- 有动态流程图，显示当前运行到哪一步。
- 面板保留中英双语。

## 2. 参考 Player 的来源与理解

参考仓库：`https://github.com/Wzz-D/RoboL2L.git`。
用户要求直接在主目录仓库更新 main，因此最终参考位置为 `/home/solution/RoboL2L`，
已切换到 main 并快进到 `cd4ddc242fe8f251c09887208556c0165d3d9537`。
该仓库原来的分支和未跟踪目录保留。不要再把临时克隆当作正式代码位置。

主要参考文件：

- `/home/solution/RoboL2L/player/gate.py`：版本、执行、反馈、门禁。
- `/home/solution/RoboL2L/player/prompts/worker-base.md` 和 `player.md`：Worker 如何分析和改版。
- `/home/solution/RoboL2L/player/cli.py`：提示词准备和命令分发。
- `/home/solution/ASPIRE/src/cap_harness/run.py`：每次运行先 `adapter.reset(metadata, seed)`，再执行程序。

main 的 Worker 模型负责判断与写程序，Python Player 负责记录、门禁和调用 Runtime。
一个版本里的多个动作不是多个版本。完整开发版本按顺序为 v00–v07。
main 另有开发种子集合、消融、unseen 等训练/评估规则，本实机实验不引入这些循环。

**被用户纠正并已放弃的方案：** 最初建议“下一版从失败后的现场继续”，用户要求效仿 Player，
因此改为“每版从恢复后的任务初始场景开始；保留 Agent 的失败经验和记录”。
不要未经讨论又把默认流程改回失败现场连续执行。

## 3. 当前流程图（2026-11-19 修订，已取代初版）

初版图把 RESET/CONFIRM 放在写代码**之后**。用户在本次面板重构时明确纠正了这一点：

> 人工只是确认环境安全，道具复位，并不参与代码检查。你搞混了。正是因为如果道具都没复位，
> 那写出来的 code 也不可能正确。所以有关设备复位，要人工先确认，再写代码。
> 至于代码是否正确，不由人类管理。

> 反正写代码之前应该确认环境正确。图也可以修改

因此**人工复位确认移到了 PLAN/CODE 之前**，回路终点从 PLAN 改为 RESET。
这同时就是代码里 `confirm_reset()` → `_cycle()` → `observe()` → `_decide('generate')` 的实际顺序。
下图是现行基准，`robol2l_deploy/web/experiment.js` 的动态流程图按它 1:1 绘制。

```mermaid
flowchart TD
    START(["开始"]) --> SETUP["操作员布置初始场景<br/>填写任务和完成条件"]
    SETUP --> CLICK["点击「开始实验」<br/>确认本次物理实验授权"]
    CLICK --> SNAP["冻结任务初始状态<br/>机械臂关节、夹爪、场景图像<br/>版本从 v00 开始"]
    SNAP --> RESET["执行前 reset 阶段<br/>首轮确认初始场景<br/>后续由人工配合 Runtime 恢复场景"]
    RESET --> CONFIRM{"复位完成并确认？"}
    CONFIRM -- 否 --> WAIT["等待人工处理<br/>不派发任务程序"]
    WAIT --> RESET
    CONFIRM -- 是 --> OBSERVE["读取复位后的新观测"]
    OBSERVE --> PLAN["Agent 分析任务或上一版失败反馈"]
    PLAN --> CODE["PRE-A → 编写新版程序 → PRE-B"]
    CODE --> GATE{"机器检查通过？<br/>静态校验 / 编译"}
    GATE -- 否 --> CODE
    GATE -- 是 --> RUN["Runtime 授权并执行当前版本"]
    RUN --> RESULT["保存结果、错误、轨迹和图像"]
    RESULT --> POST["Agent 分析结果，记录 POST"]
    POST --> SUCCESS{"任务完成？"}
    SUCCESS -- 是 --> DONE["归档实验结果"]
    SUCCESS -- 否 --> BUDGET{"已执行 8 版？"}
    BUDGET -- 是 --> DONE
    BUDGET -- 否 --> NEXT["推进下一版<br/>保留历史经验与失败证据"]
    NEXT --> RESET
    DONE --> END(["结束"])
```

图中的原则：**复位 → 写码 → 执行 → 反馈 → 改版**。人工介入只负责在物理世界完成 reset
并确认安全；GATE 是机器侧检查，不是人工审批。成功提前结束，没有训练用消融与 unseen。

### 人机分工（本轮确认，优先级高于其它描述）

| 谁 | 负责什么 | 不负责什么 |
| --- | --- | --- |
| 人工 | 物理场景与道具复位、设备安全、急停、解锁关节、触发回位、确认 | 审查或批准程序 |
| 机器 | 静态校验/编译、派发、执行、把失败反馈回 Agent | 判断物理场景是否已复位 |
| Agent | 写程序、改版、记录 PRE-A/PRE-B/POST、判断完成 | 自行复位场景或 Home |

用户同时说明：没有明显错误（如计算出现不可达）时，直接运行并等待机械停转是可接受的；
出问题由人拍急停、重新解锁关节、指示回位，并在全部复位后确认场景安全。

## 4. 复位、计数和异常的语义

### 初始状态与人工复位

- “开始实验”记录本实验的初始关节位置、TCP 位姿、夹爪状态、相机图像及设备绑定。
- 机械臂回位与场景复位是两件事：物体、容器和夹爪状态也必须恢复。
- 记录初始状态不等于自动证明后来场景相同；当前复位通过明确的人类确认。
- 人工检查持物、接触或卡住情况后，单独触发“机械臂回到实验起点”。
- 回位通过唯一 Runtime，从当前状态重新规划到本实验的初始关节位置。
- 不直接重放旧轨迹，不将实验初始姿态混同于全局 Home，不自动开合夹爪或摆放物体。
- 回位完成仍需确认完整场景恢复，才能执行下一版。

### 最多 8 次

- 一次是一个提交执行的完整程序版本，可包含多个公开 API 调用。
- v00–v07，成功则提前结束；第 8 次之后可以分析结果，但不能执行第 9 次。
- 当前实现进入执行器前先持久化计数，避免崩溃后免费重放。
- 静态检查失败不占执行次数；当前实现连续 3 次生成/检查失败就等待人工。
- 已进入执行器的程序，即使规划失败或没有真实运动，也保留为一次尝试。
- 人工回位不占 Agent 的程序尝试次数，单独记录人工干预。
- 暂停、继续、人工复位、进程重启不清零计数。

### 失败与停止

- 程序/规划/感知错误和已知终态下未抓住，提供给 Agent 分析改版。
- 真正控制器故障、失联或动作结果未知，停止后续派发；不自动清故障、恢复控制器或 Home。
- Pause 仅是派发边界，不是急停。
- 重启只加载历史，不继续执行、不重放已生成程序。继续需要人工检查与明确确认。
- AI 的 finish 是“AI 报告完成”；不据此宣称独立验证了物理成功。
- Mock/fixture 的结果始终是 synthetic，不是物理证据。

## 5. 当前实现地图

| 文件 | 作用 |
| --- | --- |
| `robol2l_deploy/cap/experiment.py` | `ExperimentController`：初始记录、8 次计数、复位确认、反馈改版、人工回位、暂停/重启、PRE/POST 记录、机器退回计数 |
| `robol2l_deploy/cap/session.py` | 共用的 `decision(value, extra=())`。`extra` 为空时与原行为完全一致，CaP 仍拒绝任何多余键 |
| `robol2l_deploy/cap/experiment_models.py` | 具名模型配置、迁移、持久化、`delete()`、OpenAI/Claude 请求协议，复用已有 Codex 接口 |
| `robol2l_deploy/web.py` | 实验 HTTP 路由（含 `delete-profile`）、配置接口、图像接口、与人工控制/旧 CaP 的互斥 |
| `robol2l_deploy/web/index.html` | 导航第三栏“实机实验”：hero（现在轮到谁 + 流程图）、操作卡、版本记录、初始参照、干预时间线、模型配置 |
| `robol2l_deploy/web/experiment.js` | SVG 流程图、状态→节点映射、版本时间线、八格进度、具名配置增删改 |
| `robol2l_deploy/web/cap-chat.js` | 导出 `window.capRender`（`el`/`fold`/`pretty`/`errorText`/`feedbackBody`），实验面板复用同一套执行轨迹渲染；CaP 行为不变 |
| `robol2l_deploy/web/style.css` | 实验面板与流程图样式。注意服务端 CSP 为 `style-src 'self'`：**不要用内联 style 属性**，否则被浏览器拦掉 |
| `franka_player/server.py` | 为实验传入持久共享根目录 |
| `tests/test_experiment_pipeline.py` | 软件与 HTTP 测试 |
| `docs/single-task-experiment.md` | 使用说明与软件验证边界 |
| `.gitignore` | 排除 `experiment-model-settings.json` |

执行通路复用：`cap/program.py` → 隔离 worker / ASPIRE ProgramExecutor → 公共 API → 当前 Runtime。
没有新增另一套机械臂控制器，没有允许模型任意访问宿主 shell、文件或网络。
不要把早期 `franka_cap.CapSDK` / `def run(api)` 入口当成当前面板的动作通路。

### 实际状态与调用顺序

主要状态：`idle`、`capturing`、`waiting_reset`、`observing`、`generating`、`executing`、
`feedback`、`reviewing`、`returning`、`paused`、`interrupted`、`waiting_operator`、`error`、
`completed`、`exhausted`、`stopped`。

- `start()`：验证配置 → 建立会话 → 保存初始观测 → `waiting_reset`，无任务动作。
- `confirm_reset()`：校验 session、当前次数和明确确认，记录干预，读取新观测。
- 每轮在人工确认复位后读取新观测并重新生成程序；不派发 review 阶段的草稿。
- `_cycle()`：撤销遗留动作权限 → 新观测 → 模型写码 → AST/编译检查通过 → Runtime 授权当前执行段 → 预先记次数 → 执行 → 保存反馈并撤销动作权限 → 新观测 → 模型 review。
- review 返回 `program`：仅记录 POST 和再试意图，丢弃草稿并等待复位，`pending` 保持 `None`；`assist`：等待人工；`finish`：记录 AI 完成判断。
- `expected_attempt` 防止上一轮的重复确认请求误启动下一版。
- `return_to_initial()` 只在等待状态、人工明确触发后，通过公开规划/执行 API 回位。
- 进行中的实验排斥另一个 CaP 任务；运行时排斥人工操作，等待复位时可用现有人工控制。

### 流程图与实现的差异：优化时务必注意

2026-11-19 面板重构后的状态。

1. **时序已统一：** 八轮都是「人工确认复位 → 读取新观测 → 写码 → 机器检查通过 → Runtime 授权执行」。
   原先 review 阶段预生成的 `pending` 程序**已不再派发**：它是对着上一版失败现场写的，
   与“先复位再写码”冲突。现在 review 只记录 POST 与“要不要再来一版”，
   `state['pending']` 保留键但恒为 `None`。不要再把它改回去直接派发。
2. **PRE-A / PRE-B / POST：** 已提升为独立的可选字符串字段，由
   `decision(value, extra=('pre_a','pre_b','post'))` 校验，存到 `versions[]` 条目并分区展示。
   **仍然是可选的**：模型不写就显示“模型未提供此项记录”，不占校验重试、不卡住实验。
   这**不是** main 那种强制记录门禁或哈希链，不要这样宣称。
3. **初始回位：** 已提供独立人工按钮；完整场景恢复仍由人确认，没有自动物体摆放或视觉复位认证。
4. **动态流程图：** 已重写为手绘 SVG，1:1 对应上面的 mermaid：19 个节点、4 个判断菱形、
   是/否 分支、GATE 否 回路、WAIT 旁路、NEXT→RESET 回路、开始与结束端点齐备。
   轮询只切 class 不重排。人工节点用琥珀色加 ✋ 标记，机器节点用品牌青。
   图接近容器高度时**不自动滚动**（`scrollToActive` 的 overflow 阈值），
   否则会把“开始”端点顶出视野——用户早先正是抱怨过“图连开始都没有”。
5. **完成判定：** 当前独立物理任务成功字段不会因 AI finish 自动变真，没有新物理验收器。
   Mock 下已实测：AI finish 后 `physical_task_success` 仍为 `false`。
6. **机器退回计数：** `state['gate']` 记录当前生成/复盘阶段被静态检查退回的次数，
   版本条目上留 `rejected`。前端据此点亮 GATE 的“否”回路。

## 6. 具名模型配置与凭据例外

用户明确要求：

> 可以保留默认的api配置（明文存储就行，不要临时记录，我要求每次都能记住，base url，api）

这覆盖了此前 AGENTS.md 对**本次实验模型配置功能**的“只读环境变量、不落盘”要求。
AGENTS.md 本身未被改写；这是用户在本会话中的明确任务级例外，不应扩展到其他凭据或日志。

当前支持：

- Codex 额度：复用现有本机 ChatGPT 登录，不自动降级/切换到付费 API。
- API：OpenAI-compatible Chat Completions、Claude Messages。
- 多套具名配置，同一提供商可保存多个账号/代理地址；新增、重命名、选择后保存为默认。
- 每套独立保存名称、稳定 ID、提供商、Base URL、模型、思考深度和 key；名称需唯一。
- 旧双提供商配置迁移为 OpenAI / Claude 默认配置，保留已有 key。
- key 输入留空保留旧值，清除需明确勾选。
- 删除整套配置已实现：面板二次确认，服务端校验 `confirmed is True`、不能删最后一套、
  删当前生效的那套必须同时给出接替的 `profile_id`。删除事件只记录脱敏后的配置列表。
- `experiment-model-settings.json` 以 0600 权限原子保存，被 gitignore 排除。
- 页面/API 只返回 key 是否已保存；实验记录和审计事件不写 key，模型输入不带 key。
- API 请求不跟随重定向，错误反馈不回显服务商响应体或认证头。
- 新增配置不复制别的配置的 key。运行中的实验禁止修改模型设置。

launcher 管理模式下使用共享数据根目录，跨设备服务重启保留；独立服务使用 `--data-dir`。
不要把 `.test-temp/experiment-ui` 中的软件验证配置当成真实默认账号配置。

## 6b. 2026-11-19 面板重构后的软件验证

```sh
.venv/bin/python -m unittest tests.test_experiment_pipeline -v   # 23 项通过
```

新增覆盖：复盘草稿不被派发且每版源码都来自确认后的 generate 阶段、PRE/PRE-B/POST
写入版本条目、记录缺失时不卡流程、机器退回计数、配置删除的确认/最后一套/接替校验、
删除路由在实验进行中被拒且审计事件不含 key。

纯 Mock 浏览器实测（`--hardware-mock`，FeedbackFixture）：开始 → 冻结初始状态且
`executions` 为 0 → 确认复位 → v00 TypeError（红格）→ 再确认 → v01 完成（绿格）→
`completed`，而 `physical_task_success` 仍为 `false`。流程图 19 节点 / 22 条边渲染正确，
人工门禁停在 CONFIRM 菱形。配置新增（provider 切换自动换 Base URL）、删除、
服务端拒绝自删当前生效配置与未确认删除，均已实测。

**没有启动真机，没有调用在线模型，没有消耗 Codex/API 推理额度。**

## 7. 更早一轮的软件验证及限制

2026-11-19 执行下列相关测试组合，**32 项通过**：

```sh
cd /home/solution/RoboL2L-Franka-single-arm-player
.venv/bin/python -m unittest \
  tests.test_experiment_pipeline \
  tests.test_cap_continuation \
  tests.test_shared_model_settings \
  tests.test_codex_model \
  tests.test_operator_panel.PanelHttpTests -v
```

随后增加配置保存审计事件，重新执行 `tests.test_experiment_pipeline.ExperimentHTTPTests`，2 项通过，
包括确认日志不含测试 key。Python 编译检查、JS 语法检查和 `git diff --check` 通过。

覆盖重点：初始快照无运动、人工复位门禁、8 次上限、第 8 次仍能完成评估、重复确认拒绝、
真实隔离执行器报错后改版、人工回位不动夹爪且不占次数、暂停不派发、重启不重放、
控制器故障不可由确认清除、具名配置新增/重命名/选择/迁移/隔离、两种 API 模拟响应、HTTP 访问控制。

浏览器用以下**纯 Mock** 服务进行了交互验证：

```sh
.venv/bin/python -m franka_player.server \
  --hardware-mock --port 8876 --data-dir .test-temp/experiment-ui
```

地址：`http://127.0.0.1:8876/hardware#experiment-panel`。
验证过开始 → 保存初始图像 → 确认 → v00 TypeError → 返回修改建议 → 再确认 → v01 完成，
界面为 `2 / 8 · Mock`，流程图高亮结束；并验证了新增与重命名 Claude 配置。
是否仍在监听需接手时检查，不要盲目再开同一端口。

**没有启动真机，没有调用在线模型，没有消耗 Codex/API 推理额度。**
现有真机服务未重启；源码改造不等于已在运行中的旧真机服务加载新后端。
软件测试通过不代表真实 FR3 抓放成功或控制链路已完成物理验收。

曾尝试更广的旧测试组合：沙箱下 localhost 绑定失败，改为允许本地监听后相关 HTTP 测试通过。
另有旧断言与分支此前已修改的行为不一致，例如 go_home 支持范围、精度/固定资源上限等；
一个旧程序资源测试长时间不结束，该次广泛运行被中止。没有宣称全量测试通过，
也没有为使旧断言通过而恢复已删除的控制限制。

## 8. 下一位智能体的建议工作顺序

第 1、2、4、5、6 项已在 2026-11-19 的面板重构中处理，见第 3 节与第 5 节。剩余复核项：

1. 审查状态机并发、暂停/重启、动作授权撤销、异常终态、人工操作互斥和确认请求幂等性。
2. 核对归档、完整 RGB-D 观测引用、模型配置迁移和脱敏；不要把测试 key 或真实 key 放入交接文档。
3. 流程图的「已走过」语义是**按当前这一版的本轮计算**的（循环图里这是唯一诚实的说法）：
   前奏 4 个节点在会话存在后恒为已走过，循环内每版重新开始。若要改成累计语义，先想清楚
   第 2 版时 v00 的节点算不算走过，别让它变成误导。
4. 用户提到代码检查「可以学习 aspire 的方式，或者交给 franky 自检查」，但同时说没有明显
   错误时直接运行也可以。**本次没有实现派发前的可达性预检/干跑**，现有机器检查只有
   AST 校验 + 编译 + 三次回弹，可达性失败是执行中由 `plan_motion` 反馈给 Agent 的。
   要加预检需单独确认范围，别当成已承诺的功能。
5. 继续只做软件验证。任何物理实验、设备动作或付费在线验证都应遵守用户后续明确授权范围。

## 9. 工作区保护

开始本任务前，实机仓库已有大量未提交修改及未跟踪文件，`robol2l_deploy/`、`cap_harness/`
等目录本来就属于未跟踪工作内容。此次也没有创建提交。
不要通过 git reset/clean 或整目录覆盖来“整理”工作区，不要把所有未跟踪内容误认成本次新增。
保留用户已有工作，基于实际差异和本文列出的文件继续增量优化。

## 2026-11-19 授权时序澄清

写码与复盘前运动授权关闭；该状态不等于缺少开始实验时的人类任务授权。
模型提示词和结构化上下文明确区分两者：先生成，AST/编译通过，再由宿主经 Runtime
授权当前执行段，执行完撤销后复盘。禁止因正常关闭标志反复请求人工使能；真实故障、
暂停、失联和目标歧义仍保留。每轮写码前主动撤销可能遗留的人工操作授权。
没有新增人工代码审批，没有启动物理实验。

## 2026-11-19 协助请求门禁

正常撤销运动授权不能成为人工授权请求。实验专用输出新增字符串字段
`assist_type` / `assist_evidence`（Codex schema 同步）；只有带具体依据的现场干预、
任务澄清、能力不可用和模型配置问题允许成为 assist。无效协助请求退回模型，独立记录
`assistance_validation`；重试耗尽为 `model_assistance_protocol_error`，不是机器代码检查失败。
模型对物理事实的描述仍非独立验证，不能凭此宣称安全。代码错误应交给 Agent 修复，
下一版仍从正常复位确认开始。复盘期间发生的新故障或暂停优先于模型完成/继续判断。
42 项 Mock/软件测试通过；未重启实机服务、未启动物理实验。
