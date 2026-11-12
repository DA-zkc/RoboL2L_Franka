# Proposer 学习问题、输入与异步交付记录
> 历史讨论/来源记录。2026-11-10已交付最终v1.0；精确prompt、config、排序、接口和参数以同目录 `final-spec.md`、`final-prompts.md`、`compatibility-audit.md`、`execution-plan.md` 为准。本文件保留历史，不构成待继续询问用户的清单。

日期：2026-11-10。状态：v0.4，设计确认记录。动态配额、L1–L7、五类输入、异步/seed、config/verifier/验收、D63 预算暂不设、D64 跨批取舍及 D65 生成先验机制均已确认。具体排序、精确 proposal 输出及三段英文 prompt 由助手按已定需求整理为最终规格；草稿不等于用户逐字批准。试运行数量保留为可调工程建议。未修改 AC、Player、V 或现有 loop，未执行真实任务。

本文件配合 [实施计划](</Users/josephying/.codex/.chatgpt-projects/g-p-6ad4d54b1d948191ade3852c381302f7/docs/superpowers/plans/2026-11-10-task-proposer-generator/implement plan.md>) 阅读。它把本轮需要审核的内容放在一起，不要求用户设计内层协议。

## 1. 已确认的动态配额

已定：

- 有至少 3 个未覆盖 family：一批优先选择 3 个不同未覆盖 family。
- 只剩 2 个：两类各 1 个任务，剩余 1 个名额提高其他 family 的成功率；只剩 1 个：该类 1 个，另 2 个提高成功率。
- 成功率方向优先于效率方向；成功率越低越优先，效率越低越优先。同一优先级有多个 family 可选时，不反复分配给一个 family。
- 当前同批 family 不重复；Mix 也是一个 family，按最新无例外表述当前每批最多 1 个。旧 D35 的放宽许可保留为历史，当前受此上限约束，不能悄悄恢复多个 Mix。
- 单 task 的 14/15 或 15/15 视为成功率很高；新缺口出现后优先处理。
- seed 检查无法确定就换 seed；合格不足 15 个继续采样；合格超过 15 个时随机保留 15 个。

“第四阶段”只是此前“3 个名额都用于效率／迁移”的简称，不是 AC 或 Player 的第四轮。用户已同意由实际缺口决定配额，原来的 S2=2+1、S3=1+2 不再作为硬规则。

**已确认（D53）：动态分配取代固定中间配额。** 覆盖优先；其余名额按成功率缺口、效率/迁移依次补，每个正式批次 3 个不同 family。如有 3 个不同 family 都存在需优先处理的成功率缺口，可以本批全做成功率；不足时填效率。没有未覆盖与优先成功率缺口时，3 个都是效率/迁移，这就是原 S4 的含义。

任务级至少 14/15 属于很高、优先响应新缺口以及动态配额均已确认。Q17 的工程落实须保留 D36 的 family 均值及 task 明细；不能把高 family 均值用作忽略新 task 条件缺口的理由。此前“family 均值达到 14/15 即切换”没有获准成为新硬门槛，最终规则直接遵循任务级 D49 和 D50/D53 的实际缺口优先。现有终态字段按 R07 读取，不新增内层结果选择策略。

不能把累计均值必须为 100% 当成 S4 的默认硬门槛：历史有失败且一直保留时，该累计均值即使随新任务改善也不会精确达到 100%。这不影响按实际数值报告历史表现。

排序方向已确认；在途优先与同分处理等细化仍为工程草案：

1. 先分 coverage、success、efficiency_transfer 三类目的；新结果到达时重新计算候选，不坚持旧阶段。
2. 未覆盖候选中，优先尚无同类覆盖任务在途的 family，再按较久未安排顺序；在途不等于已覆盖。这是避免重复投入的建议，不扩大为跨批禁止相同 family。
3. 成功率候选按既有 family 成功率从低到高，task 明细指出具体缺口；相同 family 本批只留一个。相同数值可先选较久未安排者。
4. 效率候选参考已解决任务的既有 solve_iterations，较大者优先；未解决任务留在成功率问题中，不把预算耗尽伪记为成功所需轮数。效率候选的代表证据来自现有可读结果，未知不硬排。
5. 一个 family 已占覆盖或成功率名额后，本批效率池也不能再选它。

若严格约束下不足 3 个有依据且有资产支持的不同 family，不伪造第 3 个：返回不足原因，不提交一个缩水的“正式 3-task 批次”。如何补全由外部控制器处理，不能借此绕过 family 去重。

## 2. 跨批任务重复与学习价值（D64 已确认）

按完整 task 定义和实际证据分别判断：

- **完全重复任务禁止生成。** 名称/ID/seed 的变化不绕过 D43 的固定任务定义；与已提议、在途和历史生成任务比较。
- **相似但有不同条件缺口或迁移价值的任务保留。** 换资产/场景可以形成新 task，但仍需指出哪些条件或证据不同；保持同族结构的有价值后续任务允许跨批出现。
- **其余相似候选降低优先级。** 不将“降低优先级”改成一律禁止，也不预设未经确认的数值新颖性门槛。
- 同 task 的 seed 续采/重开/恢复属于同一任务的执行，不是新 proposal；内层 AC 修订也不受新生成任务去重规则干预。

例子（只作设计说明，不代表已导入或已运行的资产）：

| 两个任务的差异 | 对学习问题的判断 |
|---|---|
| 任务资产/目标/场景/采样规则不变，只换名称、ID 或 seed | 完全重复，禁止另提新任务；同 task 继续采样不受影响 |
| 换成实际不同但几何/交互近似的物体，或改变与当前问题无关的颜色 | 若没有不同条件缺口或迁移价值，则降低优先级；若研究可见性/识别，须说明变化与证据的关联，按有价值的相似候选保留 |
| 同为开放容器收纳，但一个目标边界清楚，另一个容器口或物体几何使“已放入/仍卡在边缘”难以区分 | 可以产生关于观测和完成判断的新证据，仍是 F03；不可把容器改为关闭而新增开合核心 |
| 都是插接，第二个任务更换真实支持的插接几何，针对此前“横向偏差还是姿态误差”的未解诊断问题 | 可以作为同一学习问题的有意义后续；换对象本身不是充分理由 |
| 已有任务成功率高，但需要多轮 RSI；新任务保留相关结构、改变支持的对象条件 | 可研究低效探索是否可避免或原经验适用边界；不能预先声称迁移已改善 |

建议每个提案只需交代五句话：已有证据是什么、尚缺什么、哪些任务条件可能暴露它、相较过去/在途任务新增什么、仍不能断言什么。不设置武断的新颖性数值分数，也不因“像旧任务”一律禁止。

## 3. 已确认的学习问题（D54）

用户已认可以下七类学习问题。它们是 proposer 的诊断标签，不是新增 task family，不是给 Player 的解法，也不预先规定 AC 的结论。

| 标签 | 可提出的学习问题 | 可承载的任务条件 | 预期经验类型 |
|---|---|---|---|
| L1 学习前的未知因素识别 | 哪些物理或几何未知因素值得先获取证据，避免在错误假设下反复执行？ | F09 抽屉的运动方向/行程条件；或 F11a 旋钮的可操作范围，各自在自己的任务中研究 | Strategic 为主 |
| L2 观察与状态判断 | 什么时候已有观测不足，重新观察什么才能区分“没完成”与“判断错了”？ | F03 不同开放容器/物体的可见边界，或 F04 堆叠后的实际支撑关系 | Tactical 为主 |
| L3 失败诊断与修改验证 | 一次失败后，怎样区分可能原因，并判断下一次修改是否真的解决原问题？ | F06 有实际资产支持的不同插接几何；依据已存在的诊断摘要提出，不捏造历史原因 | Tactical 为主 |
| L4 同类多目标的学习组织 | 多个同类目标怎样安排局部验证、状态记录与组合，避免做对前一个却破坏后一个？ | F02 多物体放置，或 F04 同类多目标；保持单类核心结构 | Strategic 为主 |
| L5 减少无效探索 | 已能成功的条件下，哪些重复尝试没有带来信息，什么情况下应改变探索方式？ | 既有结果显示 RSI 较多的 F02/F03/F06 等任务，先确保所引用指标有效 | Strategic / Tactical |
| L6 经验适用范围 | 现有摘要只在哪些条件下有证据，换成何种受支持的对象/场景条件可以检验其边界？ | 同一 family 中有明确几何、关系或初始化分布差异的新完整任务 | Strategic / Tactical |
| L7 既有复合结构的衔接 | 在原 benchmark 已有的组合结构中，怎样识别阶段完成、前置条件和局部失败的影响？ | 参照 CoffeePreparation、Kitchen 等完整 Mix 来源结构，不任意拼接核心操作 | Strategic / Tactical |

每个候选选择一个主要学习问题即可；允许附次要问题，不要求同时覆盖 Strategic 和 Tactical。没有 AC 摘要时可以说明“该 family 尚无入库经验，先获取初始证据”，不能编造历史失败、已知诊断或迁移收益。所有迁移表述是提案用途，实际验证能力由现有 loop 的输出决定。

## 4. 已确认的五类输入（D55）

五块内容及本次扩展已获认可；字段拼写、序列化与下游输出仍随具体接口整理。现有内层记录不变，摘要器可以做可追溯的格式整理、均值和外部映射，不得重新判 V、选 AC 或创造缺失的 task 结果。

| 输入块 | 内容与最小字段 | 来源 |
|---|---|---|
| research_contract | objective；固定 Panda/MuJoCo；batch_size=3；max_per_family_per_batch=1；本次候选目的/优先级；任务/seed 边界；外层预算暂不设（D63）；输入快照时间 | 已确认规则、外部调度与运行配置；不覆盖现有内层预算 |
| task_space | families：id/core/allowed_changes/forbidden_cores；reference_tasks：来源、原主目标、对象角色、结构与成功条件；assets：真实 ID/来源/已知能力/兼容性；supported_variations：可生成的变体范围 | 已核查目录、去重表、生成端支持清单；未验证的支持明确标注 |
| ac_experiences | 原 Strategic/Tactical 摘要；原验证状态；外部 task/family 对应；最终 admission 引用；适用范围/限制；证据引用 | 现有 AC 与 admission 产物，缺失字段保留未知；逐轮 ACCEPT 与最终入库分开 |
| feedback_summaries | 原 task 的 baseline/guided 指标和 V 理由；外部 family 均值/覆盖；已存在的失败摘要；独立 environment_generation_failures | 现有 loop 输出和生成器结果；运行中/缺结果不伪记 0，生成失败不进入 Player 成功率 |
| task_history | 完成/在途/已预留/待生成/待交付/skip 的任务；family/目标/来源；上次提议的学习问题；重复任务检查摘要；最新更新时间 | 新 proposer/generator 的外部记录及只读 loop 状态 |

task_space 应先提供全部 family 摘要，再按候选 family 给出相关参考任务与资产明细。proposer 的数据由调用方提供；不让模型自行编造 ID 或读取完整 traces。保留统一的五块顶层输入，阶段间追加 coverage_analysis/task_candidates，不新增训练期 Global Meta-library。

下面是**完全虚构、只用于解释字段的快照片段**；example_ ID 不是已注册对象，数值和经验不是实测。真实请求必须把这些示意项替换为已核查且在注册表中存在的记录。只展示本批相关条目，不代表全部 13 类：

```yaml
research_contract:
  objective: 补足有跨任务价值的 Strategic/Tactical 学习经验
  robot: fixed_base_single_panda_with_gripper
  simulator: MuJoCo
  batch_size: 3
  max_per_family_per_batch: 1
  slot_intents: [coverage, success, success]
  frozen_seed_count: 15

task_space:
  families:
    - id: F11a
      core: 旋钮关节操作
      forbidden_cores: [开抽屉, 开铰接门, 插接]
    - id: F03
      core: 将物体放入开放容器
      forbidden_cores: [先开容器, 插接, 堆叠]
    - id: F06
      core: 插接或套接装配
      forbidden_cores: [穿环, 装架后悬挂]
  reference_tasks:
    - id: example_open_container_reference
      family_id: F03
      original_goal: 将指定物体放入已开放容器
      source_ref: example_catalog_reference
      supported_changes: [兼容物体替换, 开放容器替换, 布局变化]
  assets:
    - id: example_container_A
      role: open_receptacle
      source_ref: example_asset_catalog_entry
      compatibility: example_only_not_verified

ac_experiences:
  - id: example_ac_A
    task_id: example_task_A
    family_id: F03
    strategic_summary: 示例——经验的证据仅来自开口清楚可见的容器
    tactical_summary: 示例——记录包含一次放置结果确认的经验
    admission_ref: example_admission_A
    limitations: [示例——对其他几何条件无已验证结论]
    evidence_refs: [example_summary_A]

feedback_summaries:
  family_status:
    - {family_id: F11a, covered: false, completed_tasks: 0, guided_success_rate: null}
    - {family_id: F03, covered: true, completed_tasks: 1, guided_success_rate: 0.6}
    - {family_id: F06, covered: true, completed_tasks: 1, guided_success_rate: 0.733333}
  task_results:
    - task_id: example_task_A
      family_id: F03
      baseline: {final_successes: 6, final_trials: 15}
      guided: {status: budget_exhausted, final_successes: 9, final_trials: 15, solve_iterations: null}
      result_ref: example_existing_result_A
    - task_id: example_task_B
      family_id: F06
      baseline: {final_successes: 8, final_trials: 15}
      guided: {status: budget_exhausted, final_successes: 11, final_trials: 15, solve_iterations: null}
      result_ref: example_existing_result_B
  environment_generation_failures:
    - {task_id: example_failed_task, reason: 示例——目标引用的资产不存在, player_result: null}

task_history:
  completed_task_ids: [example_task_A, example_task_B]
  active: []
  reserved: []
  skipped: [example_failed_task]
  prior_learning_questions:
    - {task_id: example_task_A, question: 示例——如何确认物体确实进入开放容器}
```

该例中 F11a 无覆盖，F03=9/15、F06=11/15。按 D46 可形成“1 个旋钮覆盖任务 + 1 个收纳成功率任务 + 1 个插接成功率任务”；具体对象与完整目标仍需从真实目录组合，不能把这份示意 YAML 当成可执行配置。

### 4.1 一个 proposal 应输出什么

外层每条任务方案保留：

```text
task_id / family_id
purpose: coverage | success | efficiency_transfer
reference_task_ids / asset_ids
complete_goal
scene_and_object_roles
initial_conditions
success_conditions
required_core_structure
fixed_task_definition / allowed_seed_variation
learning_question / strategic_or_tactical
evidence_refs
difference_from_prior_and_active_work
uncertainty
```

示例表达：“F03，把资产目录中某个可抓取物放入已开放的指定容器；主目标仍是收纳，容器开口几何与已有证据条件不同。既有 guided 结果仍有失败，已有摘要只覆盖原几何；该任务用于获得结果判断在另一几何条件下的证据。”

这里必须绑定真实目录项，保持容器初始开放；不能附加“先打开容器”或直接输出抓取轨迹。精确数值及物理配置由后续 config 设计决定，不在当前文字草案里假造可执行值。

### 4.2 三段 prompt 的可审核草案

下面是新 proposer 自身的英文草案，不改旧 loop 或 AC/Player prompt。三个阶段沿用已确认职责，正式批次恰为 3 个，不把内部分析候选数当成最终提案数量。

#### Prompt 1 — learning opportunity analysis

```text
You analyze learning opportunities for a robot task proposer.

Use these five supplied input blocks:
{research_contract}
{task_space}
{ac_experiences}
{feedback_summaries}
{task_history}

Identify questions that may add useful Strategic or Tactical learning experience.
Strategic concerns how learning is organized. Tactical concerns local learning
decisions, diagnosis, observation, and checking whether a change helped.
Do not replace learning questions with robot action recipes.

Follow the supplied curriculum priorities. Distinguish an uncovered family,
a success-rate gap, and an efficiency/transfer opportunity. Use the supplied
family aggregates AND task details. Keep original baseline/guided results,
V decisions, and final admissions intact. A round-level ACCEPT is not a final
admission. Missing evidence is unknown; generation failures are not Player failures.

For each opportunity return:
issue_id, family_id, purpose, learning_question, meta_type,
evidence_status, evidence_refs, relevant_task_conditions,
potential_experience_value, overlap_with_active_work, uncertainty.

During cold start, an uncovered family can justify obtaining initial evidence;
label that basis explicitly. Do not fabricate failed attempts or existing AC skills.

Use only the supplied text and IDs. Do not use tools, retrieve raw traces,
read or synthesize a Global Meta-library, write AC guidance, select an AC version,
change V, or prescribe what the AC must conclude.
Return one JSON object with status, learning_questions, and missing_information.
```

#### Prompt 2 — grounded task composition

```text
You compose complete robot tasks from learning opportunities and real assets.

Inputs are the five blocks above plus:
{coverage_analysis}

Return a draft batch of exactly three complete tasks with three distinct family IDs,
using the supplied priorities and slot purposes. Mix is one family.
Each task must address a stated learning question or explicit uncovered-family need.

Choose the family, inspect its supplied benchmark references and asset support,
then compose a new complete task. Reference IDs are evidence, not a closed menu
of tasks to select verbatim. Reusing a reference is allowed.

Keep a base-family task within its core operation or structure. A prerequisite
that introduces another family's core operation is not allowed in that base family.
For Mix, preserve the structure of supplied complete benchmark tasks and explain
the object or scene changes; do not arbitrarily stitch unrelated operations.
Do not propose held-tool wiping.

Use only listed asset IDs and supported capabilities. Keep each task's assets,
goal set and initialization distribution fixed across its 15 seeds.
Do not invent precise physical parameters that the generator/config has not supplied.

For each task return:
task_id, family_id, purpose, reference_task_ids, asset_ids, complete_goal,
scene_and_object_roles, initial_conditions, success_conditions,
required_core_structure, fixed_task_definition, allowed_seed_variation,
linked_issue_ids, learning_question, meta_type, evidence_refs,
difference_from_prior_and_active_work, uncertainty.

Describe expected learning value as a hypothesis. Do not write a Player solution,
AC guidance, robot trajectory, or a required AC conclusion.
If three supported, distinct-family tasks cannot be produced, return
insufficient_supported_candidates and reasons; do not submit a smaller formal batch
or fabricate a third task. Return JSON with status, tasks, limitations.
```

#### Prompt 3 — batch review

```text
You review a composed batch before it is committed for generation.

Inputs are the five original blocks plus:
{coverage_analysis}
{task_candidates}

Check that a formal batch contains exactly three tasks with distinct family IDs.
Check curriculum purposes and priorities, referenced assets, complete goals,
base-family boundaries, benchmark-grounded Mix structure, and task/seed consistency.

Review the learning rationale against supplied evidence. Similarity is not enough
to reject a task: a comparable follow-up can add evidence about a stated condition.
Reject unsupported causal claims, fabricated asset capabilities, and unexplained
repetition of the same question under materially identical conditions.

Do not repair a candidate by silently changing its goal, assets, family, or priority.
Return a review for each task, concrete repair requests if needed, and the batch
status: ready_for_generation, needs_revision, or insufficient_information.
A revision of an uncommitted draft is not an additional formal proposal batch.
Reserve task identities only after the external controller accepts the batch.

Do not dispatch work, alter the AC/Player/V loop, inject guidance, retrieve raw traces,
or use a Global Meta-library. Return JSON with status, task_reviews,
batch_rationale, repair_requests, missing_information.
```

第 1 节动态配额已确认，通过 research_contract 传入。以上三个 prompt 仍待结合统一 config 和输出样例完成最终审核，不需要再次确认动态配额、五类输入或学习问题本身。

## 5. 已确认的异步交付（D52）

用户已明确同意“有空位时补一批，余项在短队列等待”，不等待同一批的全部任务学习完：

| 项目 | 已确认方案及外部实现约定 |
|---|---|
| 每次正式 propose | 恰好 3 个、family 不重复 |
| 生成/环境检查并发 | 初版最多 3 个外部生成作业；每个作业分段采样，避免持续补 seed 独占全部资源 |
| 未交付任务上限 | 6 个，包含待生成、生成/验证中、已就绪但尚未交付的任务；不含现有 loop 已接收任务 |
| Player/AC 并发 | 完全沿用现有运行方的容量；不把上面的 3 或 6 写入 loop |
| 补一批的条件 | 运行方有交付空位、没有可立即交付的合适就绪任务，且未交付任务数不超过 3（再加 3 后不超 6）；同一时刻仅一个 proposer 请求 |
| 状态更新 | 生成完成/skip、已有 loop 完成或容量变化后刷新队列；逐条处理，不等同批收齐 |
| 有就绪任务时 | 优先直接交付，不为了凑齐一个新批次而空等 |
| 新缺口到达 | 重排未交付任务；必要时暂缓尚未开始构建的低优先级提案，为新提案腾出活动队列；保留暂缓记录，后续重新校验，不打断已有 loop |
| 生成失败 | 按 D39 skip，留下环境失败原因，释放外部队列位置；它不产生 AC，也不计作 Player 学习失败 |
| seed 尚不足 | 按 D51 继续采样，仍是同一个生成任务；其等待不强制其他任务等待 |
| 重复事件/交付 | 记录 task ID 与已有交付 ID，已收到回执的任务不重复提交；不向内层状态或 admission 写数据 |

并发 3、未交付 6、每次补 3 个、优先就绪交付、新缺口重排和不打断现有 loop 已获确认。分段采样、去重回执与单一 proposer 请求是实现这些外层规则的工程约定，不能改变内层行为。

例子（假设既有运行方当前允许三个任务同时学习，仅为解释，不修改其容量）：

1. 提出 A/B/C，独立生成；谁先就绪且有空位，谁先交付。
2. A 先结束，B/C 仍在现有 loop 内运行。若没有合适的待交付任务，按条件提出 D/E/F。
3. D 先完成环境检查，占用 A 释放的空位；E/F 保留为未交付任务。
4. B 结束后直接交付 E，不等 C/D 结束，也不额外只 propose 1 个。
5. 如果 E 生成失败，E 记为 skip，可先交付 F；下一次需要补任务时仍是一批 3 个。
6. 若 C 暴露新的成功率缺口，刷新未交付队列优先级；不取消正在学习的 D。

跨批可以再次出现同一 family；按 D64 比较历史/在途任务，完全重复禁止、有不同条件缺口或迁移价值的保留、其余相似候选降优先级。不把“每批不重复”扩大成“全局最多一个同 family 在运行”。外层运行预算按 D63 暂不设，D52 并发/容量保持。

## 6. Seed 筛选：已确认并再次认可（D51）

对固定 task 配置反复采样；首轮可以是用户举例的 20 个，20 不是总数上限。

1. 每个候选 seed 独立得到 physics/oracle 等检查结果。
2. 明确不通过或无法确定的 seed 都不进入可用集合，记录原因后换一个；无法确定不写成“已证明无解”。
3. 可用集合少于 15 个则继续采样，不凭某次首批不足就 skip 整个 task。
4. 超过 15 个时，从当前可用候选中均匀随机、不放回保留 15 个；保存候选集合、选择随机数种子及最终清单，以便复现。
5. 将选定的 15 个初始状态固定后，通过已有入口交付；不读取 Player 成败来挑 seed，也不在学习后替换 seed。

全局缺资产、场景构建失败、目标引用错误等不随 seed 改变的生成错误仍按 D39 skip。seed 局部未知不等于全局生成失败。

按 D63，当前外层运行预算暂不设，不新增“最多采 N 个仍不足就自动失败”或预算耗尽暂停阈值；成本持续记录。分段调度与保留进度使续采不要求其他作业一起等待，D52 的并发/容量仍生效。筛 seed 只支持环境可用性，不声称保证任务完整可解。

## 7. 审核顺序

动态配额、学习问题、五块输入、异步、seed、config/verifier/验收、跨批规则及生成先验机制均已确认；预算暂不设。核心需求提问收尾，助手继续完成接口调查、具体排序和最终 prompt/output；试运行样本量作为可调工程建议列明。本文没有请求或授权任何 AC/Player/loop 改动。

