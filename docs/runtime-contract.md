# Runtime 与实验协议

## 接口占位

实现一个 factory(config)，接收冻结配置并返回符合 `franka_player.runtime.Runtime` 的对象：

| 方法 | 契约 |
|---|---|
| validate(config) | 只读检查站点参数、传感器、规划器、限位与硬件执行许可。失败抛异常；不能在 validate 中 Home 或运动。 |
| observe() | 返回当前 JSON 观测：时间、frame ID、fresh/stale、单臂/夹爪状态、定位信息；可提供 images=[{name,data_url}]。过期/缺失数据必须明确标记。 |
| act(tool, arguments) | 一次原子、已注册工具调用。只能在完整 schema、坐标、速度/空间边界与碰撞校验通过后执行。返回终态、ok/error、实测误差及物理证据；收到请求的回执不是终态。 |
| close() | 释放当前客户端资源，不隐式 Home、开夹爪或发起新运动；不能当作急停。 |

工具 arguments 使用 `arm="single"`。当前只接收 `cap_move_to_pose(target_pose)` 和 `cap_set_gripper(position=0..1)`。
桥接 Franka/ASPIRE MCP 时，由适配器映射到实际工具；其策略必须拒绝未标定坐标、不支持动作以及绕过规划的请求。
这些接口故意不填关节、相机、TCP、地址与限位参数。面板里的 station 只是标识，适配器负责解析。

## Agent 上下文

system prompt + 任务 + 成功条件 + 冻结 AC/C 经验 + 当前观测（含原生图像内容）+ 最近 24 条交互。
完整历史保存本地；目前没有复杂上下文压缩。大型图像/工具结果需要适配器控制大小。
Agent 返回三种 JSON 决策：act / complete / assist。complete 是 Agent 基于证据的结论，不是独立真值评分。

## 流程与边界

新尝试：ready/terminal → observing → reasoning → acting → verifying → observing。
Agent complete → completed；assist 或动作预算用尽 → waiting_operator。
工具返回失败仍作为证据进入下一轮；接口异常 → error，无自动重试、Home 或复位。
暂停请求 → 当前 observe/模型请求/act 原子调用结束 → paused。在动作前再查一次暂停标记。
恢复 paused 或 waiting_operator 均重新 observe，旧决策不会直接重放。
waiting_operator 恢复必须附人工消息；这记录人的陈述，不自动证明物理摆场正确。
切换/加载实验需要没有正在执行的调用，而且当前没有 suspended task（paused/waiting_operator）；先显式结束。
每个动作预算按本次尝试累计，恢复不会清零。配置修改只能在 worker 已结束时发生，下一次启动/恢复冻结配置。
新尝试保留旧尝试证据，重启保留 interrupted 状态，不自动重启硬件。

## API

GET /api/state, /api/export。
POST /api/experiments (任务定义), /api/select ({id} 或 {next:true}), /api/config。
POST /api/start ({confirmed:true}), /api/pause ({}), /api/resume ({message?}), /api/stop ({})。
写请求须有 X-Console-Request: 1。只允许 loopback Host 和同源 Origin；无公网部署或多租户认证。
接口错误返回 409；没有直接运动 HTTP API。server 只通过受控 controller 使用 runtime。

站点切换须先结束当前暂停/待人工的尝试；模型/API/推理设置可在暂停后修改，继续时记录新配置。
