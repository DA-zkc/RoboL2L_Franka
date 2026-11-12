# 最终规格：外层任务生成与交付 v1.0

2026-11-11修订。与 `implement plan.md` 的 D01–D68 一起作为实施依据；字段、算法和工程默认值由本次整理落实，不冒称用户逐字批准。完整提示词见 `final-prompts.md`，机器格式见 `contracts.schema.json`，样例见 `examples/`，代码证据见 `compatibility-audit.md`，执行步骤见 `execution-plan.md`。D67/D68的新合同须在U01/U02同步到schema、样例与运行prompt；当前实现与已运行测试见implementation-status.md。

**禁止未经批准收窄自由度（D68）：** 全部实现层以所选benchmark为依据提供可配置的数量/对象/场景/关系/完成方式范围；适用时为1–n，n须有来源和场景依据，语义最低数量保留。来源观察、生成建议、实际物理/接口硬界与已校准范围分别记录；样例最小数量、缺少经验、当前算法或资产缺口都不能自动变成family硬限制。实现缺口须补齐并保留在验收矩阵；不能删物体/目标、缩成单源单物体、限制Mix或删除检查来宣布完成。确需改变已允许的产品范围，必须先说明依据与影响并取得用户明确批准。

**并行范围：** 全部公共能力实现后，按execution-plan §0.3–0.4在同一资源队列中并行验收所有family，包括同family的不同case/seed。正常提案的3槽、同family不重复、worker=3及unhanded≤6不限制离线验收；仅保留真实数据/校准/冻结依赖及资源容量，原AC/Player/V顺序与容量不改。

## 1. 系统边界与数据流

固定底座 Panda＋原夹爪、MuJoCo。12 个基础 family＋Mix；family 定义与完整来源映射沿用 `task-family-review.md`、`benchmark-task-mapping.md`。每个生成 task 独立进入现有 task-level AC loop。只有最终 admission 覆盖它所属的 family，Mix 不覆盖组成类。

```text
现有 loop 的只读摘要、admission、外部任务历史
  → 五块输入快照 → 学习缺口分析 → 确定性分配三个不同 family
  → proposer 组合三个完整任务 → 结构/语义审查与重复检查
  → generator 填写统一 config → 确定性编译与环境构建
  → 物理及分 family Oracle → 随机保留 15 个合格 seed
  → 原入口注册/重开 → 冻结交付包 → 现有 runner / AC–Player–V loop
```

不调用旧 `MetaLoop.submit_tg/deliver_family` 来执行新 proposer：旧入口仍有 source 唯一性和单名额约束。新模块只调用现有 `BranchStore.start/status/library` 和原注册工具；不改 `acv/`、`player/`、ASPIRE 的 Player 工具 API、prompt、比较、预算、入库或内部记录。原 Coach/Meta 行为不改，新 proposer 的训练期输入不含 Global Meta-library。Oracle 数据留在生成侧。

## 2. 五类输入和学习证据

只有五个业务输入块；外围 `schema_version/example_only/snapshot_id` 是封装元数据。

| 块 | 具体内容 | 来源和限制 |
|---|---|---|
| `research_contract` | Panda/夹爪、13 类、每批 3、D45 边界、L1–L7、输出 schema 版本 | 版本化研究配置；不让模型重写 |
| `task_space` | family 核心与禁入结构、完整任务的角色/初态/操作图/目标模板、资产与具名部件/affordance、runtime/checker/oracle 能力、检索先验、三个 slot | 新目录及确定性调度；`candidate_only` 资产不能进入可交付提案 |
| `ac_experiences` | task-level AC 的 Strategic/Tactical 摘要、适用条件、限制、验证状态、最终 admission、证据引用 | 现有 candidate/admission；缺反例、未知结论就留空，不编造 |
| `feedback_summaries` | baseline/guided 终态指标、逐轮事实、可用性、family 聚合、具体失败条件、生成失败 | 原 V/结果引用与生成侧报告；不读取 raw trace、不拼接不同 RSI 版本的成功 seed |
| `task_history` | 所有已提出/保留/生成/交付/结束任务、规范化身份、相似条件、未交付队列、runner 容量、版本/成本 | 外部数据库；提案、环境有效、Player 成功、V ACCEPT、最终入库独立记录 |

L1–L7 依次为：识别未知与学习方向；观察和状态判断；失败诊断、修订与验证；同类多目标学习组织；减少无信息探索；经验适用范围与同族迁移；Mix 阶段协调。问题应能由后续既有学习记录支持或反驳，不写成机械臂动作清单，也不规定 AC 必须得出的结论。

`evidence_refs` 只引用本次快照中已经存在的记录 ID；`trace_refs` 仅作出处，模型无自动读取权。旧技能/工具清单只是声明，不是成功率证据。冷启动可依据未覆盖状态提出学习问题，不伪造历史失败。

目录向输入的投影不能只给名称：`Structure` 必须包含 `roles/initial_conditions/operation_graph/goal_template/fixed_requirements`；`Asset.parts` 给出允许引用的 joint/site/region/port 等**语义部件名**和 profile，不能让模型猜 `middle_drawer` 或 `interior` 是否存在。`references[0]` 是主要参考；基础family保留核心语义，角色绑定到实体列表，背景distractor不强塞进核心角色。来源单任务的数量不自动成为全family上限。Mix按D67允许来源支持的步骤组合/增减，逐阶段绑定来源操作、角色与新目标，明确必要依赖；不再要求与单个原图同构。目标数量和配对显式表达，不能机械笛卡尔展开。版本化composition合同见implement plan §4.1.2，需U01同步schema。

## 3. 只读结果和确定性调度

### 3.1 统计口径

`covered(F)`：`BranchStore.library()` 中存在映射到 F 的最终 admission。中途 ACCEPT 不算；重复消费同一 admission 幂等。

对每个视角分别计算 `S(F)=sum(final_successes/15)/n`。成员必须学习已结束、终态指标完整、属于唯一完整 task；生成失败/排队/运行中不计，AC 未入库本身不是排除条件。保存 `n`、task IDs、缺失数量和每个 task 的值，不只保存平均数。14/15 或 15/15 是 task 级“很高”，不是 V solved；没有新增 family 均值硬阈值。

读取方法：baseline 取该 branch 唯一基线；有 admission 的 guided 取 admission 指定 winner 对应 verdict 的 `guided`。无 admission 且原接口未指定 canonical guided 时，保留每轮指标，`guided_final=null, reason=canonical_result_unavailable`；不得取最后一轮或最佳一轮冒充最终结果。将来原运行方提供可校验的 canonical 引用时才能补入聚合，不在本项目新增内层选取规则。baseline 的可用最终结果仍照常计入。报告必须标明两个视角分母不同，不能将 guided 子集称为全部已结束任务的表现。

逐轮 guided 中明确存在的失败可以作为待研究条件证据，注明 round 和 `noncanonical`；它不能代替 task 最终成功率或让缺失 task 被算成零分。该接口局限不阻塞覆盖和有证据的其他缺口调度。

### 3.2 排序算法

先构造每个 family 的候选理由集合，最终每批最多选其中一个。顺序：

1. **覆盖**：尚无 admission 且本轮有可构建结构/资产的 family；先处理新暴露且尚未响应的覆盖缺口，同级按在途数量少、历史覆盖提案数少、最久未选、family ID 排序。任何在途任务都不使其变为 covered。
2. **成功率**：已有完整终态结果显示某 task 少于 14/15，或存在尚未响应的具体新失败条件。优先 guided 仍存在的问题，再用 baseline；相同视角按薄弱 task 的成功率从低到高，再 family 均值从低到高，新反馈、最久未选、family ID 破同分。只有逐轮非 canonical 证据时，作为 `unscored_success_gap` 放在该视角可量化缺口之后，不赋伪数值。
3. **效率／迁移**：没有前两项可选的 family 中，优先未 solved 但已有 14/15 的剩余可靠性问题，其后是 solved 但 `solve_iterations` 更大者，再到有条件变化依据的迁移问题。同类未 solved 不伪造 solve_iterations；相同预算时用现有 final_successes，缺失效率不等于高效。

在更高优先级中仍有未选的不同 family 时不挪名额给低优先级。“新缺口优先处理”落实为收到新证据即重新分配，不维持旧效率配额；**同一视角的量化成功率候选仍先按成功率升序，新旧只破数值同分**。例如旧guided缺口5/15、新guided缺口10/15，先5/15；新10/15会优先于效率任务，但不越过5/15。一次选满三个不同family；1–2个未覆盖各取一个，其余先补成功率再效率。Mix与其他family同样竞争，不预留槽位，按最新D48每批最多一个。

本批三项 slot 的 `family/purpose/gap_id` 由调度器固定。LLM 可以指出不支持并让该项 skip，不能私自重新分配。少于三个可支持的不同 family 时输出外部 `waiting_for_task_space`，不伪造第三类、不退化为重复 family。能力状态不等于覆盖状态；须在投产门完成全部 13 类代表构建，不能以长期隐藏不支持类冒充全面覆盖。

`gap_id` 由外部 evidence reducer 生成，coverage模型只能引用 `feedback_summaries.gap_candidates` 中的ID。覆盖缺口键为(family,coverage)；其他键为(family,purpose,perspective,按排序规范化的condition_refs)。condition_refs来自已冻结任务的结构/目标模式/数量、资产affordance和几何profile、场景关系及初始化条件profile；不使用自然语言措辞、响应时间或最新evidence ID作为身份。新证据更新同一key，不创建“改写句子后的新gap”。归一化后以SHA-256生成ID，family覆盖也可用同一hash算法。

冻结快照包括 evidence.seq、gap的first_seen_seq/last_evidence_seq/last_response_seq，以及family的pending_count/coverage_proposal_count/last_selected_seq和覆盖证据。history task含purpose/gap_id/proposal_seq/updated_seq；来自同一SQLite读事务，不让scheduler另读变化中的日志。`last_response_seq`在任务原子预留时更新，不在每次模型重试更新。新证据序号大于最后响应序号才算有新未响应证据。

提案被提出只记responded，不抹去未解决事实。为避免历史失败永久压住效率名额，active gap有显式生命周期（工程落实）：覆盖只由最终admission关闭；成功率gap只有其**同条件桶、同视角**的后续完整终态响应任务达到≥14/15才转resolved，且更晚负面证据立即重开；不同条件、非canonical轮次或missing不能关闭。原失败task仍留在family等权统计，resolved不改历史分数，也不证明原task被重新解决或AC已跨任务因果迁移。效率/迁移gap按响应记录与最新证据更新，不因投过一个提案就宣称效率最优。相似候选降权在同一调度优先级内使用，不能压过更低的实测成功率。

## 4. 统一 config：语义定义与构建结果

序列化为 UTF-8 JSON，schema `2020-12`；禁止 NaN/Infinity 和额外字段。schema 检查之后还必须做引用、几何、语义和真实构建检查。`contracts.schema.json` 包含完整字段定义；`examples/` 给出五块输入、三提案、generator、检查、冻结与交付的连贯样例。

| 层 | 内容 | 谁有权填写 |
|---|---|---|
| `task_definition_v1` | task/family/purpose、学习问题和证据、参考结构、资产实例角色、场景关系、参数 profile 选择、目标模式/条件/过程约束 | proposer；不能提供 raw XML/Python 或物理常数 |
| `resolved_config_v1` | 原 definition、真实引用绑定、以米/弧度表示的中心及采样范围、目标命名绑定、构建器和全部 profile 版本、参数来源 | generator 选允许的布局值；编译器解析模型路径和常数 |
| `build_manifest` | native BDDL/MJCF 路径和哈希、依赖闭包、资产实例→body/joint/site/geom 名称、runtime lock、checker 实现哈希 | 确定性构建器；模型不能声称已生成/验证 |
| `seed_manifest_v1` | 验证的候选全集、抽样记录、最终 15 个不同 seed、实际 reset 状态与重开引用 | verifier/冻结器；冻结后不回写 |
| `delivery_v1` | 外部 task/family→原 branch、registered family、context、campaign、完整 bundle 哈希 | delivery adapter；原 family 文件格式不新增字段 |

`task_definition` 固定对象及角色、目标集合/数量、支撑/障碍关系、初始分布所用参数profile和条件。生成器选择的确切数值补全后，由编译器将最终物理身份写入 `build_manifest.task_fingerprint`。两阶段都查重：提案语义指纹用于识别重复意图、历史引用和相似排序；只有所有影响任务的参数均已被profile唯一固定时，才可在提案阶段判定完全重复。仍有合法布局自由度时，不能仅因同资产/同profile就硬拒绝；resolve后必须比较最终分布/关系/目标等的完整指纹，完全相同则在构建前skip。这样改名不能绕过去重，也不会误杀同结构下有不同条件的新布局。

规范化包括实例角色重命名、无序集合排序、解析 profile/资产版本、SI 单位、目标图及场景图、全部初始化分布和物理/检测版本。排除 task ID、语言措辞、seed 值、证据、用途和日志。浮点按 JSON 精确规范化，不用粗量化把有意义条件吞掉；单独的近似签名用于相似降权，不作硬拒绝。源别名先归 canonical structure。重复检查范围包含保留、在途、曾生成和历史提议的任务；同一任务续采/恢复是相同 task 的事件。

基础 family 的必需核心操作集合只能等于本类；抓取、接近、退让等辅助动作不自动新增类别，但必须开抽屉、开盖、装架、搬开障碍等其他核心不能作为“简单前置”绕过。Mix按D67可合理组合、增减有来源支持的步骤，并显式定义新任务的阶段、必要依赖和完成方式；不要求与一条原source structure完全一致。阶段新增/删除后不得遗留矛盾目标或缺少必需前置。背景/干扰物可以增加，不因此自动改变family。

三种 goal mode：`simultaneous_terminal`（当前同时成立）、`achievement_set`（曾完成条件的集合）、`ordered_events`（有来源的偏序边）。未规定顺序时不从示范加顺序。`goal.checker_profile` 绑定可执行判据，模型不能改容差。目标语言必须准确描述生成判据，不能把自己更严格的新判据称为原 benchmark 的完全复刻。F05 强制保留可检测的平面推移过程；F06/07/08 使用不同结构判据。

### 4.1 参数职责与 seed

`runtime_profile` 固定 Panda、夹爪、底座/工作台、控制与相机，继承当前 ASPIRE 已工作的运行版本。`asset` 提供 SI 变换、质量/惯量/碰撞/关节和 affordance。`checker_profile` 提供目标阈值；`verification_profile` 提供环境检查。生成模型只能在 layout/initialization profile 的可选域内填写中心和分布，所有数值需 `parameter_sources`。经验区间是软建议，物理/接口约束是硬要求。

具名关节的生成参数域用 `field=joints`、精确 `joint_ref`、单元素 `lower/upper` 和 `unit=m|rad` 表达。每个实际joint part必须提供该part的physical profile域；一个具体task可在合法域内选择其学习问题所需的初始范围，冻结后保持不变，但不能将这个task的较窄范围提升为family硬界。只有具备真实物理、现有接口或用户明确范围决定依据的hard domains才累积生效，不能用后面的宽域覆盖真实源限制；样例数量、算法仅支持box、经验样本覆盖范围不能因写入profile而自动成为产品硬界。每个数值须引用实际授权该域的profile。常量分布两端相同；非恒定关节区间还需task和asset均显式允许`articulation_qpos`。原生编译器再核对源实际名称、轴、类型与限位。同一资产的多实例可在具名joint part中声明字面`{entity}`占位符，按已批准实体ID展开；域中的`joint_ref`必须给展开后的具体名，拒绝其他花括号表达式与展开后的重名。

15 seeds 只改变同一冻结规则内的初始物体位姿及显式允许的 articulation 状态；不改变机器人、资产、物体数、主目标、过程约束、相机或物理参数。当前交付 profile 对物体位置/姿态施加原接口 ≤5 cm／15°；工程默认每对象位置采样半径 ≤2 cm、朝向偏差 ≤5°，使围绕实测均值仍留有余量。其他更宽 profile 必须在冻结前实际满足原注册限制，否则 skip，不能静默收窄已提议的任务。关节采样只在 source 支持的具名区间，必须保持 family 前置条件；原工具逐 seed 记录并检查重开，不将其伪装成 source 全部随机维度均已支持。

开发 seed 从 1001 起顺序候选，跳过运行方声明的原 heldout/unseen seed 集；20 个为单次工作块默认值，没有总采样上限。固定每 task 的选择 RNG，当前工作块结束后若合格超过 15，用均匀不放回抽样保留 15（不得取最容易或前 15）。少于 15 则继续下一块。物理/Oracle 为 unknown 的 seed 换样；重复的 seed ID 不重复验证或计数。

unknown换样用于这个seed的物理/可达性结论无法确定。检查器未实现、缺适用profile或证据采集进程失败须记录为相应实现/校准/执行阶段的问题，按既有失败恢复或生成skip处理；待校准任务不占着场景空转。不能无限换seed掩盖与seed无关的缺能力，不能因此删掉family验收项；其他已就绪任务继续运行。这里不新增尝试次数或累计预算上限。

生成suite必须附真实采集且哈希冻结的非空原生初始状态资料，以满足现有registry；正式运行仍使用ASPIRE既有 `init_mode=seeded`，不靠saved-state取模制造 15 个不同数字却同一布局；冻结真实状态用于审计和重开，正式 Player 仍按原 seeded 路径 reset。保留原 unseen/heldout 规则和入口，生成的分布须支持这些 seed；不根据评测结果筛掉/替换它们。

## 5. 异步和交付的精确行为

外部状态：`reserved → generating → verifying → ready → delivering → delivered`；全局生成错误到 `skipped`，服务崩溃到可恢复 `interrupted`。`ready` 只在真实检查、15 seeds、注册重开和哈希冻结全部成功后出现。学习状态另读 `baseline/ac/guided/accepted/discarded`，不复制/驱动内部状态机。

SQLite 独立库：`tasks`（唯一task ID、proposal指纹普通索引、非null resolved指纹唯一约束）、`batches`、`events`、`gaps`、`seed_checks`、`artifacts`、`deliveries`、`feedback_snapshots`、`admission_links`。任务和容量预留在一个事务完成；3个外部worker，所有未交付活任务总数最多6。每个seed工作块完成后释放计算资源并可重新排队，长期续采不得独占所有worker。事务锁只覆盖元数据，不覆盖LLM或仿真执行。

有 runner 空位先交付适合的新缺口 ready 任务；没有合适 ready 且余量 ≥3 才整批 propose。一个生成失败就 skip，不要求另两个等待。新反馈重排未交付队列；不取消已运行的 loop。跨批同 family 可出现，按在途数量破同分，不把在途等同覆盖。

`RunnerCapacity` 读取运行方已有的可用槽位及 model/effort/GPU/round 设置，不能自己设 Player 并发数。给运行方两个外部集成方法：`take_ready(capacity_snapshot) -> DeliveryEnvelope[]`、`ack_started(delivery_id, branch_id, receipt)`；内层无需添加新接口。没有自动 runner connector 时落地 inbox 由既有 coordinator 消费，必须显式显示 `awaiting_runner`，不能把 BranchStore.start 的“已备好 handoff”当作 Player 已运行。

交付顺序：验证 bundle → 为本 task 建独立 run_root → 复制原运行方 campaign 设置，仅用最终 15 seeds 填写已有 `dev_seeds` 字段 → 写原 `context.build` 所需字段 → 调用 `BranchStore.start` → 保存原回执并确认 inbox。branch ID 由 task ID 稳定派生，重试前查 status；同 ID 同内容幂等，不同内容拒绝。提交后崩溃也不能生成第二个 branch。不改变 prior_skill_library、unseen/heldout、seed_workers、模型、effort 或 fixed_rounds。

`ready` 环境的 goal/checker/state evidence 仍私有；交给 Player 的内容仅为原任务入口正常公开的任务指令、观察和现有 handoff。不把 Oracle 位姿、路径、成功示范、特权 object state 塞进 prompt、技能库或 guidance。

## 6. 版本化先验

每次尝试保存来源、definition/resolved、资产和 profile 哈希、检索命中、候选检查 pass/fail/unknown、skip 原因和成本；与 AC library 分库。相同版本才可直接复用统计，不兼容旧版本仅作文字参考，不能跳过新 verifier。

检索先过滤 family、结构能力、geometry/affordance 和 runtime 兼容，再按相同结构、相近尺寸/孔腔/关节、布局条件排序。返回最多 5 个正例和 5 个相关反例的精炼配置摘要，完整件只供 generator 编译器；数量是工程默认，不是外层运行预算。没有适配样例时明确 cold start，不发明参数范围。

试运行固定默认清单：13 类×2=26 个校准任务（每类来源忠实例＋变化例）；13 类×10=130 个先验积累候选；13 类×2=26 个评估新组合，每个评估组合对 A/B 各运行一次。每个有效任务最终 15 dev seeds；这些数量是可调整且需记录版本的实施初值，不是统计充分性承诺。校准坏例另列，不能把故意坏环境混入有效率分母。评估清单在生成先验前按语义指纹和相似结构冻结，实例和 seed 不得反向流入先验或调参。

A 仅 benchmark 先验，B 加生成先验；同任务条件、候选抽样流、checker、runtime、模型设置，除 prior 之外都固定。分别报告 resolved/可交付比例、失败/unknown、每交付任务成本、待续采任务和独立复核错误。不设改善百分比硬门槛；无收益也如实报告，不能以系统测试通过冒充先验有效。没有累计预算暂停阈值，执行人明确结束的观察窗口中仍在续采者标为 pending，不能记失败或从分母悄悄删除。

## 7. 完成定义

完整实现需：全部 13 类代表环境可由原入口重开；所有可交付任务有 15 个合格 seed 和冻结证据；目标正反例及 verifier 坏例通过；三任务调度/异步/重复/恢复/反馈归属满足测试；内层代码保持原样。候选但未具备物理资料的自有资产如实保留 candidate_only，不冒充通过。跨任务迁移或先验提升只有实际证据支持时才能声称。

用户已授权按该规格实施，并在生成环境验证后启动既有loop的训练验收；具体状态与证据见implementation-status.md。
