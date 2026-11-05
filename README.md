# RoboL2L Actor

一个通过 Code-as-Policy 学习机器人任务的 Actor：

**理解任务与暂定学习计划 → 自主选择探索或执行 → 实际反馈 → 更新知识与程序 → 继续尝试或结束。**

核心问题是：*Learn not just from trial and error, but how to design trials that reveal what the robot needs to know.*

另有独立的 **Player**：官方 ASPIRE worker 之上的分析记录层（PRE-A / PRE-B / POST、两道强制门、任务反思），与下面的 Actor 互不依赖。见 [docs/player-design.md](docs/player-design.md)。

首版沿用 Codex Desktop 宿主的订阅 Agent，明确配置 `gpt-6-astra / high`。Python 包只负责确定性执行、预算和记录，不实现另一套模型平台。每个任务使用全新 Agent，任务内保持同一会话。所有运行时 prompts 均为英文。

首轮真实仿真已完成：`libero_goal_swap:8` 在冻结程序后通过 seeds `[51, 52]` 的 2/2 开发验证；13 次 attempts、6 个 episodes、3312 ticks。交付版 19 项测试通过。证据、学习过程、运行恢复及适用限制见 [验收报告](/home/solution/RoboL2L/reports/acceptance-20261101.md)。这不是独立测试或跨任务泛化成绩。

## Assistant Coach 交接

`acv/` 在上述 Player 外层提供 **P → AC → 新 P** 的来源封存和经验交接，使用 Player 现有账本与 `dispatch --note` 接口。五版 AC prompt 均保留，当前默认第三版；第二个 Player 只新增 strategic / tactical 两段经验，不继承基线程序。此入口只准备提示词、审计已有记录，不自动运行模型、仿真或额外验证。见 [AC 框架说明](acv/README.md)。

## 运行

当前接入 `/home/solution/ASPIRE` 的既有 LIBERO 环境；参考仓库保持只读。无需升级驱动、安装模型或重启共享服务。

```bash
cd /home/solution/RoboL2L
/home/solution/ASPIRE/.venv-libero/bin/python -m actor doctor \
  --config /home/solution/RoboL2L/configs/smoke.json \
  --output /home/solution/RoboL2L/runs/engineering/preflight.json

/home/solution/ASPIRE/.venv-libero/bin/python -m actor prepare \
  --config /home/solution/RoboL2L/configs/smoke.json \
  --root /home/solution/RoboL2L/runs/my-first-run

/home/solution/ASPIRE/.venv-libero/bin/python -m actor serve \
  --root /home/solution/RoboL2L/runs/my-first-run
```

`serve` 常驻持有环境；宿主在另一个命令通道转交请求。受限桌面环境中，GPU、localhost 和 namespace 检查可能需要正常的宿主执行许可；不要把权限拒绝解释为服务不可用。

在 Codex Desktop 宿主调用原生派发工具：

```json
{
  "task_name": "actor_my_first_run",
  "fork_turns": "none",
  "model": "gpt-6-astra",
  "reasoning_effort": "high",
  "message": "Your only allowed input/workspace is /home/solution/RoboL2L/runs/my-first-run/workspace. Read input/dispatch.md and its explicitly listed inputs. Follow that protocol, autonomously learn the assigned robot task, and send request-file paths to /root. Do not read other runs, reference repositories, credentials, host session logs or historical skills."
}
```

这段 JSON 是宿主工具参数，不能当作 Python 模型 API。保存真实派发调用 ID，并绑定实际子会话记录；不能用模板值冒充回执。

```bash
/home/solution/ASPIRE/.venv-libero/bin/python -m actor bind \
  --root /home/solution/RoboL2L/runs/my-first-run \
  --agent /root/actor_my_first_run --native-call-id ACTUAL_NATIVE_CALL_ID

/home/solution/ASPIRE/.venv-libero/bin/python -m actor call \
  --root /home/solution/RoboL2L/runs/my-first-run \
  --file /home/solution/RoboL2L/runs/my-first-run/workspace/requests/REQUEST.json

/home/solution/ASPIRE/.venv-libero/bin/python -m actor usage --root /home/solution/RoboL2L/runs/my-first-run
/home/solution/ASPIRE/.venv-libero/bin/python -m actor check --root /home/solution/RoboL2L/runs/my-first-run
/home/solution/ASPIRE/.venv-libero/bin/python -m actor shutdown --root /home/solution/RoboL2L/runs/my-first-run
```

宿主只转交 Actor 已写好的请求和实际回执，不为其设计试验或修改解法。Actor 能编辑自己的代码、查看实际图片，并请求隔离的普通 Python 分析。请求格式见运行时 `input/runner.md`。`learn` 提供初始学习计划，并在重要结果后更新知识；物理调用可自由选择 `run`、`observe`、`reset`，没有强制探索阶段。

宿主持续监督 `usage` 与时间上限；达到阈值时用原生 `interrupt_agent` 停止该 Actor。Runner 在每个物理请求前刷新真实用量并拒绝超额学习请求。订阅用量是响应完成后的统计，最后一个在途响应可能超过 token 阈值；不宣称逐 token 硬限制。独立 Python CLI 不能直接终止桌面宿主的模型，因此这项宿主职责不可省略。

## 最小设计

- Actor 拥有学习计划、试验选择、分析、程序修改和经验判断；Runner 不包含规划器、批评者或策略排名器。
- ASPIRE 提供 `CapApi`、`ProgramExecutor`、仿真 adapter、感知/IK/规划/控制和原始 Recorder。真实 `env.step` 外包装计入包括 reset 稳定动作在内的消耗。
- 每个 CaP attempt 使用新的受限 Python 子进程，公共工具经 Runner 代理执行。环境可以持续，Python 局部变量不持续。辅助代码和 JSON 知识依赖显式打包。
- 离线分析采用普通 Python、NumPy、SciPy、PIL；`bwrap` 只挂本任务工作区与 Python 运行时，公开输入、证据、回执只读，无宿主网络、GPU、模拟器或凭据。
- 原始 Recorder 留在 Runner 目录。公开证据包含真实 RGB-D/数组、关键阶段调用、hash、场景版本与 ticks。不是把私有原始日志整个开放给 Actor。
- 源码、输入与配置固定到本次运行；更改后必须新建 run。公开证据及事件链被修改会使校验失败。

宿主 Agent 本身仍共享用户环境，工作区访问限制依赖宿主规则和审计；子进程边界不代表整个宿主获得了 OS 级强隔离。禁止绕过 Runner，而不是禁止 Actor 编程。

## 知识、程序与经验

任务经验从空白开始。只提供从公共 API 和契约生成的说明，不加载 ASPIRE/RATs 的旧技能、程序解法、失败经验或训练总结。主要借鉴 ASPIRE 的调试流程和经验形式；RATs 仅作反馈组织参考，没有运行时依赖。

观测、仿真标定、评分和历史经验的具体边界见 [接口信息清单](/home/solution/RoboL2L/docs/information-boundary.md)。

学习状态包括观测、估计、假设和未知，以及条件与证据。reset 使场景判断和条件适用性待复核，保留证据历史与任务经验。Actor 可以从一次失败得到有用信息，也可以只修复明确的程序错误。经验是否有效，要看它是否改变后续行为及结果。

提交由 Actor 决定。程序和依赖锁定后，从标准初态进行配置中的最终开发验证。验证不能替换候选；新的改进阶段须另行记录。默认没有独立测试协议，不输出 held-out 成绩；独立评测需另行指定隔离的评价协议和成本，不向当前学习 Agent 回传。

## 预算

`normal` 执行只计总成本，即使同时获得信息；明确额外安排的 `extra_probe` 才计 probe 子账。`execute/probe/mixed` 只是用途标签。同一 episode 内可有多个 attempt，额外探测不强制 reset。probe 耗尽后允许正常执行与修复。

| 配置 | smoke | development |
|---|---:|---:|
| 总 episodes / ticks | 8 / 8,000 | 64 / 60,000 |
| 每 episode 真实 ticks | 1,000 | 1,000 |
| 最终开发验证预留 | 2 / 2,000 | 2 / 2,000 |
| probe episodes / ticks | 2 / 1,000 | 12 / 12,000 |
| 模型响应 / 输出 tokens 阈值 | 120 / 60,000 | 160 / 80,000 |
| 累计输入 tokens，含缓存 | 15M | 20M |
| 总时间上限 | 90 分钟 | 120 分钟 |

smoke 只有 6 个学习 episodes。每次 reset 的稳定动作也包含在 1000 ticks 内。物理费用在 native step 前持久预留，返回后确认；中断时的未决一步保留为最多 1 tick 的不确定消耗。恢复不自动重跑，也不冒称保留丢失的现场。

预算量级参考本地官方 ASPIRE 复现的单 Actor 汇总：成功样本 7 版×15 dev seeds、31,178 recorded ticks、104 次响应、45,280 输出 tokens、约 38 分钟。该样本使用 xhigh 和旧技能库，旧计数还漏掉部分 reset 成本；因此它只是工程量级依据，不是新 Actor 的公平对照或最低充分预算。历史内容不进入 Actor 输入。

可复核的用量与来源保存在 [预算校准记录](/home/solution/RoboL2L/docs/budget-calibration-evidence.json)。累计输入包含缓存；reasoning 是输出的子集，不重复相加。

## 验收与记录

```bash
cd /home/solution/RoboL2L
/home/solution/ASPIRE/.venv-libero/bin/python -m unittest discover -s tests -v
```

执行边界测试需要允许创建本机 user/network namespace；其数据是人工 fixture，不能证明机器人学习有效。

每个 run 保存冻结输入、学习状态、程序版本、请求/回执、原始与公开证据、预算和实际模型用量。报告分别说明工程连通、任务完成和学习机制。2/2 仅代表该开发任务通过；直接成功可以没有探索机制证据，任务失败也可以出现有效的反馈利用。报告 attempts、episodes、resets、ticks、稳定动作占比和上限触发情况。

当前适配范围是 LIBERO 和经过 reset 计量审查的 Robosuite 单臂任务。Robosuite 需要它自己的既有虚拟环境；本机 LIBERO 环境不能替代该依赖验证。真实机器人和未经计量审查的双臂任务不在首版范围。

后续任务复制配置后更改 `task` 即可，保留同一套 Actor prompt 和 Runner。例如 LIBERO 更改 `suite/task_id/expected_name`；Robosuite 单臂举例为 `benchmark=robosuite, suite=cube_lifting, task_id=0, expected_name=cube_lifting, init_mode=saved`。每次新实验使用新的 run 和 Actor，会在启动时核对任务名称；不要修改已经冻结的配置。

ASPIRE 代码和生成的 API 文档遵循其上游 Apache-2.0 许可与 NOTICE；此工程不复制其训练产物。

## v0.2.0 / 记录协议 v2

当前核心版本为 `0.2.0`。`versions/v0.1-delivered` 保留前版源码，原冒烟目录不改写；`versions/v0.1-smoke-preservation.json` 提供逐文件校验。`versions/v0.2.0/manifest.json` 冻结本轮源码、英文 prompts、配置和测试。每个新运行自动保存实际执行底座源码快照、输入 prompt/公共 API、配置及 hash。

重要试验通过 `knowledge_refs` 关联已有条目。Runner 将真实回执状态、程序结果与阶段返回记入 `trials`，标记 `pending_review`。反馈必须给出 `assessment`（untested/inconclusive/supported/contradicted/superseded）、理由与证据；关联试验的复核必须引用其回执且不能仍为 untested。遗漏复核会阻止下一次物理尝试。程序正常返回、任务成功和假设成立是不同概念。知识更新完整校验后才提交；日志中的完整提交可在中断后恢复。

reset 只改变场景适用性；历史 assessment、trial 和 evidence 不删除。提交时用 `knowledge_review` 列出所有活跃条目，允许未解决问题。显式关联并不能自动理解所有自然语言矛盾。

离线分析请求需要唯一 `id`。执行脚本和可选 outputs 被快照，stdout/stderr 和输入证据关联形成 `receipts/<id>.json`，可被知识更新引用。共享宿主上的 Actor 文件访问仍是协议与审计边界；CaP/离线脚本有独立进程和受限文件/网络空间。

本轮独立任务配置依次为 `configs/libero-pro-5-v0.2.json`、`configs/libero-pro-0-v0.2.json`、`configs/libero-pro-7-v0.2.json`。三项均为 development 预算、seeded 初始化、seeds 51/52；每项使用新 Astra-high Actor，同一任务持续同一会话。沿用上文 prepare → native spawn_agent → bind → serve → 转交请求流程。工程守卫程序位于 `engineering/`，不进入这些 Actor 的输入或技能。
