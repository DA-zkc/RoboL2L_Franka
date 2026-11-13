# Seed、Environment Verifier 与 Proposer 输入核查
> 历史讨论/来源记录。2026-11-10已交付最终v1.0；精确prompt、config、排序、接口和参数以同目录 `final-spec.md`、`final-prompts.md`、`compatibility-audit.md`、`execution-plan.md` 为准。本文件保留历史，不构成待继续询问用户的清单。

日期：2026-11-10。用途：支持设计讨论，已同步实施计划 v0.15 的动态配额、异步参数、学习问题和五类输入确认；seed 策略再次获认可。AC/Player/V/现有 loop 全部保持，未运行仿真、Player 或批量生成。源码事实、用户决定和剩余草案分别记录。

v0.19 的补充材料见 [统一 config、具体环境检查、生成先验和验收记录](</Users/josephying/.codex/.chatgpt-projects/g-p-6ad4d54b1d948191ade3852c381302f7/docs/superpowers/plans/2026-11-10-task-proposer-generator/config-verifier-priors-acceptance-draft.md>)。Config/verifier/验收已由 D56–D62 确认；D63 预算暂不设，D64 确认跨批取舍，本轮 D65 确认生成先验机制。样本数量保留可调工程建议，核心设计选择已齐，剩余接口/参数等由助手落实；D51 与内层边界保持，未运行仿真。

## 1. 本轮已确认的方向

- Family 成功率：S(F) = (1/n) × Σ(x_i/15)，按 task 等权平均；x_i 为该 task 最终 15 个 seed 中成功数（D36）。
- RSI 效率参照已下载 main 的 V（D37），三个任务异步（D38），生成失败 skip（D39）。
- 物理检查程度参考 RATS，Oracle 初步判断是否可能有解（D40）。
- 可先验证多于 15 个候选 seed，最终取得至少 15 个可用 seed；20 是用户示例（D41）。
- Proposer 沿用先前已讨论的五类输入，再讨论本轮必要修改（D42）。
- 同一 task 固定资产、目标集合和采样规则，15 seeds 仅改变规则内初始状态；换资产、场景关系或同类目标数量另提新 task（D43，用户已认可）。
- 成功率只计已结束学习且有完整最终 15-seed 结果的 task，每 task 一次；AC 未入库仍计入。生成失败、排队和仍在学习的任务单列、暂不计 n（D44，用户已认可）。
- AC、Player、V 和现有 loop 的代码、prompt、轮次、经验注入、比较/入库协议及内部记录全部保持，不再提交给用户设计；新模块仅使用已有接口交付任务与读取结果（D45）。
- 未覆盖不足 3 类时各取一个，其余提高成功率；成功率优先于效率，越低越先；同批 family 不重复，当前也限制 Mix 最多 1 个（D46–D48）。
- 任务级 14/15 或 15/15 属于很高，新缺口优先处理；按实际缺口动态分配，旧 2+1／1+2 不再是硬配额（D49/D50/D53）。
- seed 未知换样、可用不足 15 继续采样、超过 15 随机保留 15（D51）。
- 异步方案已确认：外部生成/环境检查并发 3、未交付最多 6，有空位先交付合适就绪任务，否则有容量时补一整批 3 个；Player 并发保持（D52）。
- L1–L7 学习问题及五类输入的本次扩展均已确认（D54/D55），具体输出格式与英文 prompt 不自动视为逐字批准。

具体确认范围与剩余草案见 [学习问题、输入与异步记录](</Users/josephying/.codex/.chatgpt-projects/g-p-6ad4d54b1d948191ade3852c381302f7/docs/superpowers/plans/2026-11-10-task-proposer-generator/proposer-input-and-async-draft.md>)；动态配额、异步、五类输入和学习问题不重复询问。剩余 Oracle 检查细项、统一 config、先验与外层验收后续处理，内层协议不在修改范围。

## 2. ASPIRE：只传 seed，不等于只改变一个数字

核查官方 ASPIRE commit `fa00f0ef2bc1d91d594b9aa502c22133c9f538f7` 的实现，并对照选定 LIBERO-PRO 源码。ASPIRE 将 task 与 seed 分开：task 决定环境/资产/目标等配置，seed 控制该配置的初始化路径；它没有一条“所有任务都只能做很小的位置抖动”的通用约束。

### 2.1 LIBERO 的两种初始化

| 路径 | 实际代码行为 | 对本项目的含义 |
|---|---|---|
| saved | 先 reset，再按 `(seed - 1) % len(init_states)` 选一个保存状态并恢复 | seed 是保存状态索引；数字不同可能回绕到同一状态，不能只凭 ID 数量断言有 15 个不同初始化 |
| seeded | 调用环境 seed/reset，执行原任务的初始化采样，不再用保存状态覆盖 | 变化范围来自该 task 的采样器与配置，需要冻结并记录 |
| robosuite adapter | 设置 NumPy 随机种子后构造对应环境、调用 native reset | 哪些量变化继续由具体 robosuite task 的原生 reset 决定，不是 ASPIRE 统一枚举字段 |

LIBERO adapter 还执行配置的初始化稳定步骤。以上路径都不等于在 15 次重开之间随意更换完整任务。

证据：[ASPIRE LIBERO reset](https://github.com/NVlabs/ASPIRE/blob/fa00f0ef2bc1d91d594b9aa502c22133c9f538f7/src/cap_harness/libero/adapter.py#L415)、[robosuite reset](https://github.com/NVlabs/ASPIRE/blob/fa00f0ef2bc1d91d594b9aa502c22133c9f538f7/src/cap_harness/robosuite/adapter.py#L199)。

### 2.2 源 LIBERO 实际能够采样的量

| 内容 | 已读取的源码行为 | 本项目应保留的语义边界（建议） |
|---|---|---|
| 可移动物体位置/朝向 | 从区域 x/y 范围、对象旋转范围/轴采样，写入自由关节位置和四元数 | 不换对象身份、目标角色和数量；布局必须满足同一任务的初始化关系 |
| 场景 fixture 的位置/朝向 | 从区域位置/yaw 范围采样，写入 fixture body 位姿 | 仅改变该任务已声明可采样的装置摆放；固定机器人底座 |
| 抽屉/门开度 | 按初始 open/close 语义，从对应关节范围采样 | 可以在“已打开”的合法范围内变化；不能让纯放置任务部分 seed 突然必须先开门 |
| 开关/旋钮初始关节值 | 按初始 turnon/turnoff 语义，从对应范围采样 | 保持初始状态类别与任务目标一致，不因 seed 把待操作目标预先完成 |
| 机器人初始关节噪声 | domain 将 initialization_noise 传给原生 robot 初始化；是否非零及幅度取决于配置 | 若采用，必须在 task 初始化配置中声明并验证；不能据此推定任意机器人姿态均允许 |

证据：[LIBERO-PRO 采样器构造](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/envs/bddl_base_domain.py#L562)、[reset 中实际采样并应用](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/envs/bddl_base_domain.py#L731)。

ASPIRE 还提供 seed 审计，检查状态是否随 seed 变化、同 seed 是否可复现、状态是否重复以及开发/评测划分是否发生状态重叠。新生成任务同样需要检查实际初始化，不能只检查整数列表。[seed 审计脚本](https://github.com/NVlabs/ASPIRE/blob/fa00f0ef2bc1d91d594b9aa502c22133c9f538f7/.claude/skills/iterative-debugging/scripts/audit_seeding.py)

### 2.3 Task / seed 边界（D43 已确认）

- 一个 task 固定 family、机器人、资产实例、目标对象/数量/关系、必要操作依赖、成功判据以及可采样字段与范围。
- 15 seeds 只在该固定定义内抽取不同初始状态；范围可参考原 benchmark，不强行限制为所有量都做小幅抖动。
- 更换物体/容器、改变场景关系或同类目标集合，可以定义同 family 下的新 task；仍需说明它服务什么经验缺口或迁移验证。
- 同一采样规则下只换 seed 不新增 task。只换名字也没有经验增量；对象颜色等外观变化若有明确感知/迁移问题则可以成为有依据的候选，而非一概禁止。
- 同类目标数量增加仍属同 family；若增加其他 family 核心操作，则归 Mix 并参照原 benchmark 完整结构。数量上限尚未设置。

具体例子：F03 的 Task A 是将某个食品盒放入已开放容器；Task B 可换成另一种实际可抓取物和较窄开口容器，检验现有经验是否适用于不同几何/接近条件。Task C 可要求多个物体分别收纳，研究多目标执行中检查和恢复的学习机会。预期经验增量是提案理由，不预先规定 AC 必须总结出哪条经验。

## 3. RATS：物理/场景检查的真实范围

核查 Playful-RATs/RATs commit `1fd2ef56857cfde6d5d815fc49a9fe9b0a531beb` 的 **LIBERO 生成路径**；不把不同后端的检查混成同一实现。

生成前半段会检查 BDDL 格式、对象/fixture/区域引用、proposal 与生成场景语义一致性及目标谓词的运行兼容性。环境创建后，LiberoEnvironmentVerifier 委托 creator 的运行检查：

1. 分别尝试以 seed 0、1 reset。
2. 检查渲染结果非空、有 RGB 通道、像素有限且不为全常量。
3. 检查声明对象/fixture 存在，可移动对象位置有限且落在其代码设定的粗略坐标范围。
4. 调用目标谓词，检查能否执行而不抛异常。
5. 检查初始接触：机器人与场景穿透超过约 3 mm、非工作台场景物体间穿透超过约 3 cm 会报错；代码对机器人内部接触和工作台/地面接触有排除规则。

这些是已读源码的事实，不是已经在本项目运行验证的结果，也不表示全碰撞/全稳定性检查。上游阈值和粗略坐标范围应作为配置参考，不直接推广为所有跨来源资产都适用的标准。

证据：[创建与语义校验](https://github.com/Playful-RATs/RATs/blob/1fd2ef56857cfde6d5d815fc49a9fe9b0a531beb/rats/agents/environment_creator.py#L408)、[运行检查](https://github.com/Playful-RATs/RATs/blob/1fd2ef56857cfde6d5d815fc49a9fe9b0a531beb/rats/agents/environment_creator.py#L865)、[接触检查](https://github.com/Playful-RATs/RATs/blob/1fd2ef56857cfde6d5d815fc49a9fe9b0a531beb/rats/agents/environment_creator.py#L992)、[统一 verifier 接口](https://github.com/Playful-RATs/RATs/blob/1fd2ef56857cfde6d5d815fc49a9fe9b0a531beb/rats/agents/environment_verifier.py)。

该 LIBERO 环境检查没有实现全任务 IK/路径搜索或成功示范证明。目标谓词可执行不等于目标可以达到，也不等于初始目标为假。项目自己的 Oracle 仍需单独补充。

### 3.1 Oracle 与筛 seed（检查设计已由 D59/D60 确认）

Oracle 使用任务规格和仿真状态检查必要条件：目标关节值在合法范围内、对象与容器/装配结构几何相容、关键抓取/操作/放置姿态存在候选可达解、依赖阶段没有明确的空间或逻辑矛盾。按 D59/D60，必做检查须有相应局部证据；只验证终点 IK 不足以覆盖中间操作，有限搜索未找到证据记 unknown。通过记为“初步必要条件/局部证据通过”，不写成完整可解性证明。

按 D51，对无法确定的候选换 seed，合格不足 15 继续采样；超过 15 时在通过者中随机不放回保留 15 个并冻结。保存选择随机数种子与最终状态以复现，不根据 Player 通过率挑 seed。20 不是采样上限，不将首批不足当作生成失败；全局缺资产/场景构建错误仍按 D39 skip。物理/Oracle 阈值继续 Q12，资源预算后置。

## 4. 之前确认的 proposer 输入与这次必要修改

已回读旧讨论中用户批准 Prompt 1、随后批准 Prompt 2/3 的记录，并与 [归档已确认设计](</Users/josephying/.codex/.chatgpt-projects/g-p-6ad4d54b1d948191ade3852c381302f7/work/task-generator-audit/docs/superpowers/plans/2026-11-03-second-layer-proposer/design.md>) 对照。保留的是输入/证据与经验目标；不恢复当前已被取代的原题选择、来源不能复用和 family-level AC/ADJUST 换 task 等旧规则。

| 原输入块 | 保留 | 本次建议增加或替换 |
|---|---|---|
| 研究目标与约束 | 积累有跨任务价值的 Strategic/Tactical 学习经验 | 当前阶段、3 proposal 规则、Mix 条件上限和异步请求状态 |
| 可执行任务空间 | 真实资产、交互机制、成功条件及生成支持 | 用 family 定义＋去重参考任务＋跨来源资产能力替换“只能选择未练过的原题 ID”；尚未验证的能力明确标注 |
| AC 经验摘要 | Strategic/Tactical、适用范围、证据、限制、反例、未知与验证状态 | task-level AC 身份、family、AC 版本和最终 admission；空字段保留未知，不自动编造反例 |
| 简要学习/验证反馈 | 纯 Player 与 guided 表现、V 理由、成本、失败分类 | 结构化的最终 x/15、是否解决、首次达标轮次；按 D36 得到的 family 统计；生成失败单列，运行中不冒充终态 |
| 累积任务历史 | 已练、最近、运行中和预留任务 | 新生成 task 的完整定义/来源、排队/构建/学习/skip 状态；记录每次快照时间；防止异步重复安排同一机会 |

保留的证据边界：

- 原始 trace 仅引用，不由 proposer 自动检索。
- Global Meta-library 在全部训练结束后汇总，不输入训练期 proposer。新统计汇总不合成通用策略库。
- 上述要求约束新 proposer 的输入；按 D45 不修改现有 C/Meta 或 loop 的行为。现有摘要字段只读，family/来源/调度等新增标签存入外部记录，不要求内层补字段。
- 失败/被拒绝 AC 仍可提供学习问题证据，但不算已验证方法或 family 已覆盖。
- “分析经验缺口 → 提出完整任务 → 比较并交付”的职责继续可用；Prompt 2 改成组合生成，旧随机选原题的冷启动路径需对齐当前未覆盖 family 优先。
- 新 proposer prompt 不沿用“一个 AC 对应多个变体 loop、ADJUST 换任务”等过时表述；这不涉及改写旧 loop 或 AC/Player prompt。
- Q10 的经验注入、baseline 对照和内层迁移验证协议设计按 D45 移出；外层可以提出有迁移诊断价值的新任务，但不注入旧 guidance、不增加独立对照流程。现有输出没有迁移证据时，不能宣称已完成迁移验证。

本地 main 的 `acv/outer.py` 当前即时生成 C/Meta、可向 TG 传 meta_documents，并用 canonical source/goal 约束历史。按 D45 保留该实现；新 proposer 单独构造符合 D42 的输入，不因这些差异改写已有 loop 或内部协议。[main 输入构造](</Users/josephying/.codex/.chatgpt-projects/g-p-6ad4d54b1d948191ade3852c381302f7/work/robol2l-main-audit/acv/outer.py:182>)

## 5. 成功率与效率的解释

用户给出的 family 均值用于概括各类 task 表现，为“优先哪类缺口”“是否已经全部很高”“是否触发非 Mix 全部 100% 的例外”提供一致数据；它不替代 task-level 明细或 AC 入库覆盖门槛。例如 15/15、9/15、6/15 三个 task 的均值为 30/45 = 66.7%。

D44 已确认 n 的成员：已结束学习且有完整最终 15-seed 结果的 task 各计一次，多个 AC 修订不是多个 task；AC 未入库也计入。生成失败、排队和仍在学习的任务单独记录、暂不计入 n；n=0 时均值未定义，记作未知。例如最终结果为 15/15、9/15，另一条生成失败时，n=2、成功率 80%。分别读取既有 baseline/guided，主排序沿用指导后残留缺口优先；不改变内层轮次选择。历史累计均值不能未经复评就宣称是当前经验库的统一实时能力。

**已撤回的问题：** 不再要求用户选择 AC 修订轮次或统计代表记录；“未入库取最后一轮 guided”不作为默认规则。重新核对 main `735069658cca2fdc4b0fe33080a6ebda40563515`：`loop.py` 已管理同任务 AC 修订、冻结 baseline、全新 guided Player、V 比较及最终入库；固定轮数模式已有获选候选，失败分支没有获选候选。外层遵守其结果，不改策略。[现有修订与入库](</Users/josephying/.codex/.chatgpt-projects/g-p-6ad4d54b1d948191ade3852c381302f7/work/robol2l-main-audit/acv/loop.py:300>)

现有 `outer.py::_records()` 输出逐轮 AC/V 摘要及任务状态，尚无本项目广义 family 聚合或无入库分支的单条 guided 代表结果；不能声称已提供统一 task 终态。此处记录为 R07 的只读接口盘点与交接限制，不新增内层字段或轮次策略。某轮 `accepted` 标记也不能替代最终 admission。[现有输出](</Users/josephying/.codex/.chatgpt-projects/g-p-6ad4d54b1d948191ade3852c381302f7/work/robol2l-main-audit/acv/outer.py:127>)

V 已读取核对：双方 solved 比较首次 15/15 的 RSI 轮次；双方耗尽预算比较最后完整 sweep 的成功率；仅 guided solved 则接受。未解决不是“第 8 轮解决”，不把预算上限作成功轮次参与普通平均。V 比较同一任务的 AC 收益，跨任务的优先级还要结合任务明细和经验问题。[V 源码](</Users/josephying/.codex/.chatgpt-projects/g-p-6ad4d54b1d948191ade3852c381302f7/work/robol2l-main-audit/acv/verifier.py:8>)

## 6. 异步与讨论顺序

用户已确认异步与生成失败 skip，并同意外部生成并发 3、未交付上限 6，有空位且无合适就绪任务时按容量补一批 3 个。新缺口重排未交付项，不打断已有 loop；学习和实际 Player 并发由现有运行方负责，不能将外部参数写进内层。

Task/seed、统计成员、动态配额、输入、学习问题、异步与 seed 策略已确认；继续落实外层配置/环境检查、具体输出与 prompt、生成先验和验收。内层相关问题已移出，不以未答复视作其他新协议的批准。
