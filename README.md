# RoboL2L Player

## 2026-11-13：自动 append Coach
AC 最终入库时，确定性的 append-v1 Coach 在同一 SQLite 事务内读取上一版 Meta，
保留全部旧文档、来源和冲突记录，在 append-coach.md 原文追加获选 AC 的 strategic/tactical、
任务原文（冻结 family.json 的 goal，逐字保留）、任务 ID、轮次、claim_scope 和 candidate/verdict/family 来源引用，发布新版 Meta，进入 tg_pending。
无需模型调用或手动 submit-coach；重复入库不会重复追加。发布失败则本次入库事务回滚，可重试。
这不是语义总结：不去重、不解决冲突、不推断跨任务泛化。历史版本保持不变。
Meta 版本由数据库写事务串行分配；较早 TG 作业继续使用其绑定的版本，TG 阶段仍按原队列顺序执行。
精简归档在上述事务提交后进行。拒绝分支和固定轮中途 ACCEPT 不发布 Meta。
已有 coach_pending 作业不会被批量迁移，原人工 coach-ready / submit-coach 接口保留。


本项目以 zhenyi 开发的 `player/` 作为唯一的 **P（Player）**：使用 ASPIRE 执行工具、RoboL2L 中性 worker prompt、分析记录、强制执行门控和任务反思。`acv/` 在其外层提供 **P → AC → 全新 P → V**，以及同任务族的 **A2A 修订、AC 库 → C → Meta → TG** 外循环。新分支默认冻结 `agent-v1`：代码核算指标，独立 V subagent 只读评审 guidance 的实际效果；旧冻结分支保留原 Naive V。

Player 保留官方 ASPIRE 的公开 API、程序执行和验证工具；默认不加载旧实验积累的机器人经验。worker 内附经过来源核对的中性 API 与输出契约，不默认读取夹有历史任务经验的上游文档。Python 包负责记录、检查与提示词准备，不自动派发模型。

## 2026-11-13：V 双层评审与终态精简归档

[1113 交互看板](dashboards/1113-loop.html) · [保留/删除清单与读取接口](docs/1113-retention.md)。

V 的代码部分计算指标和硬约束，独立 agent 按原始证据评审效果，协调代码执行入库与轮次策略。
新实验在整组最终 accepted / discarded 后自动采用 replay-minimal-v1：保留各轮 metrics、AC/V、
版本程序、任务/场景配置和必要输入；删除非输入的媒体、大型 trace/payload 与明确的宿主过程日志，
不保存视频。固定轮中途 ACCEPT、ADJUST、INSUFFICIENT 均保留完整证据。

归档接口在清理前读取 full，在清理后读取完整的精简记录包（complete=true，raw_evidence_complete=false）。
有意删去的文件返回 pruned；保留记录损坏仍拒绝。原始判定和 hash 不改写，清理可中断恢复。
旧实验不自动清理；回放在新目录执行保存的代码，依赖共享环境/资产，不等于恢复当时录像。
不明用途和未声明动态依赖保守保留；容量为估算而非硬上限。

## 2026-11-07 版本：学习路线图、空经验库与并行训练

[11 月 7 日版本说明](docs/releases/2026-11-07.md) · [两轮 AC 实验报告与学习曲线](docs/results/2026-11-07-bowl-plate/README.md)。当前新实验默认使用 AC 第六版修订版 prompt：保留第六版原结构，以“学习过程本身可学习和迁移”为核心，分条提炼成功经验和失败恢复，并按需调查完整 Player 任务日志及媒体归档。baseline 与 guided 都有 Initial Learning Plan，直接从 `v00` 开始完整开发轮；默认使用空经验库；支持固定 AC 轮数，以及随实验冻结的 seed 并发配置。成功后消融、记录门控和一次 unseen 检查继续保留。

本次真实实验采用 `libero-pro / libero_goal_swap / task_id=8`（把碗放到盘子上）、`gpt-6-astra / high`、15 workers、相同空技能快照。按用户调整后的要求完成 baseline 和两轮 AC，第三轮未运行。实际训练源码为 `68f05e3`；发布提交增加结果归档和版本文档。

| 组别 | 首次开发 15/15 所需迭代 | unseen | V / 最终选择 |
|---|---:|---:|---|
| baseline | 6 | 14/15 | 基准 |
| AC1 | 4 | 14/15 | ACCEPT，入本次独立 store |
| AC2 | 4 | 14/15 | ACCEPT，同分选择较早的 AC1 |

本次共 405 个正式 episodes，全部正常执行；27 个批次均核验 15 workers。三组 unseen 均在 seed 68 失败。该结果只支持本任务族内的学习迭代改善，不证明跨任务泛化，也不是 4→15 workers 的受控加速比实验。Linux 离线套件 225 项通过、2 项依赖检查随后单独通过；另有两轮终止链路检查通过。原始训练记录与完整交付包保留在服务器，仓库保存可核对的指标、曲线、两轮 guidance 和归档 hash。

## A2A 与 Meta→TG 协议

[1105 交互看板](dashboards/1105-loop.html) · [完整协议与 CLI](docs/1105-loop.md) · [A2B 归档](docs/archive/1105-a2b.md)。基于 main `f98f603` 开发的 1105 A2A 版本，代码、协议与看板一同纳入版本管理。

一个 **T 是固定任务类型、目标和物品的 15-seed 任务族**，seed 仅带来小幅位姿变化。纯 P 只运行一次。AC₁产生经验；后续 AC 读取上一轮 P+AC 日志、父版经验、V 审查反馈和原始基线作修订。每轮新 guided Player 都做同一个 T，并与同一个原始 P 比较。默认最多五轮、首次 ACCEPT 即结束；第五轮仍未通过则保留证据、不入库。可选 `acv loop init --fixed-rounds 3` 完整执行三轮，最后一次 V 评审同时从已接受候选中选择最佳轮次。

V 只审查效果，不修改 guidance、Player 记录或经验库；下一轮由 AC 修改指导，入库由协调代码执行。代码强制要求 guided 首次达标轮数不多于 baseline，且 unseen 成功率不下降。首次达标 ≤3 轮视为轮数方面足够好，不单凭 1、2、3 轮的差别认定收益；超过 3 轮不自动否决。V 按证据判断任务表现、效率或实际学习行为收益，结果持平时也可依据有证据的过程改进接受，不能仅因文案完善就通过。证据不足保持待评估。完整 [V 英文 prompt](acv/verifier-agent.md) 与[中文说明及翻译](docs/verifier-agent.zh-CN.md)可供审阅。

每次入库原子创建 C 待办。C 根据新 admission、AC 库快照和上一版 Meta 进行版本化整理；发布后，TG 选择读取的 Meta 文档，沿原 TG 分支的“覆盖分析→任务提议→选择”三阶段决定停止或生成下一任务族。生成与真实环境注册完成后才准备下一次纯 P。C/TG 失败可恢复；Meta/选择理由不进入 Player 输入。

```bash
python -m acv loop --help
```

模型和原生环境构建仍由现有宿主执行；本包实现持久编排、prompt、输入输出校验、Player 交接与归档，不伪装已完成真实模型/仿真实验。A2B 仅归档，不提供启用开关；旧 A2B 运行库须保留，另建 A2A store。

## Player 的学习与记录

每版程序遵循：

**PRE-A（方案与依据）→ 编写代码 → PRE-B（风险、预测与检查点）→ run → POST（实际结果与证据）**。

- PRE 门要求记录齐全、程序 hash 匹配且静态检查通过，才允许启动官方 `cap-harness run-batch`。
- POST 门要求上一轮完成结果复核，才允许继续下一版。
- 首次 `run` 或 `probe` 前在 `task_analysis.md` 保存初始分析与学习路线图，重大修订写入 PRE-A/POST 并引用证据；计划是记录约定，不新增执行门控或探索额度。
- 直接从 `v00` 开始，至 `v07` 共八版，每版运行全部开发 seeds；取消首 seed 调试、复制晋升及按失败类别的三次上限，每次尝试仍需证据支持。开发轮全部 seeds 同时 `task_success`、`program_ok`，或八版完整执行且 POST 闭合后，才允许一次 unseen；未解不能提前进入，unseen 启动后不能补开发版。基础设施阻塞、缺结果或无有意义可执行程序应如实报告 incomplete，不为凑版数做无意义试验。保留成功后的消融要求，任务结束后写任务反思。
- `player_events.jsonl` 是带 hash 链的原始账本；`learning_journal.md`、`attempts.jsonl` 是派生视图，`task_reflection.md` 保存任务反思。
- `player check --final` 审计程序、账本、结果、unseen 检查及最终材料；记录门控本身不证明经验有效。

详细流程、版本规则、适用边界及命令见 [Player 设计说明](docs/player-design.md)。

新账本和 attempts 使用 schema v2，标记完整开发轮学习协议。旧 schema v1 记录只读保留，不迁移、不续写；新 V 不按新规则重新计数旧实验，也不比较不同学习协议。

## 使用入口

需要一个已经配置好对应 benchmark 环境的官方 ASPIRE checkout；运行模型和仿真仍由现有宿主及 ASPIRE 承担。源码方式无需安装本项目：

```bash
python -m player --help
python -m acv --help
```

在已有、尚未开始该任务的 campaign 上准备 worker 提示词，例如：

```bash
python -m player --aspire-root /absolute/path/to/ASPIRE \
  --run-root /absolute/path/to/campaign --benchmark libero-pro \
  --suite libero_goal_swap --task-id 3 --gpu 0 dispatch worker
```

此命令只生成提示词和来源记录，不启动模型或仿真。调用方通过现有宿主启动新 worker 会话，遵循生成的提示词。初始化与协调器入口见 [Player 命令说明](docs/player-design.md#commands)。模型、推理深度、GPU、seed 和预算由实际实验显式指定。

`campaign.json.seed_workers` 默认为 4，必须是正整数。开发和 unseen 每版使用 `min(seed_workers, seed 数量)` 个进程；15-seed 并行实验显式设为 15。配置随协议冻结并由 guided 继承，禁止通过额外 CLI 参数覆盖。每次运行保存独立的 batch 元数据快照并在最终审计中核验；版本间和 P→AC 阶段间仍顺序执行。历史运行没有此收据时保持原有只读审计。

所有新实验的 `campaign.json` 默认 `"prior_skill_library": null`，缺省也表示空经验库。只有显式设置绝对目录路径才加载历史 `.md` 技能；准备阶段将内容冻结到 `player-inputs/skills` 并保存 manifest。后续只读快照，修改原始库不会改变实验输入。单轮、A2A 和直接 Player 入口使用同一规则；guided 复制 baseline 的初始快照，不继承本次其他 Player 的技能提案。旧共享库保留原样。

打包后的命令为 `robol2l-player` 和 `robol2l-acv`，发行包名为 `robol2l-player`。

## Assistant Coach 交接

`acv/` 冻结基线设置、源码及选定技能快照指纹，索引 Player 已完成的记录，准备独立 AC 的输入，再把候选中的 `guidance.strategic` 和 `guidance.tactical` 交给同配置的新 Player。

原第 `01`–`07` 版 AC prompt 均保留，当前默认[第六版修订版](acv/prompts/06-purposeful-interaction-revised.md)，保留第六版的六节结构和战略／战术定义。战略 guidance 使用简短标题和编号要点，阶段划分按证据需要；战术 guidance 使用适用时机、方法、结果与下一步、跳过条件与机会成本四组标签。两段仍为含 Markdown 的英文字符串，合计以 300–450 英文词为目标，可更短，不按修订轮次追加通用清单。AC 学习成功判断、自我纠正及失败恢复；这些经验可以来自 Player 自行获得的能力。同一分支后续修订使用冻结的 prompt。证据不足可声明某项经验不受支持；不完整经验不能派发、不消耗 guided 轮次。新 Player 不继承基线程序；两边使用相同公开工具、基础规划提示及初始技能快照，默认快照为空。候选重建、诊断、审计和预测不作为新 Player 的输入。

[完整英文 prompt、逐节中文翻译及新增段落标记](docs/ac-prompt-v6-revised-review.zh-CN.md)用于审阅。核心目标是授人以渔：帮助新的 agentic robot 更有效地适应、思考、提出和修正假设、规划、实验与分析；方法的实际收益和迁移效果仍需检验。

新实验冻结 `full-task-v1` 证据策略：AC 可检索和读取完整任务目录，包括 probe、逐 seed 原始返回、trace、payload、图像、深度和视频。完整可访问不等于整批读取：先看索引和学习时间线，再按分析问题调查相关原始文件或片段，证据不足或矛盾时扩大调查。loop 将这些文件完整归档并提供 baseline 与所有已完成 guided 轮次的读取入口。宿主须兑现请求中的 `evidence_access` 文件与媒体工具权限；包本身不配置 OS 权限。宿主会话日志如在任务目录外，需先导出到任务目录再索引。完成所有材料后再封存；后续增删改会被检出。旧冻结实验保留原覆盖范围，不自动升级。

原单轮入口仍只负责经验交接；`acv loop` 提供独立 V 评审、A2A 五轮编排、AC 库、C/Meta 和 TG 三阶段交接。`verify` 生成评审请求，宿主运行独立只读 V 会话，再由协调者调用 `submit-verdict` 提交审查结果。两类入口均使用现有宿主执行模型和仿真，不自动增加 Player 预算。报告区分学习结果与 unseen 结果，不把交接完成当作经验有效。完整操作见 [AC 框架说明](acv/README.md)。

## 检查

```bash
python -m unittest discover -s tests -v
```

测试覆盖 Player 门控、记录、审计、lint、提示词准备及 AC 交接，使用 fake cap-harness，不启动模型或仿真。有相邻 ASPIRE checkout 时额外检查实际 runtime 规则一致性；没有时相关测试明确跳过。软件测试不代表任务解题或迁移效果。

## 代码与历史

- `player/`：基于 zhenyi Player 的唯一 P 实现，使用初始学习计划与从 `v00` 开始的完整开发轮协议。
- `acv/`：AC 经验交接、第六版修订版默认 prompt、原 `01`–`07` 版 prompt 与完整不可变来源记录。
- `acv/loop.py`：A2A 状态机；`review.py`、`v_metrics.py`、`verifier-agent.md`：只读 V 评审、基础指标与 prompt；`verifier.py` 保留旧 V；`outer.py`：C/Meta/TG；`task_family.py`：15-seed 契约。
- `acv/revision.md`：冻结的 base prompt 之外的同任务族修订协议；原 `01`–`07` 版 prompt 不变。
- `docs/player-design.md`：Player 协议及使用说明。
- `tests/`：Player 与 AC 的离线测试。

旧 `actor/` 实现、专用配置、工程脚本、报告及重复源码快照已从当前 main 移除；历史可从 [清理前提交 69a5cc2](https://github.com/Wzz-D/RoboL2L/tree/69a5cc2e2f102b6cbb6d5957ccf5e27a3ae3bb10) 查询。旧实验成绩不作为当前 Player 的验收结果。

原始运行日志、大型实验产物、部署配置与凭据保存在源码仓库之外；经整理的结果报告、聚合数据与归档校验信息位于 `docs/results/`，仅供查阅，不作为 Player 的默认经验输入。
