# Assistant Coach: P → AC → P

本文说明保留的单轮接口。`python -m acv loop` 在它外面增加独立 V 评审、最多五轮的同任务族 A2A 修订，以及持久 AC 库、C/Meta→TG 外循环，见 [1105 协议及当前更新](../docs/1105-loop.md) 和 [交互看板](../dashboards/1105-loop.html)。新分支默认冻结 `agent-v1`；旧冻结分支保留 Naive V。AC 默认使用第六版修订版 prompt，原 `01`–`07` 版文件保留不变。Player 使用从 `v00` 开始的 schema v2 完整开发轮协议。

这是 `player/` 之外的经验交接层。Player 使用 RoboL2L 中性 worker prompt、ASPIRE 公开执行工具及 PRE-A → code → PRE-B → run → POST 门控、unseen 检查与任务反思；直接从 `v00` 到 `v07`，每版运行全部开发 seeds。此包通过 Player 现有接口交接，不代替其执行。`player/` 是 main 中唯一的 P 实现。

一个循环由以下步骤组成：

1. 冻结任务、campaign 设置、模型/推理深度声明、Player 与 ASPIRE 源码及选定技能快照指纹，用 `player.cli.stage_worker` 准备无 AC 的基线提示词。
2. 调用方通过已有宿主启动一个新 Player 会话。完成后，`index` 调用原有 `player check --final` 对应的只读审计，索引完整任务目录中的原始记录，包括账本、逐版程序、probe、每个 seed 的返回与轨迹、图像、深度、视频及任务反思。
3. 独立 Assistant Coach 读取完整证据索引和冻结的第六版修订版 prompt，检查关键学习转折的原始证据，输出候选 JSON。它不执行机器人动作。
4. `stage` 封存候选，只取 `guidance.strategic` 和 `guidance.tactical`，通过原有 `dispatch worker --note` 接口准备新 Player。
5. 调用方使用相同模型和推理深度，在新的 Agent 会话执行第二个 Player；`report` 只读取结果。

上述单轮接口没有外层 V Agent、自动复验、自动重跑或预算追加；loop 入口在其后生成独立 V 的只读评审请求，再由宿主启动 V 会话。上游 Player/ASPIRE 自身的检查与版本政策仍由上游负责；此包不会调用 `player run`、`probe`、`validate` 或派发模型。上游模板中的协调器验证、技能晋升等说明不构成本包自动执行这些动作的授权。

## Prompt

当前入口默认使用[第六版修订版 `06-purposeful-interaction-revised.md`](prompts/06-purposeful-interaction-revised.md)：以第六版为底稿，保留原有六节结构、论述顺序和 Strategic / Tactical 定义。战略经验使用简短标题和编号要点，仅在适合证据时按学习阶段组织；战术经验使用 **When to use**、**Method**、**Possible outcomes → next decisions**、**When to skip / opportunity cost** 标签，结果中包含证据不足分支。两段仍为英文字符串，内部使用 Markdown，不改变 Player 交接接口。原 `01`–`07` 版英文 prompt 保留原文，不自动展开多组实验。每次新实验封存 prompt ID、正文与 hash；同一 A2A 分支后续轮次继续读取该冻结副本，不随安装目录的默认版本变化。

[完整英文及逐节中文审阅稿](../docs/ac-prompt-v6-revised-review.zh-CN.md)标出相对原第六版的补充。开头明确项目核心思想：学习过程本身可以被学习和迁移；AC 帮助新 agentic robot 学会适应、思考、提出和修正假设、规划、实验与分析，具体效果仍需测试。

AC 明确同时考察成功决策、自我纠正与失败恢复。源 Player 自行掌握的方法也可提炼传递，不要求每条经验都纠正一个未解决的问题；经验可提炼、被新 Player 采用、改善结果或迁移是不同证据层次。按证据选择一个连贯战略方向和一个支持性战术方法，不要求成功/失败各占固定数量。实验解释、条件性复用、继续执行等只在相关时入选，不堆成通用清单；两段合计以约 300–450 英文词为目标，能更短就更短，修订优先合并、替换和删除。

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

独立 AC 会话读取 `coach/prompt.md`、`coach/assignment.json` 与 `history.json` 中的完整任务证据，产出 `/private/candidate.json`。索引覆盖任务目录的原始文件，不再仅依赖总结或 PRE/POST 中显式引用的少量证据。AC 先读取证据索引和学习时间线，围绕分析问题搜索文件、比较程序、解析返回、查看图像和相关视频片段；缺失、矛盾或证据不足时扩大调查，不默认整批加载数 GB 原始记录或逐帧遍历所有视频。总结用来导航，关键结论须回到原始文件核对，未检查或不可访问的证据须标明。

调用方须为 AC 提供这些冻结证据的完整读取权限及文件搜索、解析、图像和视频查看工具。框架声明证据访问范围，但不会自动提升宿主 OS 权限。宿主会话日志如需交给 AC，应先导出到该 Player 的任务证据目录再封存；未记录或未导出的会话内容不能由索引恢复。AC 的完整读取权限不转移给 fresh Player，后者仍只接收两段 guidance。审计失败、缺失反思、源证据被改写或存在未结束 PRE/POST 时拒绝交接。

审阅候选后：

```bash
python -m acv --root /private/cycles/example stage \
  --candidate /private/candidate.json --run-root "$NEW_GUIDED_RUN"
```

新 campaign 路径必须不存在，并与基线、AC 私有目录分离。框架仅写入相同的 campaign 设置、该任务的声明、空白代码目录和两段经验，然后调用上游 prompt staging；不复制基线程序、任务分析、调试记录或技能提案。需要变更 GPU 时可显式加 `--gpu`，其余任务/seed 设置和模型契约保持一致。

所有新实验默认空经验库：`campaign.json` 的 `prior_skill_library` 缺省或为 `null` 均不读取上游历史技能。显式填写绝对目录才加载旧经验，并在准备阶段冻结 Markdown 文件到 `player-inputs/skills`；manifest 记录模式、来源配置、文件 hash 和报告用库 hash。guided 从 baseline 冻结快照复制，不重新读取来源目录，也不继承 baseline 或前轮 guided 新写的技能提案。源码或冻结快照变化会拒绝交接；未选中的旧库及显式来源的后续变化不影响已冻结实验。

worker/coordinator 使用本项目中性基础模板，避免上游模板及 dispatcher 将历史经验再次注入。公开 API 和底层感知、规划、执行工具保留。空库仍须提交 `skill_report.json`：`consulted` 和 `proposed_edits` 为空，允许记录本次有证据支持的 `proposed_new`，但不自动晋升。`player skills-check` 和最终审计验证报告与当前快照一致。

外层 loop 默认五轮上限且 ACCEPT 即停。使用 `loop init --fixed-rounds 3` 可固定完整三轮：各轮仍单独与原 baseline 比较，前两轮不入库，最后一次 V 评审同时从已接受候选中选最佳。结果保留 `best_round` 及全部轮次，最终 admission 引用获选轮，不用最后一轮代替它。证据不足不推进下一轮。

## V：只读核查效果

`agent-v1` 使用代码指标与一次独立评审。V 可按索引调查 baseline、当前及历轮 guided 的完整归档，核对 AC 的预测、指导采用情况、学习行为、结果与成本。V 不修改 guidance、候选、Player 记录或经验库，不生成替代指导；反馈只说明收益、问题、证据和不确定性。下一轮由 AC 修改指导，协调代码负责入库。宿主须将输入设为只读，仅给 V 独立的响应和分析输出位置；请求契约不冒称已经配置 OS 隔离。

代码强制 guided 首次达标轮数不多于 baseline，且 unseen 成功率不下降。`v00` 达标计 1；≤3 轮视为足够好，不单凭 1、2、3 的差别认定收益，超过 3 轮仍可综合接受。例如 `2→3` 被拒绝，`3→3`、`3→2`、`5→4` 通过轮数约束但不会自动接受。baseline 达标而 guided 未达标时不能接受；双方耗尽保留未达标状态。guidance 的表述完善不等于实测收益，有原始证据支持的实际学习行为改善可以单独构成收益，必须标注其范围。

指标保存为独立评估文件，不改历史 Player manifest。首次达标成本包含完整成功批次及此前 probe；全部学习成本另列成功后消融，unseen 测试成本与学习成本区分。记录缺失不补零，未达标不虚构达标成本。控制步数比较使用两边共同成功的 unseen seeds，报告样本量；不把提前失败解释为更高效率。当前 unseen 是同一任务的新 seeds，进入 AC 修订反馈后不再属于完全独立的最终测试，也不证明跨任务迁移。

```bash
python -m acv loop --root /private/store verify --branch B
# 返回 phase=verifier 与 V 请求；宿主启动独立 V，只读调查后写响应
python -m acv loop --root /private/store submit-verdict --branch B \
  --response /private/v-response.json
```

响应含 `request_id`、`decision`、`benefit_types`、`reason`、`evidence`、`feedback`。`decision` 为 `ACCEPT`、`ADJUST` 或 `INSUFFICIENT`；收益类型为 `outcome`、`efficiency`、`learning_behavior`。证据引用请求 `evidence` 中的 ID；ACCEPT／ADJUST 的证据列表不得为空，接受须引用当前 guided 的原始证据。固定轮策略的最后一次有效评审另含 `best_round` 和 `selection_reason`。代码拥有数值指标，拒绝 guidance 修改字段或指标覆盖。`INSUFFICIENT` 响应单独归档，保持待评估，不占用最终 verdict 路径或自动追加实验。完整 [英文 prompt](verifier-agent.md) 与[中文翻译及说明](../docs/verifier-agent.zh-CN.md)可供核对。

`stage` 返回新的 worker prompt 路径及同一模型契约。调用方负责用**另一全新 Agent 会话**执行，不得 resume 基线会话。框架不创建模型会话，也不声称做到了 OS 级隔离。

```bash
python -m acv --root /private/cycles/example report
```

报告分别列学习 episode 的结果条数、unseen episode 的结果条数、版本数及缺失结果数；它不把一次版本 launch 当作一个 episode。结果条数不是完整物理费用账本：无回执的中断可能已经消耗预算。协调器 held-out 验证不在此账本内，不合并或冒充学习成本。

## 保存与失败处理

候选、来源索引、两段经验和交接回执均封存，重复写入不同内容会被拒绝。只读报告不修改 Player 记录。初始化或 staging 失败时保留已写文件供检查，不删除用户目录、不自动重新派发或复验。先检查失败状态，再由调用方选择一个新的目标目录处理。

新实验使用 schema v2 Player 账本；旧 schema v1 账本和冻结输入保留，只能读取，不用新版续跑或重新计算旧 V 结论。没有技能输入 manifest 的历史运行同样只读，不自动补写为空库；续跑须使用其冻结版本。新 V 只接受完整开发轮协议，并拒绝跨协议比较。

Player 不再按失败类别设置三次上限；八版总预算及成功后的消融要求不变。新 unseen 启动门要求至少一版全部开发 seeds 同时 `task_success` 和 `program_ok`，或八个完整开发版本，且所有开发执行正常完成、结果齐全、POST 闭合。未解六版等非终态不得启动 unseen，启动后也不能继续开发。基础设施阻塞、缺结果或无有意义可执行程序时保存证据并报告 incomplete，不靠无意义试验凑满预算。历史只读审计不变；此修复不追溯改写旧冻结运行。未声明新版 V 的历史分支仍按其旧规则运行，不用新版重新判断旧成绩。

原始实验数据、部署配置、模型凭据、运行日志、生成看板及循环目录均保存在框架源码之外。`docs/results/` 可保存经整理的实验报告、聚合指标、guidance 和归档 hash；这些研究记录不是默认技能输入，也不随新 Player 的经验库加载。

## 离线检查

```bash
python -m unittest tests.test_acv_campaign tests.test_player_gates tests.test_player_parts -v
```

测试复用 Player 自带的 fake cap-harness，不启动模型、真实仿真或验证实验。覆盖完整的人工 P→AC→P 交接、空白代码、提示词继承、源记录不可变、共享技能变更拒绝、结果分账以及不覆盖现有目录。
