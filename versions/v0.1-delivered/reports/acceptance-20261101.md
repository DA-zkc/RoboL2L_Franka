# RoboL2L Actor 首版验收

**实现完成；真实仿真开发冒烟通过。** 单个新建的 Astra-high Actor 从空白任务经验开始，自主编写、分析和修订 CaP，最后提交的完整程序在 `libero_goal_swap:8`（`put_the_bowl_on_the_plate`）、`seeded` 初始化、开发 seeds `[51, 52]` 上完成冻结后的 **2/2** 验证。

| 验收维度 | 实际结论 |
|---|---|
| 工程运行 | 原生宿主 Astra-high、真实图片输入、同一 Actor 连续轮次、隔离 Python 分析、CaP、公共工具反馈、硬物理预算及日志连通；19 项测试通过。运行中一次空闲 Runner 退出经显式恢复，详情见下文。 |
| 任务完成 | Actor 选定的同一冻结完整程序在两个标准初态均 `program_ok=true` 且 `task_success=true`，各消耗 581、575 ticks。 |
| 学习机制 | 实际观察到“未知/失败证据 → 自主选择尝试或分析 → 更新估计/程序 → 后续行为改变”。没有注入错误或旧任务经验。尚不能据此声称主动试验设计优于普通反馈修复、Meta 效果或跨任务泛化。 |

原始验收：[最终验证](/home/solution/RoboL2L/runs/smoke-20261101-actor-v1/validation.json)、[Actor 自述与证据链](/home/solution/RoboL2L/runs/smoke-20261101-actor-v1/workspace/findings.md)、[完整费用明细](/home/solution/RoboL2L/runs/smoke-20261101-actor-v1/final-cost.json)。

## 实际模型与输入

通过 Codex Desktop 原生 `spawn_agent` 派发，`fork_turns=none`、`model=gpt-6-astra`、`reasoning_effort=high`，任务内始终为 `/root/actor_smoke_v1`。实际会话上下文与派发参数一致，宿主版本为 `0.165.0-alpha.1.2`；没有 app-server、API 后端或模型降级。

派发与身份可查 [宿主回执](/home/solution/RoboL2L/runs/smoke-20261101-actor-v1/host.json) 和 [原生调用核对](/home/solution/RoboL2L/runs/smoke-20261101-actor-v1/host-dispatch-verification.json)。提前完成的只读图片/数值检查在同一工程检查 Agent 中读出图片数字并在后续轮次计算结果，保存了实际 image 内容块的 [工具审计](/home/solution/RoboL2L/runs/engineering/model-check/tool-audit.json)。实验 Actor 另起新上下文，未继承该检查会话。

Actor 只获得冻结的英文 prompt、公共 API/控制契约、任务/预算配置，初始经验为空，`meta_guidance=null`。没有加载 ASPIRE/RATs 的已训练技能、历史程序或任务经验；宿主只转交 Actor 已写好的请求与实际回执，没有设计任务试验或修改任务程序。公开观测与特权信息的边界见 [接口清单](/home/solution/RoboL2L/docs/information-boundary.md)。宿主访问约束仍属于共享账户下的指令与审计；不宣称整个宿主具备 OS 强隔离。

## 观察到的学习

| 当时的问题与自主选择 | 真实反馈 | 实际后续变化 |
|---|---|---|
| 不知道初始目标几何及抓取候选是否可用；先获取 RGB-D 定位和候选 | 初始 top-down 选择返回 `None`，而目标点云可用 | Actor 自己编写边缘抓取程序；后续完成提起。 |
| 下降未满足容差；先处理测得的位置误差 | 约 9 mm 残差，程序在闭爪前提前返回 | 增加受限的关节修正与实测位置判断，随后完成抓取。 |
| 图像显示碗已抬起，但高度判据不支持；选择离线分析已有证据 | 自编脚本检查真实掩码和点云，发现少量背景点；裁剪保留 2301 点中的 2283 点 | 将手部相对空间裁剪用于后续提起判断和放置偏移估计，越过此前的错误提前返回。 |
| 大角度转动超时；检查位置、朝向和速度结果 | 位置已到达而朝向仍未收敛，不能唯一归因于碰撞 | 完整程序改为高处三段 30° 旋转；两个开发 seeds 均完成任务，并在锁定验证中复现。 |

逐次回执和程序 diff 保存在本次 run。`attempt08` 的现场续作成功没有直接被当成完整程序能力；Actor 重新编写从初态运行的候选，`attempt09` 失败后修订为 `full_v2.py`，`attempt10/11` 成功后才提交。

第一轮显式 probe 主要是感知获取，其 10 个物理 ticks 全部来自 reset 稳定动作。本次没有充分检验独立的额外物理辨识试验；后续任务可检验这种能力，不能把本次的 probe 标签本身当成创新效果证据。普通执行获得的信息没有额外扣 probe。

## 成本与程序

| 实际费用 | 学习 | 最终验证 | 总计 |
|---|---:|---:|---:|
| attempts | 11 | 2 | 13 |
| episodes / 完成 resets | 4 / 4 | 2 / 2 | 6 / 6 |
| 真实 ticks | 2156 | 1156 | 3312 |
| reset 稳定 ticks | 40 | 20 | 60 |
| extra-probe ticks / 涉及 episodes | 10 / 1 | 0 / 0 | 10 / 1 |

全部 ticks 已确认，不确定 ticks 为 0；稳定动作占 **1.81%**。准备运行到验证完成约 **13.8 分钟**，包含宿主转交和恢复时间。最终模型累计 **89 次响应、6,209,626 输入 tokens（其中缓存 6,126,848）、20,932 输出 tokens（其中 reasoning 3,669）**；reasoning 已包含在输出中，不重复加总。验证回执中的模型快照早于末尾报告，最终统计以 `final-cost.json` / `usage.json` 为准。

本次未触发总预算、模型预算或 episode horizon。学习用了 6 个可用学习 episodes 中的 4 个；第一现场累计 833 ticks，完整程序 581/575 ticks 均低于 1000 的上限。不能从本次推断这些预算对其他任务充分。

提交源码：[full_v2.py](/home/solution/RoboL2L/runs/smoke-20261101-actor-v1/workspace/code/full_v2.py)。只依赖公共工具/构造器和 `math`，无辅助文件、知识文件或上一轮精确坐标；从新观测重新获取目标和抓取偏移。

冻结 bundle SHA-256：`fd3d9e1f01c02bf27e27920479380a5ab6a55816ae20cebaf7e393f810e3a1e7`。提交后未改版。验证时核对了输入、配置、运行源码、事件链、公开回执、775 个证据文件和 bundle 一致性，见 [完整性核对](/home/solution/RoboL2L/runs/smoke-20261101-actor-v1/integrity-at-validation.json)。

这是开发验证，没有独立 held-out 评价。环境在开夹爪过程中已返回任务终止/成功，因此没有观测到完整张开后的退回动作和长时间静置稳定性。目标形状、拥挤程度、其他 seeds 和现实迁移均未验证。

## 工程检查与交付版本

工程检查费用与学习预算分开：两次模拟器初始化检查共 11 ticks（一次包装错误在物理推进前失败；修正后 10 个稳定 ticks 加 1 个 hold tick）；只读模型检查用了 8 次响应、669 输出 tokens。GPU 与 SAM3、Contact-GraspNet、PyRoki、cuRobo 的最小真实计算检查通过，见 [provider 检查](/home/solution/RoboL2L/runs/engineering/provider-check-r2.json) 和 [短程序检查](/home/solution/RoboL2L/runs/engineering/simulator-check-r2/engineering-result.json)。最初失败的检查记录也保留，没有升级依赖或重启共享服务。

冒烟中，空闲 Runner 的父进程以 143 退出，原因未确认；没有在途物理操作。宿主只清理了经 PID/命令核对的本运行孤立 worker，保持 833 ticks 与全部回执，重启同一冻结运行；旧现场知识适用性过期，Actor 原本已请求的标准 reset 正常继续。该干预是基础设施恢复，不是任务策略干预。

实验结束后补了 SIGTERM 清理、引擎就绪握手和无用管道端关闭，解决孤立 worker 占锁与启动时序问题；新增真实子进程终止/重启测试，交付版 **19 项测试全部通过**。未重跑整次自主学习。该改动不涉及 Actor prompt、任务程序、预算或机器人控制，且没有回写原实验记录。原运行源码、后续差异和测试声明分别保存在 [源码快照清单](/home/solution/RoboL2L/runs/smoke-20261101-actor-v1/runtime-source-snapshot.json)、[生命周期 diff](/home/solution/RoboL2L/runs/smoke-20261101-actor-v1/post-run-lifecycle.diff) 和 [交付维护记录](/home/solution/RoboL2L/runs/smoke-20261101-actor-v1/delivery-maintenance.json)。

运行已正常关闭，无遗留 Actor Runner/CaP worker。后续任务按 [README](/home/solution/RoboL2L/README.md) 新建配置和 run，保留同一 Actor 核心逻辑；不要复用本次任务经验作为新的空白 baseline。
