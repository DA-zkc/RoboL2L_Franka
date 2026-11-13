# 统一 config、environment verifier、生成先验与外层验收
> 历史讨论/来源记录。2026-11-10已交付最终v1.0；精确prompt、config、排序、接口和参数以同目录 `final-spec.md`、`final-prompts.md`、`compatibility-audit.md`、`execution-plan.md` 为准。本文件保留历史，不构成待继续询问用户的清单。

**状态：设计确认记录 v0.4；2026-11-10。** 主计划 v0.19 新增 D65，用户已认可 §4 的版本化配置经验库、条件检索和参数参考机制。Config/verifier/验收、预算暂不设及跨批取舍均已确认。26/130/26 保留为可调整的试运行建议，不是用户指定数量；§2.5 后端/兼容性及精确工程规格仍需助手落实。文件名为保持链接而保留 draft。没有实施、运行仿真或启动批量生成。

**范围：** 固定底座单臂 Panda＋夹爪、MuJoCo；沿用已选 benchmark、12 个基础 family＋Mix、task-level AC、三任务异步与 D51 seed 策略。所有 AC/Player/V/现有 loop 保持，仅设计生成侧及其已有接口的兼容交付。

## 1. 源码里各类 config 实际承担什么

| 来源 | 已核实的原生表达 | 统一 config 应吸收什么 |
|---|---|---|
| LIBERO-PRO | BDDL 的 problem/domain、language、regions、fixtures、objects、init、goal；资产的实际模型和谓词实现另在代码/XML 中 | 对象角色、区域/支撑关系、初始化分布、目标关系；同时绑定模型和谓词实现，BDDL 单独不是完整物理配置 |
| robosuite | 环境构造参数＋Python `_load_model`、placement sampler、`_check_success`；例如 PickPlace 的 bin 位置、桌面摩擦、对象模式和位置采样 | 环境参数、资产构建、采样规则、目标检测。只抄构造参数不能得到完整任务定义 |
| robomimic 仿真任务 | `env_meta` 的 `env_name`、`type`、`env_kwargs` 被用于重建环境 | 保存环境版本与实例参数；底层环境仍需按 robosuite 等来源解析，不能把重复元数据当作独立任务结构 |
| MimicGen | `experiment.task` 可覆盖环境名/机器人/环境参数；`task_spec` 还描述对象中心的示范分段、终止信号、源示范选择、插值和动作噪声 | 吸收实际环境变体、对象关系和有依据的任务结构；演示生成参数不属于我们的场景物理 config，示范分段也不自动成为强制解题顺序 |
| D4RL Kitchen | 固定场景模型＋`TASK_ELEMENTS`＋状态索引/目标值/阈值；完成的 element 会从待完成集合中移除 | 具名关节/物体目标和完成语义。不能直接复制状态向量索引到重组模型，也不能把累计完成改成终态同时满足 |

具体证据：

- [LIBERO-PRO 篮子收纳 BDDL](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_object/pick_up_the_alphabet_soup_and_place_it_in_the_basket.bddl)：区域坐标范围、多个物体、初始 On 关系和最终 In 关系。
- [robosuite PickPlace](https://github.com/ARISE-Initiative/robosuite/blob/5ce6643f3092639d08f7b0f90ed1c6a84f50552c/robosuite/environments/manipulation/pick_place.py#L176)：构造参数从 L176、采样器从 L432、模型从 L520、成功判定从 L737。
- [robomimic 环境重建](https://github.com/ARISE-Initiative/robomimic/blob/d309eaecc18acf4152a830a895a6984b8ac71b05/robomimic/utils/env_utils.py#L190)。
- [MimicGen 环境覆盖与生成配置](https://github.com/NVlabs/mimicgen/blob/c0fbff22ba40060f05a917a80817f3f5c20731e7/mimicgen/configs/config.py#L84)、[对象中心子任务参数](https://github.com/NVlabs/mimicgen/blob/c0fbff22ba40060f05a917a80817f3f5c20731e7/mimicgen/configs/task_spec.py#L23)、[Coffee 示例](https://github.com/NVlabs/mimicgen/blob/c0fbff22ba40060f05a917a80817f3f5c20731e7/mimicgen/configs/robosuite.py#L15)。
- [Kitchen 状态目标及完成记忆](https://github.com/Farama-Foundation/D4RL/blob/89141a689b0353b0dac3da5cba60da4b1b16254d/d4rl/kitchen/kitchen_envs.py#L9)：`REMOVE_TASKS_WHEN_COMPLETE=True`，逐项完成后删除，并不要求最后一刻全部同时满足。

以上 commit 是本轮调查依据，尚未运行验证其依赖组合，不能称为已经冻结的兼容运行版本。

## 2. 统一 config：一个任务定义，生成后附上真实构建结果（已确认）

采用有版本的结构化任务定义；工程上拟用 JSON，文档可用 YAML 展示。统一的是含义和字段，不要求上游原生格式相同，也不把每家的字段原样堆进一个大字典。具体字段拼写/schema 随最终接口落实，不属于需逐项再次询问用户的设计选择。

### 2.1 字段与填写职责

| 字段组 | 具体内容 | 主要负责方 |
|---|---|---|
| `identity` / `learning_intent` | task ID、family、覆盖/成功率/效率用途、L1–L7 学习问题、已有证据引用 | Proposer；目标是指出值得练习的问题，不规定 AC 必须得到何种结论 |
| `references` | 去重后的 benchmark 结构 ID、源码版本、具体引用字段、组合变化说明 | Proposer 选择真实引用，目录校验 |
| `runtime_profile` | 固定 Panda/夹爪、底座、MuJoCo/后端版本、控制与观测接口、相机、运行预算配置引用 | 预先验证的运行配置；生成器实例化，不由每次提案随意更换 |
| `entities` | 实例 ID、真实 asset ID/版本、目标物/容器/支撑物/干扰物角色、具名关节/区域/接触部位 | Proposer 组合已有资产；目录提供真实能力与物理定义 |
| `scene` | 工作空间、支撑关系、固定摆放、障碍与装置关系、坐标系 | Proposer 描述意图；generator 在有依据的范围内具体化 |
| `initialization` | 固定初始关系、哪些位置/姿态/关节值可采样及分布、机器人初始化配置 | generator 基于来源/先验确定；作为 task 定义冻结，seed 只抽样 |
| `goal` / `process_constraints` | 具名条件、目标数量、完成模式、必要过程约束、checker/profile 引用 | 从已审核的 family/任务语义组合；具体阈值由版本化检测配置给出 |
| `verification_profile` | 必做物理/Oracle 检查、接触例外、证据要求、数值阈值来源 | 检查器配置；task 生成模型不能为了通过而自行放宽 |
| `provenance` | 资产/结构/参数来源、变换、检索先验、模型与配置版本 | generator 自动记录 |

**已确认的自由度边界（D57）：** Proposer 可组合资产、关系、同类目标和 benchmark 支持的 Mix；generator 可在有依据的范围内选择布局与采样参数。质量、惯量、碰撞、摩擦、关节类型/限位及成功检测容差从资产/运行/检测配置继承。需要新增物理定义时，作为独立资产适配版本，验证后才进入可用目录；不能靠让模型临时编造数值完成本次任务。

`supported` 需要同时说明资产可构建、所需交互存在、目标可检测、已有运行入口能接收；有 mesh 不自动意味着具备这些能力。shovel/ice_hammer 当前作为普通刚体候选，原文件保持只读；不引入散粒、破坏、变形或夹爪持工具擦拭任务。

### 2.2 目标语义必须单独表达

按 D58 区分三种模式，按源结构选择，不要求每个任务都具备三种：

1. `simultaneous_terminal`：最后同时满足条件，例如两个目标物都在指定开放容器内。
2. `achievement_set`：各条件在过程里完成过即可，保留 Kitchen 的累计完成方式。
3. `ordered_events`：只有 benchmark/新任务明确要求先后关系时使用；不能从示范通常这样做推导成唯一合法顺序。

另有 `process_constraints` 用于任务核心语义。例如 F05 若定义为推移，仅有“物体到目标区域”的终态检测会允许拿起后放下；需要可检测的推移过程要求。F03 初始容器应保持开放可进入，不能暗中增加 F10 开盖。F06 匹配插接件、F07 穿环、F08 预装支架悬挂各自使用对应关系与几何，不能用同一个粗略距离阈值替代。

### 2.3 F03 任务示例（概念示例，不是已可运行的配置）

```yaml
schema_version: proposed_task_v1
identity:
  family: F03
learning_intent:
  purpose: success
  question: 目标容器开口变化时，现有观察与放置检查经验是否仍适用
references:
  structure: LIBERO-PRO/basket_placement
entities:
  item: {asset_ref: "robosuite/Can@catalog_revision", role: target_object}
  receptacle: {asset_ref: "LIBERO-PRO/basket@catalog_revision", role: open_container}
scene:
  workspace_profile: fixed_panda_table_profile
  supports: [[item, table], [receptacle, table]]
initialization:
  sampler_profile: reviewed_open_container_placement_distribution
  must_hold: [item_outside_receptacle, opening_accessible]
goal:
  mode: simultaneous_terminal
  conditions: [{predicate: contained_and_released, object: item, target: receptacle}]
  checker_profile: reviewed_container_checker
verification_profile: reviewed_F03_physics_and_oracle
```

这些 catalog/profile 名称是待建立的示意引用，不冒称已存在；跨源 Can＋篮子也尚未通过几何/构建检查。`contained_and_released` 是拟议的新任务语义，需审核/测试，不能声称等同于上游 `In` 的所有细节。新任务明确要求放下时才选择这种检测条件。

该 task 的 15 seeds 固定 Can、篮子、目标数量及上述采样规则。换另一物体/容器、增加同类目标或改变场景关系另建 task；同一规则内改初始位姿仍是 seed。没有新增另一 family 核心的要求。

旋钮示例则将目标写为“具名旋钮关节达到指定状态”，由该装置的关节/状态配置解析具体坐标和容差；不能将 Kitchen 的 `qp[11:13]` 或原坐标目标直接粘到重组模型里。

### 2.4 生成后的证据与交付

任务定义解析后生成 `resolved_config`：真实资产路径/摘要、统一单位和坐标、装配变换、实际数值、原生配置、具名目标到实际模型的绑定、运行及检查器版本。随后附加候选 seed 检查记录、最终 15 个 seed/实际初始状态摘要、随机保留记录、重开证据。

任务定义是唯一语义来源，`resolved_config` 是其具体化结果，检查报告不能悄悄改写目标或模型。最终交付前冻结所有影响环境和判据的内容；新增先验不回写正在学习的 task。以上原生状态/Oracle 证据保留在生成侧，不当作 Player 的额外解题提示。

### 2.5 运行路线与现有接口的真实限制

建议先统一任务定义和资产目录，以已有 LIBERO/robosuite 生态及现有入口为主要生成目标；保留各来源的导入适配。原生多后端能保留原行为，但交付/检测接口更多；统一生成环境更适合跨源组合，但每种关节/目标必须验证迁移后的语义。当前不承诺全部 Kitchen 资产或成功逻辑已经能直接接入。

本地 main 的 [task family 校验](/Users/josephying/.codex/.chatgpt-projects/g-p-6ad4d54b1d948191ade3852c381302f7/work/robol2l-main-audit/acv/task_family.py:8) 要求 15 个 seed，且已有位姿变化范围最多 5 cm / 15°。这属于当前入口限制，不是 ASPIRE 对所有初始化的通用定义，也不取代 D43。生成侧必须报告其可表达范围；不能伪报实际位姿、绕过校验或修改内层来宣称全部分布兼容。

[现有 LIBERO 注册工具](/Users/josephying/.codex/.chatgpt-projects/g-p-6ad4d54b1d948191ade3852c381302f7/work/robol2l-main-audit/tools/register_libero_family.py:1) 验证的是**已经安装的任务**的 reset/reopen，并不是通用资产导入/新任务安装器。它记录 joint qpos 并核对同 seed 重开；回执明确不要求跨 seed 关节值相等。后续仍需核实生成侧如何以现有扩展入口安装新任务，完成兼容证据后才冻结执行后端；AC/Player/V/loop 不改。

## 3. Environment verifier 的具体设计（已确认）

### 3.1 RATS 做了什么，以及没有做什么

RATS 的 LIBERO 路径把资产目录、高层 proposal 和含 BDDL 结构/区域/引用规则的 prompt 交给模型生成 BDDL；进行语法和 proposal 一致性检查，必要时有上游自己的修复步骤，再创建环境并运行检查。我们借鉴目录约束、参考例子、生成后校验；不自动采用它的修复次数或策略。

运行检查尝试 seed 0、1 的 reset/render，检查声明物体与 fixture、位置有限及粗略范围、目标谓词可调用、初始接触。机器人—场景穿透阈值约 3 mm，其他非 workspace 场景物体约 30 mm；内部机器人接触与 workspace 接触有排除规则。没有全任务 IK/路径可解性证明，也没有通用长期稳定性验证。

证据：[生成与检查调用](https://github.com/Playful-RATs/RATs/blob/1fd2ef56857cfde6d5d815fc49a9fe9b0a531beb/rats/agents/environment_creator.py#L408)、[生成 prompt](https://github.com/Playful-RATs/RATs/blob/1fd2ef56857cfde6d5d815fc49a9fe9b0a531beb/rats/prompts/environment_creator.txt#L58)、[runtime 检查](https://github.com/Playful-RATs/RATs/blob/1fd2ef56857cfde6d5d815fc49a9fe9b0a531beb/rats/agents/environment_creator.py#L865)、[穿透阈值](https://github.com/Playful-RATs/RATs/blob/1fd2ef56857cfde6d5d815fc49a9fe9b0a531beb/rats/agents/environment_creator.py#L992)。

### 3.2 已确认的分层检查（D59/D60）

| 层 | 具体检查与证据 | 失败/未知的作用域 |
|---|---|---|
| A. 配置/语义 | 引用与版本完整；单位/坐标合法；资产能力存在；family 核心一致；对象/目标数一致；无矛盾目标；Mix 来源与完成语义正确；运行入口/所需 checker/Oracle profile 具备支持 | 确定的任务定义或能力缺失是 task 全局失败，skip 并留原因；不能无限换 seed 掩盖未实现能力 |
| B. 构建/初始化 | MuJoCo 编译、reset、观测/渲染可用；qpos/qvel/物体状态有限；关节值合法；声明资产/部件/区域真实存在；目标 evaluator 可执行；待完成部分初始未完成 | 编译/全局引用错误按 task 失败；特定初始化异常按 seed 拒绝 |
| C. 初始物理 | 机器人与环境及对象间非预期穿透；合法支撑/装配接触；物体未悬空/掉出工作区；短时保持下无数值爆炸、异常弹飞或不符合声明的漂移 | 每个 candidate seed 检查；显然异常拒绝，证据不足 unknown |
| D. 初步 Oracle | 目标几何可容纳/匹配、关节目标合法；关键操作姿态存在有碰撞检查的 IK 候选；需要时检查局部运动段、携带物体空间与关节扫掠；多目标/阶段没有明确冲突 | 找到所需局部证据可 provisional pass；明确矛盾 fail；搜索未找到解、超时或证据不足 unknown |
| E. 冻结/重开 | D51 筛够 15，超额随机不放回保留；冻结实际配置与初始化；新进程重开还原相同任务和状态；核对所有检查版本与已交付内容一致 | 重开/注册失败不能标为 ready；按实际是 task 或 seed 问题区分 |

短时物理测试以 **1 秒仿真时间**作为已认可的校准起点，在测试副本中沿用该运行配置的保持方式，避免“全零控制”使机器人自身坠落。它不消耗 Player 的 episode，也不改变交付的初始状态；若需要 settling，其定义必须与已有 reset 行为一致。最终时长及漂移/速度阈值须用来源和有效/坏例校准，尚未实测，不能冒称已通过验证。

穿透阈值存入按机器人/资产尺寸与接触用途区分的 profile：保留合法接触、检查不应碰撞的部位，不照抄 RATS 的所有排除规则。用原生有效实例和明确错误实例校准，尤其小型插接件不能套用 30 mm 容差。配置 schema 合法、存在渲染图或目标函数不报错都不足以单独通过。

### 3.3 各类 Oracle 至少要看什么

| Family | 初步证据，均不等于完整成功策略 |
|---|---|
| F01 | 可用抓取部位与夹爪尺寸、接近/抓取/提升关键姿态及局部空间 |
| F02 / F03 | 放置支撑或容器有效空间、目标物与开口的适配；抓取与放下姿态、携带物体的局部通过空间；F03 初始通道开放 |
| F04 | 堆叠支撑区域/姿态与接近空间、没有显然无法保持的组合；局部物理检查不宣称完整接触稳定证明 |
| F05 | 可接触的推面、连续支撑面、推移走廊和末端操作姿态；不能拿“能抓起搬过去”充当推移证据 |
| F06 / F07 / F08 | 匹配装配部件/孔口、插入或穿越几何、预装支架结构、关键方向及局部路径；不同类分别绑定 profile |
| F09 / F10 | 把手可操作、滑动/铰链目标合法、运动扫掠空间与末端连续操作范围 |
| F11a / F11b | 真实旋转/拨杆关节与可接触部位、目标状态范围和运动空间；旋钮与拨杆分别保留 |
| Mix | 根据原结构检查阶段依赖和同一场景中的相互影响；不能将各阶段在互不相关状态下的 IK 通过直接合成整体通过 |

有限次 IK/路径搜索失败只能表示未找到证据，不能证明无解；单次包围盒不匹配也可能因允许旋转而改变，需区分严格矛盾与搜索未知。通过标签建议写“初步必要条件/局部证据通过”，不写“已证明可解”。不要求为每个 candidate seed 训练策略或获得完整成功演示。

按已确认 D51：unknown 换 seed，合格不足 15 继续采样，超额随机保留 15；不看 Player 成败。20 仅是初始候选数示例。必做检查缺证据不能靠 warnings 变成通过；新采样必须继续留存失败/unknown。明确的全局未支持能力与 seed 搜索未知分开；D63 已定运行预算暂不设，不新增累计采样次数/耗时上限后暂停或判无解的规则。已有内层预算和 D52 并发/队列容量保持。

## 4. 生成先验：保留成功条件和失败边界（机制已确认）

按 D65，第一版采用 **版本化样例库＋检索＋参数范围**。已核实的物理限制作为硬约束；样本得到的取值范围、偏好和频率作为带适用条件的经验参考。标注来源、检查版本和样本数，不把少量通过例子当作普遍可行定律。

### 4.0 用户已认可的机制说明

将 benchmark 配置和后来生成的实际结果保存成“配置经验记录”，下次生成相近任务时取出来参考：

| 部分 | 实际动作 | 用处 |
|---|---|---|
| 样例库 | 每条记录保存完整 config、资产、family、场景/目标、候选 seed 与 verifier 分项结果，包括 fail 和 unknown | 能回到具体证据，知道什么组合检查过、什么条件出问题 |
| 版本化 | 保存该记录使用的资产/config/generator/verifier 版本；更新后保留原记录及关联 | 资产碰撞模型或检查阈值改变后，不把旧结果误认为适用于当前版本；必要时重新验证 |
| 检索 | 新任务到来时按 family、操作结构、资产几何/部件与接近条件取少量相关成功例、失败例和未知例 | Generator 得到针对当前组合的配置参考和已知问题，不必读完整历史库 |
| 参数范围 | 给出带来源和适用条件的参数限制或取值参考，例如关节限位、源任务放置范围、验证过的布局取值 | 让生成的数值有依据，并区分硬约束与经验参考 |

例如 F03“将罐子放进开放篮子”（仅用于解释，并非已运行结果）：一条记录保存某组合的 config 和通过的 seeds；另一条记录保存另一布局下机器人初始穿透的失败证据。下一次生成相近 F03 任务时，检索这些记录，参考物体/开口尺寸、空间关系及已出现的问题，再生成新 config 并完整验证。

**参数范围分两类：** 关节限位、已核实的部件尺寸等来自物理定义的约束必须遵守；由过去样本得到的布局范围或偏好是带条件的经验参考。少量离散样本通过，不证明整个区间、其他资产组合或中间布局全部可行，也不能将一次搜索 unknown 写成永久禁用区域。未经单独验证的经验范围不自动成为硬禁令，所有新配置仍过 verifier。

这套记录服务生成端，不替代 task-level AC，也不把 Oracle 过程作为 Player 解法。用户已在理解后认可该机制（D65）；工程上可以先用普通结构化记录和按条件筛选。生成先验仅提供参考，不把 proposer 退回从已存任务 ID 中选题。

### 4.1 三步积累

1. **Benchmark 种子库：** 提取真实资产组合、初始化、目标/checker、区域/关节范围，先验证映射；同底层任务的 robosuite/robomimic/MimicGen 别名不重复增加样本权重。原配置成功经验只支持原组合，不代表任意重组都成立。
2. **分层批量生成：** 覆盖 family、资产组合、空间关系、同类多目标和来源支持的 Mix；先在来源支持范围内变化。样本包括通过、构建失败、物理失败、Oracle fail/unknown，以及采样成本；不只保留最终选中的 15。
3. **检索反馈：** 新生成请求优先取相同 family/目标结构，再按交互部件、几何尺度、支撑/接近条件选邻近样例及失败反例；不能只按对象名称相似检索。既有任务冻结后不被新先验改写。

每条记录建议有：task/config/source/asset 版本，原始生成输出、resolved config、变化维度，候选 seed 数与所有分项结果，最终 15 状态引用，阈值/Oracle 版本，耗时/调用量，适用条件。Oracle 发现的候选路径仅作为生成侧证据，不输入 Player。

### 4.2 可调整的试运行规模建议（助手建议，非用户指定数量）

- 校准组：每个 family 2 个有来源依据的实例，共 **26 个**，检查适配、目标检测和 verifier。
- 第一批经验样本：每个 family **10 个候选 task config，共 130 个**。尽量覆盖多种实际组合，避免只将同一配置的不同 seed 当 10 个任务。
- 每个候选先采 **20 个 seed**；按 D51 继续补足/随机保留，不把 20 当上限。130×20＝2,600 只是首批候选初始化次数，**不是完成任务的总运行预算**，也不含重开和追加样本。
- 提前保留每类 **2 个新组合，共 26 个评估案例**，不进入检索/调阈值。它们用于外层生成评估，不替代或更改现有 Player held-out 协议。

数量的用途是发现格式、资产组合和检查器问题，不是统计充分性的承诺。运行预算按 D63 暂不设，实际成本仍记录。上述数量作为助手可调整的工程建议，在执行计划中列明，不因方案获认可而冒称用户已指定这些数值；本轮不启动运行。

### 4.3 与 Player 成功率分开报告的指标

- 构建成功数 / 所有候选 config 数。
- 物理通过、Oracle 通过与 unknown 的候选 seed 比例，保留全体候选作分母并同时给分阶段条件通过率。
- 获得 15 合格 seed 且完成重开/交付的 task 比例；在明确的统计时点报告已交付、仍在采样/验证、全局失败的数量，pending 不伪装成无解或删除。D63 当前不设预算上限，不生成虚构的预算暂停结果。
- 每个可交付 task 所需的候选 seed 数、耗时、模型调用及来源/family 分布。
- 独立复核发现的坏环境漏检和有效环境误拒；不能只统计 verifier 自报通过率。

这些指标衡量生成效率与初步有效性，不是 D36 的 Player family 成功率、AC 入库率或学习价值。高通过率可能来自过窄/过易布局，必须并列报告实际变化范围和筛选率。

## 5. 外层验收（标准与对照已确认，数量待定，预算暂不设）

### 5.1 必须具备的系统证据

| 检查对象 | 已确认的标准；其中具体数量仍为建议 |
|---|---|
| 目录与提案 | 去重/来源/资产能力/family 映射可追溯；三提案有具体目标和学习问题，按现有规则不同 family；新任务可组合，不只是返回 benchmark ID |
| 生成与语义 | 上述 26 个代表实例各得到 15 个经检查的 seed，共 390 个最终初始化；实际构建并 fresh reopen，关键数值在约定容差内一致；资产、目标、seed 分布与提案一致，未支持的 family 明列未完成 |
| 目标检测 | 每种目标语义构造应成功/应失败状态或事件轨迹；核对多目标、累计完成和必要过程约束，防止错误替身目标、初始已完成、仅距离近等假成功 |
| Environment verifier | 26 个有效代表实例之外加入明确坏例，至少覆盖缺模型/非法引用、穿透、悬空或异常漂移、非法关节目标、已完成目标、不可容纳/不可达、跨 family 前置、重开不一致；固定关键坏例不能被标为通过，搜索未知按 D51 处理 |
| 三任务异步 | 用受控外部回执验证并发 3/未交付 6、整批补 3、先交付 ready、skip 独立推进、seed 续采不阻塞其他任务、新缺口重排和恢复不重复交付；Player 运行容量保持 |
| 内层交接/反馈 | 实际任务可被现有入口接收；读已有结果/最终 admission 更新外部统计，Mix 不覆盖其组件；AC/Player/V/旧 loop 无改动。注册工具对已安装任务的回执不能替代新任务安装与接收证据 |

390 是建议验收样本数，不是已运行数量；校准组可以在冻结前用于调试，但最终验收应针对冻结版本重新验证，并另做未参与调参的新组合抽查。目标检测的正反例和可解性抽查需要与 generator 独立的标签依据，避免同一生成模型自证正确。对存在可靠脚本/已有示范的代表任务可用完整执行作额外核验，不将其设为每个生成 seed 的强制求解器。

### 5.2 先验是否有效：单独比较

在提前冻结的 26 个新组合案例上，以相同任务意图/资产候选、generator、verifier 和资源口径比较：

- A：仅 benchmark 配置先验。
- B：benchmark 配置先验＋批量生成的通过/失败经验检索。

对照期间冻结检索库与检查器，不把评估结果即时加入先验。比较获得 15 seed 的比例/成本、独立审查的无效环境比例和实际组合覆盖；采用配对案例并报告样本量与不确定性。26 例仅适合作初步判断，不能预先承诺显著性，也不建议现在凭空规定“提升 10% 才合格”。

**已确认分别报告两种结论（D61/D62）：** 系统满足已约定生成/筛选/交接规则；生成先验在新组合上有收益。后者若无收益应如实报告并调整方法，不能用系统测试通过冒充研究收益；没有增加未经约定的收益百分比门槛。

AC/Player 学习提升由现有 loop 的实际输出支持，沿用其既有协议；本计划不增加或修改内层对照/经验注入/迁移实验。外层能交付和正确读反馈，不意味着每个 family 都已有入库 AC，也不保证所有任务都被 Player 解决。

## 6. 确认结果与剩余工作

- Config/verifier/验收已按 D56–D62 确认，Q12/Q16/Q19 的设计选择关闭。样本数量继续 Q14；本轮 D63 已定预算暂不设，不重复询问验收方向或预算上限。
- Q02/Q04/Q15 转为由调查解决：真实字段/参数、资产适配和现有接口兼容由助手落实；若涉及无法查得的实际尺寸或真实范围冲突，再呈报具体问题。该状态不表示已经验证可运行。
- Q14 已按 D65 确认先验方案；26/130/26 作为可调整的试运行建议由助手整理到执行计划，不再将它当作本轮核心需求问答。预算用尽暂停提议已撤下，成本记录与 D51 续采保持。
- Q11 已按 D64 关闭；Q17/Q18 的排序、最终 prompt/output 由助手按已定需求落实并列明工程选择，核心设计提问收尾。AC/Player/V/loop 不改，实际接口/来源调查仍未完成。
