# Schema 之外的语义校验与文件合同

`contracts.schema.json` 是正式 v1 字段合同。JSON Schema 检查形状、类型、数量和枚举；下列是确定性代码必须追加的断言，不能交给 LLM 判断。`$defs` 可各自作为对应 prompt 的 OUTPUT_SCHEMA 展开。当前根 schema 接受所有列出的顶层文档类型；生产命令必须指定期望的文档类型，不能用“任何类型都合法”替代类型检查。

1. 生产输入/输出 `example_only=false`；example_only=true 仅在 fixture 测试启用，禁止登记为 ready/admission。拒绝非有限数、重复 JSON keys、路径逃逸和文件哈希不符。
2. 在family目录/输入快照中，`family_ids` 和 `families` 正好覆盖 F01–F10、F11a、F11b、Mix，各一次。正常提案slot在未分配的coverage输入可以为空；propose前必须恰好三个，slot_id/family各不重复。该唯一性不约束离线验收matrix的case/task/seed；验收允许同family多行且并行运行，不设family级锁。
3. `batch.proposals` 与 binding slots 一一对应。proposed 必须 task 非 null、reason_codes 空；unsupported 必须 task=null、reason_codes 非空。所有 task_id 唯一，任务 family/purpose/gap 不可换槽。
4. 提案及 resolved 所有 source/structure/asset/profile/manifest/证据 ID 都解析到当前快照；不可用 candidate_only 资产。不能拿另一个版本的 checker 名字冒充同一版本。所有 `source_refs` 都在已锁来源目录，不接受模型新编网址。
5. entities、goal condition 和关系节点唯一且完整。目标 subject 为实体，target 为实体或已登记的实体部件；workspace.* 由 workspace profile 提供。没有自支撑/自包含、悬空引用或非法关系环。
6. Structure 的 roles/initial_conditions/operation_graph/goal_template/fixed_requirements 必须完整投影到 task_space；Asset.parts 为可引用的语义部件表，未声明的部件名拒绝。references[0] 提供主要结构依据，role_bindings覆盖任务核心角色；独立场景背景实体仍需资产和初始化绑定，但不要求属于核心角色。角色数量约束必须有具体结构/物理依据，不将单目标样例上限当全family上限。Mix按D67显式记录各阶段来源与新目标图；待U01版本化composition schema。`goal.order_edges` 两端存在、无自环/环；非 ordered_events 的 order_edges 必须为空。ordered_events 依赖必须有 source structure 依据；不是依据 LLM 的常识或示范顺序。process_constraints 只能引用注册 checker；F05 必含推移过程检测。
7. 按操作/初态图检查基础 family 不引入其他核心；Mix允许来源/资产支持的步骤组合或增减，检查各阶段来源、必要前置、物体状态相容与无环依赖，不要求与单个源结构同构。同类多目标不因数量>1被自动判 Mix。
8. `generator.status=resolved` 必须 config 非 null、diagnostics 无错误；skip 必须 config=null、diagnostics 非空。config.definition 必须与 approved task **结构化完全一致**，不能生成后篡改语义。绑定覆盖 entities 且无多余实体，profile ID一致。
9. 每个 initialization 实体恰好一行；姿态轴、中心、采样半径、关节范围均符合 asset/profile；constant 的区间两端相等，uniform 下界≤上界。量纲由关节类型决定。`parameter_sources` JSON pointer 存在，必须覆盖所有被选择的数值，父对象引用可覆盖其全部子字段，但不能笼统引用整个文档。
10. 定义 schema 允许的数值只是格式上限；不能代替 profile 合法域和实际 15-seed 的5 cm/15°注册检查。yaw 半径为0表示固定 native orientation，不能省略实际姿态绑定。
11. build manifest 的每个路径是允许 artifact 根内可读文件，引用文件哈希为真实 SHA-256；依赖闭包不存在重名/缺失；binding_map 恰好覆盖 entities。编译器版本、配置、资产适配、运行库、目标 checker 和插件代码一起冻结。任务指纹按 final-spec §4 计算，不接受模型自报 hash。
12. verifier global/seed scope 与 seed=null/非null一致。必检都有报告；not_applicable 要由 profile 指定，required 不得为 not_applicable。任何fail→fail；无fail但required unknown→unknown；仅必检全pass才pass。检查报告要绑定相同 config_hash。
13. SeedManifest 的 candidate/pass/selected ID 集不重复，pass⊆candidate，selected⊆pass，selected正好15；100%使用物理/Oracle pass，无Player统计字段。保留选择 RNG和算法版本，以同一 passed set 重算可重现；manifest 中 selected 按 seed 升序输出以稳定下游顺序。所有 state/report/reopen 真实 hash可验证。
14. selection 在**当前工作块全部候选检查完毕后**发生；不能提前截取前15。少于15继续采样，unknown不计pass，没有累计最大seed尝试数。续采不构成新task，不能靠重新命名清空历史失败成本。
15. metric 中 successes≤trials且trials=15；solved 要 successes=15且solve_iterations非null，budget_exhausted 的 solve_iterations=null。视角不可混用；同task在同视角只聚合一次，denominator/task_ids/mean互相一致。对无 canonical guided 的 task 必须列 missing，不能填0、最后一轮或最佳一轮。
16. final admission 引用必须来自原 library，而不是模型、round ACCEPT或ready环境。delivery语义family对应外部task映射，inner registered family仍为原task_family_v1；原验证器再次通过后才能调用start。
17. gap_id 只能来自同一冻结snapshot中的gap_candidates；用规范化条件键生成，不按措辞或证据时间改名。family计数/last_selected和gap历史序号需与snapshot一致；新10/15不越过旧5/15，同桶完整后续≥14/15方可关闭成功率gap，missing或不同条件不能关闭。
18. `Delivery.status=delivered` 必须有原入口回执并能查到同branch、同任务、同冻结family；ready/delivering 的receipt不得伪造。最终任务未成功入库与“外部交付失败”不是同一种错误。

## 额外持久化合同

D68贯穿全部合同：数量、资产/几何、布局/初态、背景、多目标配对和Mix范围须有benchmark/场景依据；推荐范围与真实硬边界分开，不由单个样例的`max_count`/`max_conditions`推导全类上限。U01/U02须同步版本化相关schema、投影、validator、prompt和样例，并验证合法的范围内部变化能完整传到真实构建。当前缺支持应报明确实现缺口，不能反过来改窄产品合同或删掉必需验收项。已有真实物理与原loop约束继续检查。

这些是确定性内部文件，不由模型自由输出；E01 在实现中增加对应 schema 和 fixture，字段在这里已定，不需再讨论研究语义。

| 类型/文件 | 必需字段与约束 |
|---|---|
| `asset_manifest_v1` | asset_ref、source repo/commit/paths/hashes/license_ref、adapter_version、status(candidate_only/buildable)、scale_to_m、axis_transform、native_orientation、visual/collision文件引用、physical_profile_ref、body/joint/site/geom绑定、affordances（有geom/尺寸证据）、calibration_ref；资料不全不得buildable |
| `runtime_lock_v1` | Python/ASPIRE/LIBERO/robosuite/MuJoCo commit或版本及hash，plugin版本/依赖hash，robot/gripper/controller/cameras，init_mode=seeded、registry文件hash、原gate相关环境、GPU/渲染profile；不含密钥 |
| `structure_catalog_v1` | canonical ID、别名列表、source snapshot、family/components、init assumptions、目标图/模式/顺序/过程要求、允许变化、必要affordance/checker、source差异；同族不自动合并 |
| `profile_v1` | profile_id/version/kind/units/frame、适用asset/structure/runtime、参数硬域及每条真实物理/接口/用户依据、来源观察范围、生成推荐范围、已校准适用域、算法默认值、source/校准引用、required checks、allowed contact pairs、enabled；各类范围须区分，不由样例数量或实现缺口生成产品硬界；LLM只选择引用，U01同步版本化schema与样例 |
| `outer_runtime_v1` | private_root、artifact_root、catalog/lock refs、runner inbox/capacity源、llm request/response根、外部worker=3、unhanded=6、seed_chunk=20、rng_seed；无累计budget字段；既有model/effort/GPU/fixed_rounds/prior设置只从运行方继承 |
| `llm_request_v1` | request_id、stage(coverage/propose/review/resolve)、snapshot/ref、prompt/ref/hash、output_schema_ref、model_config_ref、output_path；响应封装request_id、raw_response_ref、provider_receipt_ref；只能匹配一次请求 |
| `runner_capacity_v1` | snapshot_id、observed_at、available_slots、runner-owned model/effort/GPU/fixed_rounds/context模板、expiry；缺失/过期时不擅自dispatch，记录awaiting_runner |
| `task_summary_v1` | 外部task/semantic_family/innerbranch、phase、baseline_final或null、canonical_guided或null及缺失原因、round evidence refs、final admission或null、last_seen；不改原记录 |
| `prior_record_v1` | prior_id、split(calibration/prior/holdout)、task/结构/资产/配置/runtime/profile hashes、result(pass/fail/unknown/pending/skip)、诊断与成本、可检索摘要；holdout永不进入训练索引 |

原 `context.json`、`campaign.json`、`family.json` 和 registration 收据保持各自原格式，**不加入 schema_version 或外层字段以致破坏兼容**。它们的真实样例由 E03/E06 调用原入口生成后冻结；本文不手造 registration 证据。

## task_composition_v1 合同实现

`TaskDefinition.composition` 是可选的版本化扩展，`stages` 每行必须包含 `stage_id/family/condition_ids/source_structure_id/source_operation_id/role_bindings/change_reason`；`dependencies` 每行包含 `before/after/basis_ref`。stage 的来源与角色绑定必须在 task.references 中唯一对应，每个 goal condition 恰好归属一个阶段，谓词、实体/部件和操作 family 与来源对应。允许重复、组合或省略整个有来源阶段，不允许省略所选单操作内的必要目标。保留阶段之间的源依赖不能丢失，新增依赖需要目录内来源或几何依据。物理前置与状态相容性仍由公共 verifier 负责，schema/图检查不是可解性证明。

同族任务也可用该合同显式表达多目标配对。旧任务未提供 composition 时保留旧来源模板解释，避免改变历史冻结定义。新增 quantity_policy 分开记录来源观察、建议范围与硬界；max=null 表示不在目录层虚构固定数量上限，仍需逐场景几何、运行协议和校准适用域通过。派生 composable 结构保持 candidate_only，不能继承单模型校准作为扩大范围的证明。

`examples/12-composition-task.json` 是 example_only 字段示例，不能作为生产来源或物理证据。

### Explicit open source position bounds

`ParameterDomain.lower` / `upper` may contain `null` only for `position_m` with a nonempty `open_bound_basis`. Null denotes an explicit absence of a source-backed scalar hard endpoint; it never permits a missing or nonfinite resolved position. `recommended_lower` / `recommended_upper` preserve source workspace/layout guidance and are not hard limits. All cumulative finite bounds still apply. Joint limits, units, rotations and relative seed-dispersion domains remain numeric and strict. Source-fixed fixtures and their supported descendants must not acquire invented table-height or robot-reach limits; actual relation/geometry checks still apply, and task interactions receive their own native reach checks.
