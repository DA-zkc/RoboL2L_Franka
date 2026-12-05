# Franka 控制台接管和“操作未完成”复核

核对北京时间 2026-12-04 18:00 至 2026-12-05 00:38:47 的既有记录，并用当前工作区代码做离线回放。调查未访问 Desk、libfranka 或现有控制台 API，未改服务源码、页面或配置，也未重载服务。此前的 FCI 激活读回调查见 [FCI 晚间报告](2026-12-04-fci.md)。

## 实际发生的三类失败

- **控制权申请确实会失败。** 13 次显式“获取控制权”回执中，9 次通过，2 次约 30 秒超时，1 次 Desk 拒绝，1 次结果未知。另有 22:15:36 的组合操作，设备已经处于 Execution，模式读回成功但未持有控制权。启用 FCI 前的接管等待 30.16 秒超时，FCI 为 unknown，激活命令没有发出。22:42:19 的接管结果未知无法证明另一会话持有令牌，日志也无法重建当时持有方是否看见或点击了 Grant。
- **夹爪作业也会被呈现为泛化的失败。** 00:12:42、00:13:03、00:13:07 三条真实作业都记录了 completed、result.ok=false、dispatch=not_sent 和错误 gripper execution failed: Net Exception。completed 指作业函数返回。该时段没有对应的夹爪派发事件。将留存作业送入当前前端 acceptJob，实际显示“设备网络连接中断，请重新连接；不会重发动作”，没有显示本次指令未发送。浏览器屏幕历史未保存，无法逐次归因用户见过的每一条“操作未完成”字样。
- **连接入口本身曾启动失败。** 00:36:16 启动器开始停止。00:38:05 至 00:38:34 用户 systemd 单元留下十条启动失败记录。日志指明有两个 Python 进程留在该服务的控制组里，当前 KillMode=mixed 和 SendSIGKILL=no 组合阻止服务重新启动。00:38:37 启动成功，00:38:47 新会话留有完整观测回执。现有记录没有证明这两个进程持有 Desk 令牌。本次调查没有发起这些服务操作，观测成功也不能代替控制权回执。

## 当前源码仍可复现的问题

| 位置 | 离线核对结果 | 修正方向 |
|---|---|---|
| DeskControl.control_status | 安装的 franky.Desk.has_control 在本地有令牌 ID 时调用一次远端 GET。应用随后再 GET 持有者信息。模拟两读之间交接，函数返回 has_control=true、control_status=this_session，但持有者来自另一会话。第二读异常时还可能沿用第一读的 true。 | 用同一份远端令牌状态同时推导持有者和本会话身份。无法验证时显示未知。标识和令牌不得回传到界面或日志。 |
| DeskControl.operate 和 request_control | Execution、FCI、确认恢复或解锁等步骤可以包含隐式接管。以 FCI 为例，模拟交接应答丢失，程序保留内部不确定标记，却向界面返回连接或状态查询失败、command_sent=false；这个字段只反映目标指令。模拟人工再点一次，程序又申请令牌，两次都没有发出 FCI 激活。没有观察到自动重发。 | 分别记录接管申请和目标命令，标明未申请、等待、被拒、超时、未知或已核验。回执丢失后先查持有者，只有结果明确后才引导下一步。 |
| StationRuntime.desk_operation、release_desk_control 和设备面板 | 在同一模拟空闲 Runtime 中设置 allow_motion=true，status 和 acquire 都被运动授权门禁拒绝，release 却通过。普通手动夹爪动作成功后可保留这项授权。设备面板禁用条件没有检查该标志。释放页面还将清理成功统一写为“已释放”，即使回执表示本服务原本没有会话或没有令牌。 | 保持现场互锁。显示是哪项运动授权挡住操作，让只读查询、控制权交接和显式撤权各有明确含义。释放完成后区分“本令牌已释放”“本服务未持有”和“其他会话仍持有”。 |
| 夹爪公共 API、作业回执和 acceptJob | 公共 API 会将派发前抛出的异常包装成 execution_failed 结果，作业因此正常返回 completed。当前前端只有同时看到 status=failed 和 dispatch=not_sent 时才显示“夹爪指令未发送”。这个缺口已用当晚三条作业中的原始回执回放确认。 | 使用 dispatch 与 result.ok 联判。派发前失败明确显示未发送，派发后缺回执明确显示结果未知，原始设备错误另行保留。 |
| HarnessLauncher.connect 和连接入口 | 模拟同一 Runtime 拒绝更新凭据并返回 desk_control_release_failed，启动器丢弃具体错误，改为 desk_credentials_update_failed_reload_runtime，界面随即建议重载。 | 向界面传递允许公开的具体错误类别。忙、凭据更新失败、控制权释放未确认应有各自的处理信息；这些结果本身不能作为重载依据。 |

当前 franky API v1 的接管请求会等待原持有方交还控制权。该实现的 force 参数不会绕过设备交接。正常情况下控制令牌按进程保存在内存里；获取令牌、启用 FCI、读取机器人状态、动作派发和机械结果是不同步骤。安装的旧固件兼容分支可以退回按用户名估计归属，这不能证明同名会话的身份。没有证据表明本次现场走了这个兼容分支。

**建议的处理顺序**是先把“谁持有控制权”“哪一步失败”“目标命令有没有发出”三项写清，再统一前后端门禁，保留释放不确定时的保护。这里是诊断结果，没有部署上述改动。

## 证据和检查范围

- 实机操作证据来自 .franka-player/panel/sessions 下 8e77aba7、05746d38、928d9f63 等目录的 hardware/events.jsonl 和 hardware/jobs.json。00:38 的新观测来自 dbc7ecef 目录。服务停启事实来自用户级 robol2l-launcher.service 日志。
- 核对了 robol2l_deploy/adapters/desk.py、runtime.py、operator.py、launcher.py、web/app.js、web/experiment.js、web/launcher.js、cap_harness/api.py 及实际安装的 franky/desk.py。未将工作区源码存在的缺陷描述为每一次现场失败的既定原因。
- 46 项现有 Desk、解锁和会话关闭单元测试通过。另在隔离的假设备、假 HTTP 回执和前端虚拟环境中核验了上表路径。没有进行真机复测，旧浏览器缓存或现场固件中不可见的内部状态不在离线验证范围内。
