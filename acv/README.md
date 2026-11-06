# Assistant Coach: P → AC → P

本文说明保留的单轮接口。`python -m acv loop` 在它外面增加 Naive V、最多五轮的同任务族 A2A 修订，以及持久 AC 库、C/Meta→TG 外循环，见 [1105 协议及当前更新](../docs/1105-loop.md) 和 [交互看板](../dashboards/1105-loop.html)。当前默认新增第六版 AC prompt；原五份文件保留不变。Player 使用从 `v00` 开始的 schema v2 完整开发轮协议。

这是 `player/` 之外的经验交接层。Player 使用 RoboL2L 中性 worker prompt、ASPIRE 公开执行工具及 PRE-A → code → PRE-B → run → POST 门控、unseen 检查与任务反思；直接从 `v00` 到 `v07`，每版运行全部开发 seeds。此包通过 Player 现有接口交接，不代替其执行。`player/` 是 main 中唯一的 P 实现。

一个循环由以下步骤组成：

1. 冻结任务、campaign 设置、模型/推理深度声明、Player 与 ASPIRE 源码及选定技能快照指纹，用 `player.cli.stage_worker` 准备无 AC 的基线提示词。
2. 调用方通过已有宿主启动一个新 Player 会话。完成后，`index` 调用原有 `player check --final` 对应的只读审计，索引账本、PRE/POST、结果、任务反思及所引用证据。
3. 独立 Assistant Coach 读取索引和冻结的第六版 prompt，输出候选 JSON。它不执行机器人动作。
4. `stage` 封存候选，只取 `guidance.strategic` 和 `guidance.tactical`，通过原有 `dispatch worker --note` 接口准备新 Player。
5. 调用方使用相同模型和推理深度，在新的 Agent 会话执行第二个 Player；`report` 只读取结果。

上述单轮接口没有外层 V Agent、自动复验、自动重跑或预算追加；新的 loop 入口使用确定性 Naive V。上游 Player/ASPIRE 自身的检查与版本政策仍由上游负责；此包不会调用 `player run`、`probe`、`validate` 或派发模型。上游模板中的协调器验证、技能晋升等说明不构成本包自动执行这些动作的授权。

## Prompt

当前入口默认使用 [`06-purposeful-interaction.md`](prompts/06-purposeful-interaction.md)：战略经验组织整个任务的学习，战术经验支持其中一个具体的信息获取问题。原 `01`–`05` 五份英文 prompt 保留原文，不自动展开多组实验。每次新实验封存 prompt ID、正文与 hash；同一 A2A 分支后续轮次继续读取该冻结副本，不随安装目录的默认版本变化。

候选 JSON 必须含 `guidance`、`reconstruction`、`diagnosis`、`audit`、`predictions`。`guidance` 恰好包含两个非空字符串 `strategic` / `tactical`。完整候选为每项经验提供一条含 `trigger` / `behavior` / `evidence` 的预测，共两条。证据不足时，可在对应位置使用 `NO_SUPPORTED_STRATEGIC_SKILL` 或 `NO_SUPPORTED_TACTICAL_SKILL`，解释限制并省略该项预测；这属于不完整经验，不可派发。不能为了满足完整性而编造经验或预测。

`stage` / `submit-ac` 在创建 guided 工作区或封存正式候选前拒绝不完整经验，并明确提示经验未就绪。A2A 保持本轮 `phase=ac`，不消耗 guided 轮次、不占用正式候选路径；原始响应可继续审阅，补充充分证据后可在同一轮重新提交。重建、诊断、审计、预测与原程序只供 AC/协调者使用，不复制到新 Player。JSON 结构检查不能判断自然语言是否泄露答案，调用方仍应审阅两段经验。

## 使用

部署参数与任务清单放在仓库外。先用原有 `player init` 初始化基线 campaign，显式设置适用的 seed/验证政策；不要复用已经学习过的 task 目录。下面的变量由调用方填入：

```bash
python -m acv --root /private/cycles/example freeze \
  --aspire-root "$ASPIRE" --run-root "$BASELINE_RUN" \
  --benchmark "$BENCHMARK" --suite "$SUITE" --task-id "$TASK_ID" --gpu "$GPU" \
  --model "$MODEL" --reasoning-effort "$EFFORT"
```

`freeze` 返回已生成的基线 worker prompt 路径。使用已有宿主读取该文件，明确指定模型与推理深度，启动全新 Player 会话。此处只冻结宿主应遵守的模型契约，不冒称已经审计了实际模型、token 或会话身份。

基线按 Player 协议结束后：

```bash
python -m acv --root /private/cycles/example index
```

独立 AC 会话读取 `coach/prompt.md`、`coach/assignment.json` 与 `history.json` 列出的文件，产出 `/private/candidate.json`。索引不递归打包整个实验，不提供宿主私有会话或凭据；记录是公开分析，不是隐藏思维链。审计失败、缺失反思、源证据被改写或存在未结束 PRE/POST 时拒绝交接。

审阅候选后：

```bash
python -m acv --root /private/cycles/example stage \
  --candidate /private/candidate.json --run-root "$NEW_GUIDED_RUN"
```

新 campaign 路径必须不存在，并与基线、AC 私有目录分离。框架仅写入相同的 campaign 设置、该任务的声明、空白代码目录和两段经验，然后调用上游 prompt staging；不复制基线程序、任务分析、调试记录或技能提案。需要变更 GPU 时可显式加 `--gpu`，其余任务/seed 设置和模型契约保持一致。

所有新实验默认空经验库：`campaign.json` 的 `prior_skill_library` 缺省或为 `null` 均不读取上游历史技能。显式填写绝对目录才加载旧经验，并在准备阶段冻结 Markdown 文件到 `player-inputs/skills`；manifest 记录模式、来源配置、文件 hash 和报告用库 hash。guided 从 baseline 冻结快照复制，不重新读取来源目录，也不继承 baseline 或前轮 guided 新写的技能提案。源码或冻结快照变化会拒绝交接；未选中的旧库及显式来源的后续变化不影响已冻结实验。

worker/coordinator 使用本项目中性基础模板，避免上游模板及 dispatcher 将历史经验再次注入。公开 API 和底层感知、规划、执行工具保留。空库仍须提交 `skill_report.json`：`consulted` 和 `proposed_edits` 为空，允许记录本次有证据支持的 `proposed_new`，但不自动晋升。`player skills-check` 和最终审计验证报告与当前快照一致。

外层 loop 默认五轮上限且改善即停。使用 `loop init --fixed-rounds 3` 可固定完整三轮：各轮仍单独与原 baseline 比较，前两轮不入库，最后从严格改善者中选最佳。解出优于耗尽；都解出取更少首次达标迭代，都耗尽取更高最终开发成功率，完全相同取较早轮。结果保留 `best_round` 及全部轮次，最终 admission 引用获选轮，不用最后一轮代替它。

`stage` 返回新的 worker prompt 路径及同一模型契约。调用方负责用**另一全新 Agent 会话**执行，不得 resume 基线会话。框架不创建模型会话，也不声称做到了 OS 级隔离。

```bash
python -m acv --root /private/cycles/example report
```

报告分别列学习 episode 的结果条数、unseen episode 的结果条数、版本数及缺失结果数；它不把一次版本 launch 当作一个 episode。结果条数不是完整物理费用账本：无回执的中断可能已经消耗预算。协调器 held-out 验证不在此账本内，不合并或冒充学习成本。

## 保存与失败处理

候选、来源索引、两段经验和交接回执均封存，重复写入不同内容会被拒绝。只读报告不修改 Player 记录。初始化或 staging 失败时保留已写文件供检查，不删除用户目录、不自动重新派发或复验。先检查失败状态，再由调用方选择一个新的目标目录处理。

新实验使用 schema v2 Player 账本；旧 schema v1 账本和冻结输入保留，只能读取，不用新版续跑或重新计算旧 V 结论。没有技能输入 manifest 的历史运行同样只读，不自动补写为空库；续跑须使用其冻结版本。新 V 只接受完整开发轮协议，并拒绝跨协议比较。

Player 不再按失败类别设置三次上限；八版总预算及成功后的消融要求不变。新 unseen 启动门要求至少一版全部开发 seeds 同时 `task_success` 和 `program_ok`，或八个完整开发版本，且所有开发执行正常完成、结果齐全、POST 闭合。未解六版等非终态不得启动 unseen，启动后也不能继续开发。基础设施阻塞、缺结果或无有意义可执行程序时保存证据并报告 incomplete，不靠无意义试验凑满预算。V 指标和历史只读审计不变；此修复不追溯改写旧冻结运行。

原始实验数据、部署配置、模型凭据、运行日志、生成看板及循环目录均保存在框架源码之外。`docs/results/` 可保存经整理的实验报告、聚合指标、guidance 和归档 hash；这些研究记录不是默认技能输入，也不随新 Player 的经验库加载。

## 离线检查

```bash
python -m unittest tests.test_acv_campaign tests.test_player_gates tests.test_player_parts -v
```

测试复用 Player 自带的 fake cap-harness，不启动模型、真实仿真或验证实验。覆盖完整的人工 P→AC→P 交接、空白代码、提示词继承、源记录不可变、共享技能变更拒绝、结果分账以及不覆盖现有目录。
