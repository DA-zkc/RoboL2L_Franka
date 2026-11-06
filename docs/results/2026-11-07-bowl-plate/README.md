# 把碗放到盘子上：15-seed 并行、两轮 AC 实验

实验于 2026-11-07（Asia/Shanghai）结束，运行代码为 `68f05e3f979314cdc2a602a00ac85c66db1379cc`，学习协议为 `full-development-v2`。两轮 V 均为 ACCEPT；同分按较早轮规则选 AC1，仅入本次独立 store。按用户要求在第二轮结束，第三轮、C、TG 均未运行。实验目录中的 `ac3` 保留原计划名称，原始三轮计划与两轮变更凭据均未覆盖。

## 配置与输入

| 项目 | 本次实际配置 |
|---|---|
| 任务 | `libero-pro / libero_goal_swap / task_id=8`，把碗放到盘子上 |
| 模型 | `gpt-6-astra / high` |
| 会话 | baseline、guided-1、guided-2 各自全新 Player；同一个 AC 会话修订两轮 |
| 初始经验 | 三个 Player 使用同一空技能快照；旧任务程序、实验记录和技能均不进入输入 |
| 学习提示 | 三组均有 Initial Learning Plan；guided 额外只接收两段 AC guidance |
| 开发 / unseen | seeds 51–65 / 66–80，每版 15 workers，每 episode 最多 1000 steps |
| 开发预算 | 每组最多八版 `v00–v07`，保留 PRE/POST、冻结程序和成功后消融 |
| 环境 | 独立 ASPIRE 兼容运行时、GPU 3；感知及规划服务并发限制不变 |

## 学习与 unseen

成功数要求 `task_success` 和 `program_ok` 同时为真。V 使用首次完整开发轮全成功所需迭代；较晚消融下降不抹去较早达标记录。

| 组别 | v00 | v01 | v02 | v03 | v04 | v05 | v06 | v07 | 达标迭代 | 选定版本 | unseen |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|
| baseline | 0 | 0 | 0 | 0 | 4 | 15 | 0 | 15 | 6 | v05 | 14/15 |
| AC1 | 0 | 4 | 13 | 15 | 15 | 15 | 9 | 14 | 4 | v03 | 14/15 |
| AC2 | 0 | 4 | 4 | 15 | 15 | 15 | 15 | 15 | 4 | v03 | 14/15 |

![三组学习曲线与 unseen](learning_and_unseen.png)

首次达标开发 episodes 为 90 → 60 → 60；保留成功后的消融后，每组实际均为 120 个开发和 15 个 unseen episodes。两轮始终与同一 baseline 比较，均将首次达标迭代从 6 降为 4；第二轮未进一步改善 V，因此最终选择 AC1。

三组 unseen 都只有 seed 68 失败。公开记录显示碗被带起后放置偏离盘子，感知几何与夹持偏移等解释尚未区分；unseen 后没有修改程序或复测。这是一个任务族的一次对照，不支持跨任务泛化结论。

## AC 两轮经验

[guidance.json](guidance.json)原样保存两轮实际交给 Player 的 strategic / tactical 字符串，作为研究记录，不是新的默认技能库。原始模型响应及其诊断、重建、预测和证据绑定保存在完整归档。

AC1 的战略经验围绕学习依赖安排关注点，分别检查候选可用、选择成功及动作可执行，在已有证据支持后转向下游问题。战术经验通过实际位姿、接触和物体是否跟随，区分运动未到位、接触失败及下游丢失。它不传递 baseline 的成功程序、具体动作参数或场景答案。

AC2 完全保留战略 guidance，只澄清战术中的证据冲突：旋转或遮挡可改变中心估计，未标定的位移阈值不能直接否定可见物体控制，矛盾时保留不确定性并选择有区分力的观察。第二轮没有进一步改善达标迭代或 unseen 成功率。

## 时间、控制步数与预算

| 组别 | 首次达标累计控制步数 | 全部正式控制步数 | 正式启动器累计耗时 | Player 账本跨度 | probe 数 / 控制步数 |
|---|---:|---:|---:|---:|---:|
| baseline | 36,807 | 50,382 | 484.6 秒 | 1,229 秒 | 2 / 0 |
| AC1 | 21,528 | 41,645 | 458.4 秒 | 1,078 秒 | 1 / 0 |
| AC2 | 22,417 | 43,387 | 456.2 秒 | 1,069 秒 | 1 / 0 |

首次达标控制步数包含达标版本；全部正式控制步数包括开发、消融和 unseen，不含 reset settling。账本跨度包含思考与等待，但不覆盖完整模型会话。模型 token 用量没有可靠记录，不作估计。

27 个正式批次均为 15 workers、15 个不同 worker PID、峰值 15 个 episode 重叠；405 个正式 episodes 全部 `program_ok`，没有基础设施中断。官方 batch 累计 1,394.031 秒，每批 45.026–73.621 秒；含启动器开销累计 1,399.2 秒。baseline / AC1 / AC2 实测吞吐分别为 0.2786 / 0.2945 / 0.2959 episodes/秒。不同程序的耗时不能用于声称 4→15 workers 的加速比。

从冻结实验准备到最终入库，流程跨度约 90.8 分钟，排除实现和预检。AC1 / AC2 请求到响应归档分别约 538.7 / 329.8 秒，包括阅读、推理、审阅和传输，不是模型纯推理延迟。

- 本次正式：405 episodes，135,414 控制步；此前运行 150 episodes 保留但排除于本次学习输入，正式累计 555。
- 本次 Player probes：4 episodes、0 控制步，启动器累计 51.8 秒。
- 协调者并发预检：15 episodes、30 控制步，无物体操作，20.304 秒 batch / 20.8736 秒 wall，峰值 GPU 显存 6,039 MiB；原生预检信息不提供给 Player / AC。
- 含历史运行的 probe / 预检累计 36 episodes；注册累计 105 次 reset（此前抽屉 75、本任务既有 30）。本次核验 hash 后复用注册，新增注册 reset 为 0。
- 用户取消第三轮后，本流程正式上限从累计 690 降为 555；取消的 135 episodes 未使用。probe 与注册成本单列，不混入正式预算。

## 校验与归档

Linux 离线套件 227 项：225 通过、2 项 ASPIRE 依赖检查随后单独通过；另有 1 项真实 PlayerAdapter + fake harness 的两轮终止检查通过。最终审计通过，核验三个输入包、相同空技能快照、405 个实际执行程序副本、全部 batch 收据、320 个运行时源码文件及 107 个任务资源文件。原五版 AC prompt 保持不变。

仓库保存可移植的聚合结果，完整证据继续保存在服务器，原实验内容未改写：

```text
/mnt/local_data/agentic-rsi/pengbo/robol2l/experiments/20261106T175740Z-bowl-plate-15w-ac3
```

相对该根目录的位置：

| 内容 | 路径 |
|---|---|
| 三个 Player 的程序和完整日志 | `{baseline,guided-1,guided-2}/libero-pro/libero_goal_swap/task_8/` |
| 正式 / unseen / probe 结果 | 各任务目录 `debug/{initial,attempts,holdout,explore}/` |
| 完整结构化报告 / 审计 | `private/final-report.json` / `private/final-audit.json` |
| 两轮 V | `private/store/branches/bowl-plate-ac3/round-{01,02}/verdict.json` |
| 最终选择 / 入库 | `private/store/branches/bowl-plate-ac3/round-02/{selection,admission}.json` |
| 三轮改两轮的凭据 | `private/store/operator-amendments/fixed-rounds-3-to-2/amendment.json` |
| 完整交付包 / 解包目录 | `private/delivery.tar` / `private/delivery/` |

交付包保存原始报告、AC 响应、选择 / 入库凭据、运行时冻结信息、测试日志、绘图及审计脚本等；完整 episode 日志仍在上述 Player 目录。`delivery.tar` SHA-256：

```text
002a73cf8f60ebc09c667a873c5115825c50b93a6619bc1af59a73c83a218195
```

[provenance.json](provenance.json)记录源提交、运行时、任务注册、输入包、程序和原始报告的 hash。[summary.json](summary.json)保存指标、V 与并发审计摘要；[comparison.csv](comparison.csv)、[development.csv](development.csv)、[unseen.csv](unseen.csv)可直接用于复核，另提供 [SVG](learning_and_unseen.svg)。[checksums.json](checksums.json)覆盖本目录除其自身之外的所有文件。

本次 ASPIRE 的 Python 3.10 math 沙箱兼容修复及服务 namespace 启动器属于外部冻结运行环境，未修改原 ASPIRE checkout，也不冒充 RoboL2L 源码修改。完整变更范围见[本版说明](../../releases/2026-11-07.md)。
