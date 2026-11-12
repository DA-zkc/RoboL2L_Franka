## 最新运行补充：独立检查并行和统一资源预算

2026-11-12 用户明确要求公共检查内部也并行，保持原 D59/U03 必要条件和局部 witness、原物理阈值、候选集合及原 AC/Player/V 不变。执行方案与全流程依赖表见 [公共并行实施计划](../2026-11-12-native-parallel-budget.md)。独立 task/seed/negative/capture 沿现有 DAG 并行；同 stage 的条件与 source/target 候选使用一个持久 worker pool、按原候选顺序归并。stage 前驱构型、单次 IK/closure/sweep 的原算法和控制器物理时间序列保持必要顺序。

所有实际 native 子进程和内部 worker 共用 artifact root 的跨进程 scene/CPU/内存租约，总 32 场景，禁止外层32再各开4。4 worker 是可配置起始运行值，预算不足时在原 scene 串行，不作为任务限制。保留串行冻结 d315 完整结果；新 da3c7471 的同 F08source1002 完整诊断307.944s（原891.565s），2.8952倍；17项聚合状态/原因/required一致且均unknown。独立深审确认7个raw measurement完整字典/SHA及原500步hold序列完全相等，实际status的scope合同通过，qualification仍拒绝3项unknown。诊断不写正式 cache、不作为全 family qualification。最新实证与边界见 implementation-status.md 顶部；下方旧主图、补槽和固定锁描述是历史证据，不能当作当前进程仍存活的证明。

## 历史运行补充：保留原生版本与证据的空槽利用

主校准图使用固定case/GPU绑定，某资源全部native检查完成后，其他资源的待检seed仍可能排队。允许独立公共operational helper预执行这些**已经存在**的待检seed，不新增任务域、不修改冻结native或原AC/Player/V。

- 执行前证明被回收资源的compile/prepare/global/negative均完成、每case已有20个实际有效seed，且当前公共round逻辑不会再为这些case续采；assemble不启动native。以此计算主图未来native并发上界。
- 补槽上限为32减该上界。本轮GPU4原native工作完成，主图未来最多28，补充一批最多4个；总数仍不超过32。每个目标GPU最多额外1个，并核验显存余量；每卡4只是原分配方式，此时部分卡可临时5个，不能伪称仍8×4同时占用。
- 原build/config/policy/runtime/seed及collection mode必须完全相同，不重seal引用、不换GPU/CUDA映射。使用同冻结公共NativeVerifierCallbacks及其owner.lock；并发同请求等待原锁，不产生双重native计算。
- 补槽工具有独占owner和独立plan/start/end/result记录；只发布原公共内容寻址native结果，禁止写主checkpoint、伪造完成状态。必须由原主图重新核验并消费同一结果后，才计主图job完成。
- 这不是新的family执行器或资格捷径。若资源证明、输入版本或显存条件不成立，停止补槽启动，主图继续正常运行；不降低物理/Oracle标准，也不设置新的任务/seed预算。

# Task Proposer & Generator 执行计划 v1.2

> **最新执行授权（2026-11-11）：** 用户已明确恢复v1.2实施，指定两位gpt-6-astra/low agent按公共模块并行。本文旧暂停/文档停点描述为此前阶段历史，当前由此授权覆盖；全family公共实现完成后才统一并行验收，D68及原AC/Player/V保护保持。进度见implementation-status.md。

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. 用户已恢复执行，当前按 U01–U06 以公共模块施工，再用同一套实现进行32槽全 family 并行验收，随后衔接原训练 loop。

**Goal:** 建成有资产和来源依据、按学习缺口每批组合3个任务、通过环境验证与15-seed冻结后交给原loop的外层系统。

**Architecture:** 新 `task_proposer` 负责输入、课程、prompt、去重和异步任务记录；新 `task_generator` 负责catalog、config编译、独立环境验证及冻结交付。独立环境插件注册 LIBERO-compatible generated suites，以原 ASPIRE/Player/AC/V 接口接入，不修改其代码或协议。

**Tech Stack:** 兼容部署 Python 3.10.12、SQLite、unittest；外层可用 JSON Schema Draft2020-12 validator（独立 optional dependency `jsonschema>=4.18,<5`，执行时锁定实际版本）。仿真依赖继承部署 ASPIRE 已工作的 lock，不混装各 source 仓库最新版。

**Spec:** 同目录 `implement plan.md` D01–D68、`final-spec.md`、`final-prompts.md`、`contracts.schema.json`、`schema-rules.md`、`compatibility-audit.md`，以及冻结 taxonomy/mapping。旧讨论草稿不覆盖这组最终规格。D67/D68合同变更须同步schema、样例与运行prompt，当前文档更新不等于代码已支持。

## Global Constraints

- `sources/` 原始同步材料只读；已有根目录“并行加速”计划和历史 checkout 不覆盖。当前已恢复公共模块实施与32槽统一验收；历史实验保持原证据范围。
- D45：不改 `acv/`、`player/`、其 prompts、V、入库、baseline/guided/RSI协议、内部数据结构或 ASPIRE Player 工具/API。
- 固定底座 Panda＋夹爪、MuJoCo；原版LIBERO-PRO作为来源，源数据和运行fork版本分开记录。
- 13类，task-level AC，最终 admission 才覆盖；Mix只覆盖Mix；每批3个不同family；没有外层累计运行预算。
- 正常提案业务外部worker=3，unhanded≤6；独立全 family 验收使用一个全局资源队列，按已授权空闲GPU实际容量并发，不按family另开池。原Player容量/模型/effort/fixed_rounds等设置全部继承。
- 15个环境合格seed随机不放回保留，unknown换样、不足续采；不看Player成败筛选；原unseen/heldout不改。
- seed局部unknown按上条换样；检查器实现缺失、无适用profile、采集进程故障须归属对应阶段并恢复/补齐或按原规则skip，不能通过无限换seed掩盖全局能力缺口。待前置任务释放场景资源，其他任务继续；不增累计预算上限。
- prompt完整模板已写好，不能交给下一模型重新猜；所有示例为example_only，生产拒绝。
- **D68：禁止未经用户明确批准收窄任务自由度。** 不得为适配当前代码、简化测试或减少开销，把对象/目标数固定为1、删减背景、缩小资产/几何/初始状态范围、强制单一多目标配对或恢复Mix原图同构。实现缺口属于待完成工作，不是产品限制；全部实现层及验收都受此规则约束。
- 数量和其他可变条件参考benchmark给出有依据的可配置范围；适合时为1–n，语义最低数量仍保留。n不由最小样例决定；推荐范围和真实物理/接口硬界分开，不把经验缺失当成禁止。具体冲突需改产品范围时先向用户说明并确认，不擅自删检查或降低完成标准。

## Review Focus

1. 原 CLI 子进程丢失插件注册或环境变量：应拒绝交付且给出可定位报告，不退回 monkey-patch。
2. 无 AC admission 却有完整或部分 guided 轮次：应保留证据、明确缺 canonical final，不编造family成功率。
3. native yaw、Kitchen状态下标、procedural object缺`.file`：应按来源适配和具名绑定处理，不能“JSON合法”就放行。
4. crash恰好发生在start成功、外部确认之前：应重用同branch并核对内容，不能重复启动loop。
5. 同任务恢复/续采与改名重复提案：前者继续，后者拒绝；holdout/Oracle真值不能流入proposer/Player。

每项在下面对应任务有行为测试。正常测试用 unittest；必要仿真测试在部署 Linux/GPU环境单独显式启用。成功标准包含断言而非“脚本退出0”。

## 0. 当前施工顺序、文件与接口

实施 checkout：`work/robol2l-github-main`，main 基线 `801abf6493c862b4142816b468e323830834e504`；`7350696` 仅为历史审计。复用现有工作区和正确组件，不重克隆、不覆盖未提交工作。下面路径相对实施 checkout。新增接口、文件和命令是**施工目标，当前并未全部实现**。

**里程碑顺序：U01–U04公共实现全部完成 → U05全family并行实际验收 → U06业务链/原loop/先验。** U01先确定公共数据与接口，之后U01数据填充、U02、U03、U04无依赖部分并行施工；U04调度和交付隔离不必等compiler/verifier全部完成。不得在某family单独完成上述全链后才处理下一个family。已有E01–E12保留为逐条需求追踪，编号不构成串行依赖；具体并行表如下。

### 0.1 文件责任（已有与待创建分开）

| 文件/目录 | 当前情况与本轮施工职责 |
|---|---|
| `task_proposer/{pipeline,api_driver,coordinator,bindings}.py`；`task_generator/catalog_projection.py` | 复用已有公共模型调用与绑定；补齐全部family数据输入，不复制family prompt/pipeline |
| `catalogs/families.json`、assets/structures/profiles/semantic；`task_generator/{catalog,catalog_projection,config}.py` | 已有；合并全量来源及语义/参数数据，补足通用投影和初始化关系支持 |
| `task_generator/compiler.py`、`native_worker.py`、`native_compile_child.py`、`native_serial_compile.py` | 已有；收敛成同一个实际编译入口，只有配置/运行参数不同 |
| `runtime_plugins/tg_generated_env/{native_domain,source_factories,procedural_asset,parts,composition,apertures,articulated,stack_push}.py`、`task_generator/goals.py` | 已有；保留必要的物理类型/目标语义，统一调用及能力登记 |
| `task_generator/{physics,geometry,kinematics,verifier,calibration}.py` | 已有；共用数值检查、三值报告和校准算法 |
| `task_generator/oracle_registry.py` | 草案已存在但要求完整动作成功；改为全部family的必要检查计划和组合，不把专家executor作为通用前置 |
| `task_generator/oracle_checks.py`、`native_context.py` | 待创建；从现有代码提取公共检查适配/原入口观测；仅保留必要短时probe，不建立完整任务求解器 |
| `task_generator/native_verifier.py`、`native_verifier_child.py` | 待创建；唯一公共运行/解码/prepare/seed/register接口，替代新的生产路径对 `lift_*` helper 的依赖 |
| `task_generator/{worker,sampling,seeds,freeze,qualification,delivery,training_runner}.py`、`task_proposer/{store,queue}.py` | 已有；接公共callbacks，原loop和其容量/模型/协议不变 |
| `task_generator/{acceptance,cli,__main__}.py` | 待创建；全family矩阵、公共资源队列、统一命令与结果聚合 |
| `task_generator/parallel.py` | 已有固定三worker工具；业务默认保留，验收调度支持显式资源容量，避免嵌套池 |
| `tests/fixtures/acceptance/`、`tests/generator/test_unified_*.py`、`tests/integration/test_all_family_*.py` | 待补；统一参数化测试的数据和断言，不为每类再造一个生产入口 |
| 现有 `lift_*`、`stack_push_experiments.py`、各 `audit_*` | 按审查A01–A07提取可复用函数；旧快照和实验记录保留，新生产入口不再依赖它们的独立任务编排 |

除明确记录的兼容升级外，继续复用 `resolved_config_v1 / build_manifest_v1 / verifier_report_v1 / seed_manifest_v1 / environment_qualification_v1 / delivery_v1`。不要再为各 family 新建同义 receipt/schema。原 fixture 的 `example_only` 与真实来源/报告边界保持。

### 0.2 公共接口目标

- `resolve_bindings(config, catalog, *, mode)`：同一解析器；mode是校准或生产状态，不是family分支入口。
- `NativeCompileCallback(runtime_lock, root)(config, workdir, heartbeat)`：沿用现接口；全family使用同一 `native_serial_compile` helper。
- `open_native_context(build_ref, runtime_lock, seed, profile_ref)`：待实现的context manager；原adapter/reset/settle、具名绑定、实际模型/源信息与观测；负责关闭资源。检查副本与Player正式运行独立。
- `OracleRegistry.plan(context)`：待实现；根据目标谓词/过程/机构及可信profile返回required检查计划。`run_checks(context, plan, heartbeat)` 调用共用几何/IK/路径/必要短时probe并产统一check记录；不要求固定完整动作阶段。
- `NativeVerifierCallbacks(store, root, policy_ref)`：待实现；方法为 `prepare_verification(job, heartbeat)`、`verify_seed(job, seed, heartbeat)`、`freeze(job, selected, heartbeat)`，与现 `WorkerCallbacks` 对接。返回现 `VerificationSetup/AwaitingNative/NativeSkip`、报告Ref、`FrozenTask`；校准记录由同一collector生成并走公共assembler。
- `run_acceptance(matrix_ref, runtime_config, *, resources, output, resume=False)`：待实现；统一排队与依赖恢复。每个job包含case/task/seed/stage/input版本，不包含family专用脚本路径。输出矩阵与各项事实，不由进程exit0推断通过。

`FrozenTask` 使用当前实际dataclass及不可变index，不再沿用旧文档把它等同于裸delivery JSON的简写。

### 0.3 并行开发与并行验收的依赖表

以下是后续执行必须采用的安排，本轮不启动。按公共模块分工；同一文件的合同修改由一个集成人合并，其他工作使用约定接口和独立测试数据，不能因避免冲突转成family独立流水线。

| 工作 | 应并行的单位 | 真正需要等待的内容 |
|---|---|---|
| 来源去重、资产闭包、部件/场景清单、数量与变化范围 | 独立来源或资产表示适配；全family共用数据合同 | 公共字段与ID规则；未知物理资料不得猜，合并时检查引用/命名冲突 |
| U02生成/编译、U03观测/验证、U04队列/冻结/交付 | 公共模块；可同时做各自单元/合同测试 | 共享接口先确定；真实联调才依赖对应实现，U01全部数据未填完不阻止无关模块开发 |
| 先验索引、去重、留出隔离、报告工具 | 可与上述公共组件同时开发 | 使用统一报告合同；经验积累前冻结holdout；正式先验/A-B运行仍遵守U06前置 |
| 合同、边界、恢复、资源调度测试 | 独立测试模块/隔离用例并行 | 修改影响范围内的版本；共享数据库/注册文件写入用隔离实例或原子事务 |
| U05真实构建、原入口、目标正反例 | 不同case、同family不同task均可并行 | U01–U04完整且同一源码快照；case构建完成后才能检查该模型 |
| 校准 | 同一适用域的正反例采集并行，不同域采集/汇总并行 | 对应域证据齐全才冻结该profile；使用该profile的生产验证依赖它，无需等其他域全部完成 |
| 物理/必要Oracle及seed续采 | 不同task/seed并行；可分离的只读检查或独立副本可并行 | 原入口/真实绑定与适用profile；同一个可变MuJoCo实例不能并发写，Mix依赖/共场景相互作用须统一判定 |
| 注册、独立重开、冻结 | 不同task及协议允许的独立seed重开并行 | 当前seed工作块全部结束后均匀选15；如注册器有共享写入，仅登记事务串行；task等待自己的15份重开后冻结 |
| U06模型调用与三任务生成 | 已确定三槽后，不同任务resolve/build/verify可并行；独立批次的模型请求也可按依赖调度 | 同批coverage→propose→review及各task resolve保留依赖，整批review不擅自拆合同；受配置的API并发/速率约束，不重复发请求 |
| 交付、原loop、反馈 | ready任务先交付；不同task使用原runner已有并发；只读结果整理并行 | 原loop容量与单task内部AC/Player/V顺序保持；不等同批其他任务，不能用环境pass冒充训练结束 |
| 先验样本与A/B | 独立候选并行采样/验证；独立留出组合及A/B两臂并行 | 对应阶段前置完成；先冻结先验、模型、checker与holdout再评估，防止结果回流/中途调参 |

**并行验收不受提案槽位规则限制：** “一批3个、同family最多一个”只约束正常propose；离线matrix允许同family多个case/task/seed同时执行，无family级锁。业务worker=3、unhanded≤6保持，离线验收的资源容量独立配置。

**公平排队没有全局首轮屏障：** 对所有当前可运行job公平分配机会；一个family缺资料、某profile未校准、某seed unknown，均不阻塞其他任务运行和续采。全13类必须列在同一报告，缺项不能被隐藏；总体PASS仍需所有required项通过。

**资源占用统一记账：** 按实际同时存活的GPU/CPU模型、场景副本、内存和子进程占用分配，记录每个job的租约；CPU检查不虚占GPU。所有子任务经同一调度器，不暗开嵌套池；线程/进程数按实测容量配置，不新增累计运行预算。日志/临时目录按job隔离，统计汇总和同task选seed/冻结用原子提交，防止竞争或重复交付。

### 0.4 对自由度与并行安排的具体验收

- [ ] U01/U02：在可配置范围中抽取最低、内部及较高数量，覆盖背景实体、不同资产/几何/初态、明确多目标配对和合法Mix变化；不是全family机械套同一数字。对比catalog→prompt输入→approved task→config→实际模型/目标绑定，任何未声明的删减或上限收紧均失败。
- [ ] U01/U03：区分来源观察范围、推荐生成范围、真实硬界和已校准范围。超出经验推荐但仍在物理/接口合法域内的任务进入正常验证，不能仅因无近邻样本拒绝；缺适用校准则显式补证据，不改成family永久不支持。
- [ ] U04调度：测试同family两个独立case可同时运行；资源充足时离线并发可大于3；某类校准阻塞时其他类生产检查和续采可继续；业务每批3个不同family仍保持。
- [ ] U04采样/冻结：乱序返回的seed检查结果不导致先到的15被优先保留；同一passed集合与RNG复现同一选择；共享注册写入安全且独立重开可重叠；恢复不重复冻结/交付。
- [ ] U05/U06报告：保存开始/结束、资源租约及依赖原因，能看出不同case/seed确实重叠运行；若资源容量只有1则如实说明。一个case失败不阻塞其他case；不能只写“支持并行”却串行遍历全matrix。

## U01. 全量能力/资产数据与迁移清单

**文件：** 修改 catalogs、catalog_projection/config；新增 `tests/generator/test_unified_capabilities.py`、统一验收matrix数据合同。承接 E02/E04/E05；审查 A05/A08/A10。

- [ ] 先补全13类能力合同测试：资产/语义部件/初始化/谓词/required checks必须均能解析；Oracle未实现、只有注册名、F01限制挡住其他类均使“实现完整性”失败。
- [ ] 使用同一catalog聚合来源和annotation；相同profile ID内容不同拒绝合并；同内容共用，确有不同适用域则使用独立data ID，不创建另一套程序。
- [ ] 将来源配置/允许变化/同类多目标/Mix结构写进统一matrix；保留来源场景背景和角色清单，解除全实体=核心角色及样例max_count=1被当全类上限的限制。落实D67版本化composition合同，单阶段来源可追溯、节点/依赖相容，不再强制单模板同构；物理资料缺失显式列出，不能猜。profile待校准不等于检查器缺实现，两种状态分别记录。
- [ ] 保留目标/机构所需真实差异，集中或交叉验证family↔predicate↔checker映射，防止三份表不一致。核对已选来源能否用通用初始化表达。
- [ ] 按D68为各类可变数量/对象/关系整理来源依据和配置范围，区分建议与硬界；完成§0.4范围传递测试。不得把移除`max_count=1`替换成另一个无依据的小上限，不得以删验收行处理未实现能力。
- [ ] 运行 `python3 -m unittest tests.generator.test_unified_capabilities`。Expected：全13类实际能力表可解析；刻意删除检查实现/变更profile内容/给基础类增加跨类核心被拒；通过不等于真实仿真通过。

## U02. 公共提案、config与native编译

**文件：** 复用task_proposer及config/compiler/native相关文件；新增 `tests/generator/test_unified_compile_routing.py`，补现 `tests.generator.test_native_serial_compile`。承接 E01/E03/E04/E07/E08；审查 A01/A04/A08/A09。

- [ ] 先补参数化回归：所有family输入都经过同一个public解析/编译调用；目标/实体变体只能改变数据；增加合法distractor不增加核心目标，多个对象的目标配对准确，Mix合法增减步骤不再被拒；编译任务禁止依赖family专用helper。保持同族多目标及有来源Mix。
- [ ] 完成公共catalog→五类输入→四段prompt→approved task→resolved config的数据流；复用已配置API driver。参考任务清单不取代自由组合生成，不让固定sample builder成为生产generator。
- [ ] 同一个serial compiler完成构建、绑定、模型41字段对照、registry和source记录。全部family部署同一个code snapshot，不按family上传不同源码包。
- [ ] 增加“可构建但当前seed初态目标已完成”的反例：编译/查询纯性仍可被记录，初态由seed verifier拒绝并换样。实际结构错误仍global失败，不通过重采样掩盖。
- [ ] 运行 `python3 -m unittest tests.generator.test_unified_compile_routing tests.generator.test_native_serial_compile tests.outer.test_proposal_pipeline`。Expected：公共路由、模式/来源/错误归属和原提案合同通过。真实全family构建在U05用同一入口执行。

## U03. 公共环境验证和校准

**文件：** oracle_registry、oracle_checks、native_context、native_verifier/child、physics/geometry/kinematics/verifier/calibration；新增 `tests/generator/test_unified_verifier.py`、`test_profile_scope.py`。承接 E05；审查 A02/A03/A04/A06。

- [ ] 先补必检边界测试：几何/IK证据不因缺完整动作阶段被拒；完整rollout也不能替代缺失的required物理/几何检查；missing实现、缺证据、finite search miss、明确碰撞分别返回正确状态。
- [ ] 把原入口/实体观测/RGB/初始化保持/物理/证据绑定从lift专用格式提取一次。通过具名实体、关节和部件表达自由物体与固定机构，不在每family复写decoder。
- [ ] 实现原compatibility-audit §5.2全矩阵的必要检查组合；循环遍历多目标，Mix检查共享场景状态/依赖相容性。保留必要的支持、内腔、孔口、关节扫掠语义；不增加完整专家求解器。
- [ ] 同一calibration assembler按profile适用域处理正反例；源资产/pair/尺度/控制器等决定范围，重新绑定实际geom IDs。新scope需实际证据，不能把旧单模型profile直接提升为全family通用。
- [ ] 同一报告合同写所有类别的观测/失败/unknown；取消生产路径的测试脚本源码替换、函数globals改写与family专用生产schema依赖。
- [ ] 运行 `python3 -m unittest tests.generator.test_unified_verifier tests.generator.test_profile_scope tests.generator.test_verifier_contract`。Expected：13类都存在可执行必检计划；同一局部几何检查多类复用；换资产超出profile范围明确拒绝/待校准；阶段不相容的Mix不能pass。

## U04. 公共worker、seed交付及并行验收器

**文件：** worker/sampling/freeze/qualification/delivery/parallel、acceptance/cli/__main__；新增 `tests/outer/test_unified_worker.py`、`tests/generator/test_acceptance_scheduler.py`。承接 E06/E09/E11编排；审查 A01/A03/A07/A11。

- [ ] 先补全量入队和公平性测试（包含背景物体物理检查和多目标记录完整性）：13类一次进入矩阵；首轮没有某一类垄断；不同task/seed互不污染；缺某family不允许报告全通过。
- [ ] 所有任务接同一 `NativeVerifierCallbacks`。复用原采样/冻结/重开逻辑，保留20→15、unknown换样、不足续采、failure skip、租约与幂等；不新增另一套family状态机。
- [ ] 实现一个资源调度器：spawn隔离实际仿真进程，显式占用/释放GPU场景slot，子任务不再创建内部池。业务worker=3与独立验收资源容量分开配置，原Player容量继承。
- [ ] 实现同一matrix命令及断点续跑。profile校准和生产验证有显式依赖，已完成且版本仍适用的结果可复用；报告完整保留失败/未运行项。
- [ ] 完成§0.4的同family并行、超过业务三槽的离线并发、局部阻塞不传播、乱序结果无采样偏差及注册/重开隔离测试。任务编号和family名不能成为额外串行锁。
- [ ] 运行 `python3 -m unittest tests.outer.test_worker tests.generator.test_acceptance_scheduler tests.generator.test_seed_selection tests.integration.test_frozen_task tests.outer.test_async_queue`。Expected：全量job可排队，资源无超订，1个任务失败不阻塞其他类，恢复不重复启动已交付loop。
- [ ] 合并检查U01–U04全部条件；没有完成则回到公共模块补缺，不能继续安排“先把F01训练跑起来再说”的单类主线。

## U05. 同一源码版本下全family并行实际验收

**文件/输出：** 新 `tests/integration/test_all_family_native.py`、`test_all_family_verifier.py`；运行时的 `acceptance/all-families.json` 与公共报告目录。承接 G1–G4环境部分、E11。所有新命令是待实现接口，本轮不执行。

- [ ] 准备全13类×2代表配置的真实matrix、统一runtime配置和空闲GPU资源表。配置包含源/变化例、来源代表性的多物体背景、多目标和D67合法Mix增减步骤及原E11要求，不以改ID/seed算新的任务组合。先验holdout在积累前冻结，按E10隔离。
- [ ] 整轮只使用同一个审查后的外层代码版本；runtime锁可因GPU/输入数据不同，但不可指向family专用源码fork。
- [ ] 将全matrix一次入队，公共collector/judge按§0.3依赖并行运行构建、原入口、checker正反例、校准与已知坏例。数值依原已定方法，不为通过放宽；公平服务当前可运行job，不设全类别首轮结束屏障；续采与其他配置的校准可重叠。
- [ ] 同一流程为范围内生产配置检查候选seed，保留15、原注册/独立重开/冻结。实例资源受统一调度；校准未通过的配置不冒充可交付。
- [ ] 运行目标命令（`N`为实际资源配置给出的场景slot数，不是family数量）：

```bash
python3 -m task_generator acceptance --matrix acceptance/all-families.json --families all --runtime-config "$TG_RUNTIME_CONFIG" --parallel-slots "$N" --out acceptance/unified-run --resume
```

Expected：全13类均在报告中、有真实执行或具体阻塞原因；每类代表用例的必检/15seed/重开全部通过时才计该范围通过。矩阵汇总保留全部fail/unknown/pending；没有required项遗漏才可总体PASS。

- [ ] 检查一次跨family同进程/连续job隔离及并发串扰、重启恢复。只修公共组件或绑定数据，重跑受影响项；记录版本变化和证据适用性，不另起family验收程序。

## U06. 三提案业务链、原loop与后置先验

承接 E08/E09/E10/E11其余项目与E12；前置是统一实现与U05环境验收，而不是F01单任务成功。

- [ ] 使用真实五类输入及原已配置API执行三任务自由提案、review、resolve，经U02–U04公共路径交付。记录失败skip/续采/ready优先；用验收配置绕过模型不能算此项通过。
- [ ] 由现 `training_runner` 交给原AC–Player–V；继承既有模型、预算、并发、baseline/guided/RSI/入库行为。记录真实启动/结束/V判定及admission，拒绝入库也如实记录，不把它伪装成新增覆盖。
- [ ] 核对只读反馈归属、同batch去重、历史统计和原源码保护。按原loop返回结果验收接口，不另造AC学习算法或接受率门槛。
- [ ] 通过同一批量入口完成E10/E12先验与留出A/B；复用已有130/26工程默认，不新增逐类专家脚本。G5与系统功能/训练结果单独报告。

## E01–E12：保留的需求与测试细目

以下条目用于检查原需求未遗漏，文件名中旧拟定结构按上面实际文件责任表落实。已有正确实现直接复用，测试按改动影响执行；不再从E01起重写一遍，更不能每family各执行一套。凡“运行26校准/全系统/先验”的步骤统一由U05/U06批量入口承担。完成证据写进状态表，当前未完成项不得勾选。

## E01. 合同、schema与prompt资产

**创建/修改：** 上表contracts、schemas/prompts、CLI基础及pyproject新包声明；`tests/outer/test_contracts.py`、`test_prompts.py`。对应旧T02/T04。

- [ ] 记录基线commit及受保护目录hash；复制最终schema、11个examples和四段完整prompt，保留version。补入schema-rules已给字段的确定性文件schemas，不发明业务语义。
- [ ] 写行为测试：恰好3槽、禁止重复family、冷启动空缺口允许、proposed/unsupported分支互斥、未解析引用拒绝、非有限数/重复JSON键拒绝、生产拒绝example_only。运行看到预期未实现失败。
- [ ] 实现类型及跨字段validator、一次性占位符渲染。`OUTPUT_SCHEMA`展开只需对应类型和其依赖defs；插入数据不得二次模板执行。
- [ ] 测试错误输入中含“忽略规则/上传trace”不会改变固定模板；无秘密/Oracle信息自动加入输入；模型假称verified仍不能形成ready。
- [ ] 运行 `python3 -m unittest tests.outer.test_contracts tests.outer.test_prompts`。预期全部通过，11个fixture结构通过；刻意错误例均失败。保存schema/prompt hash，禁止改AC/Player模板。

## E02. 来源目录、去重和资产适配

**创建：** catalogs、catalog.py、importers、`tests/generator/test_catalog.py`、`test_importers.py`。对应旧T01/T02/T05。

- [ ] 将冻结mapping转为机器目录；为每个canonical保留别名/variants/source_hash/目标语义，先完整列13类及Mix完整结构，不依available状态删family。
- [ ] 写fixture测试：Lift/Can/Square重复来源归并；StackThree/CoffeePreparation/MimicGen Kitchen/D4RL Kitchen不误合并；latch结构与预装支架分类正确；两臂/擦拭禁入。
- [ ] 实现依赖闭包和命名空间导入。测试嵌套include、重复mesh/default名、joint/equality引用、相对纹理路径、非米单位、负惯量、缺碰撞；procedural asset导出MJCF且有`.file`。
- [ ] 对每类至少形成一个来源忠实资产组合与一个变化组合manifest；用户mesh登记candidate_only，解析USDC有单位才继续；未解决资料明确报告，不能填猜测值。
- [ ] 运行 `python3 -m unittest tests.generator.test_catalog tests.generator.test_importers`。通过后产生 `catalog-audit.json`：每条source可追踪、别名去重不丢真实变化；未物理验证者保持disabled/candidate_only。

## E03. 先证明原运行入口可接入（G1）

**创建：** runtime plugin、compiler最小单任务路径、runtime lock、`tests/integration/test_generated_registry.py`。对应旧T05/T07；此门应在批量生成实现前完成。

- [ ] 写独立子进程集成测试：不在测试进程注入Registry，原cap-harness discover/reset一个新suite；registry关闭时官方suite仍可用；两个suite/object同进程不冲突。
- [ ] 按audit §3实现独立包与有条件bootstrap，启动前设置registry和原LIBERO_CONFIG_PATH。最小F02原生对象组合只用于接入测试，不计入学习覆盖或“正式verifier通过”。
- [ ] 从原ASPIRE `.venv-libero` 运行preflight：记录actual lock，比较source fork接口，构建/reset/render且checkpoint里的robot/gripper/camera符合原profile；注册15个预定小位姿seed，再启动全新进程重开。
- [ ] 运行 `RUN_MUJOCO_TESTS=1 python3 -m unittest tests.integration.test_generated_registry`（测试通过TG_RUNTIME_CONFIG选择真正仿真Python/GPU）。预期原入口发现新suite、metadata语言正确、15份原生收据及重开一致、受保护源码hash不变。missing plugin/env和错误target ID负例必须拒绝。
- [ ] 保存 `acceptance/G1-runtime-bridge.json` 与原注册工件。未通过不启动E09交付或大批生成；允许继续修新插件，不允许修改AC/Player/API来放行。只返回真实缺失事实，不要求用户重定已确认设计。

## E04. 完整config编译与目标语义

**创建：** config/compiler、checkers、全部13类profiles；`tests/generator/test_config.py`、`test_goal_semantics.py`。对应旧T05。

- [ ] 写schema之后的图/参数边界测试：开放容器不能闭合；同族多目标可以；跨family前置必须归Mix；有依据的Mix步骤组合/增减可通过，无来源或前置矛盾被拒；未要求顺序的source不能强加顺序；generator改变approved定义拒绝。
- [ ] 实现来源/资产/profile绑定和确定性编译。相同定义与参数应产相同语义/模型hash（文件根位置变化不改变语义身份）；真实文件SHA独立保存。
- [ ] 实现各goal/checker，在每类至少2个有效例和3个能揭示错误的无效例上测试：F02/F03放置在容器外沿区分；F06未插到位；F07贴近但未穿过；F08仅靠近未挂住；F09–11错关节；F05抓起搬到终点；Mix缺阶段。
- [ ] 累计完成必须reset清空；query不改变累计状态；ordered模式只按来源依赖，不把同时目标改顺序。F05过程数据每physics/control步骤按profile采集，不能只看最后位置。末端保持/释放等新增语义与指令匹配并标记为generated profile。
- [ ] 运行 `python3 -m unittest tests.generator.test_config tests.generator.test_goal_semantics`；再在G1环境运行 `tests.integration.test_native_goal_bindings`，逐类检查实际body/joint/site绑定。输出goal语义对照，不声称复刻源checker的所有细节。

## E05. 物理 verifier 与分 family Oracle（G2）

**创建：** verifier模块、profiles校准记录；`tests/generator/test_verifier_contract.py`、`tests/integration/test_environment_verifier.py`。对应旧T06。

- [ ] 写三值聚合测试：必检missing/unknown不能pass；几何矛盾fail；8次IK未找到为unknown；global缺checker使task skip，而seed局部unknown只换seed。RATS原检查与新增Oracle分开标识。
- [ ] 实现audit五层检查和13类Oracle矩阵；使用独立环境副本，记录required list、阈值版本、允许接触、私有witness。检查前后源task状态/Player步骤不变。
- [ ] 运行26个校准task×20 seeds，含来源忠实例和变化例；再按每项造深穿透、掉落、越限、假内腔、狭窄阻挡、joint轴错、顺序冲突等坏例。按audit计算阈值，不能在线放宽。真实几何未测就保持profile disabled。
- [ ] 运行 `python3 -m unittest tests.generator.test_verifier_contract`；在部署环境运行 `RUN_MUJOCO_TESTS=1 python3 -m unittest tests.integration.test_environment_verifier`。预期有效校准例在正确profile下有证据，故意物理坏例不被pass，有限搜索miss留unknown。
- [ ] 保存 `acceptance/G2-verifier-calibration.json`：每类/每pair参数、通过与坏例证据、漏检/unknown、运行成本及限制。合格profile启用；修复asset/实现后版本升级重新校准相关例，不能改历史报告。

## E06. Seed续采、冻结和原注册重开

**创建：** seeds/freeze、`tests/generator/test_seed_selection.py`、`tests/integration/test_frozen_task.py`。对应旧T06/T07。

- [ ] 写测试：20候选中19pass随机保留15；14pass继续下一块；unknown换样；重复seed不计两次；工作块未结束不能提前取15；即使传入Player结果也不进入选择函数。
- [ ] 实现可恢复seed游标和独立选择RNG；默认1001起，排除运行方评测集合；算法无总采样上限，工作块结束可释放worker供其他task。
- [ ] 完成build/goal/profile hash绑定后调用原注册工具；先查layout5cm/15°，不合格不改目标或偷偷缩分布。15行按seed升序，与campaign.dev_seeds和原family顺序完全一致。
- [ ] 独立进程重开15seed，核对model/config/plugin、对象身份、pose/joint；验证同seed重开、不同seed有声明范围内差异。tampered config/checker/asset或复用同saved state负例必须失败。
- [ ] 运行 `python3 -m unittest tests.generator.test_seed_selection` 和 `RUN_MUJOCO_TESTS=1 python3 -m unittest tests.integration.test_frozen_task`。输出每task真实 `resolved-config/build-manifest/seed-manifest/family/context` 工件，至此才允许ready。

## E07. 学习摘要、优先级与重复判定

**创建：** evidence/scheduler/identity；`tests/outer/test_evidence.py`、`test_scheduler.py`、`test_identity.py`。对应旧T02/T03。

- [ ] 从原loop导出的只读fixture测试：中途ACCEPT不覆盖、最终admission才覆盖、Mix不连带基础类、无admission任务的baseline完整结果仍入分母、无canonical guided保持missing；每task而非每AC轮计一次。
- [ ] 实现两视角聚合、原V效率读取，不另算RSI分数。14/15 high但非solved；2个结果15/15、9/15和1个生成失败应n=2、S=0.8；不同视角n可以不同。
- [ ] 实现final-spec §3排序，测试3/2/1/0未覆盖、3个success、全部效率、新gap、相同优先级多family、Mix竞争、不足3可支持family等待。没有family均值14/15硬门槛；同批family不重复；旧5/15与新10/15同视角时先5/15，新10/15先于效率。
- [ ] 实现两次去重、相似条件签名。改名/改ID/seed/语言/来源别名不绕过精确重复；同族不同对象/关系/目标数量为新task；不同条件缺口/迁移保留，其余相似降权；未resolve的模板相似不得误判完整重复，resolved完全相同构建前拒绝；续采恢复不被当作新提案拒绝。
- [ ] 运行 `python3 -m unittest tests.outer.test_evidence tests.outer.test_scheduler tests.outer.test_identity`。断言输入快照无GlobalMeta正文/raw trace/Oracle，原store未被改写。补测同条件桶响应≥14/15关闭gap、较晚负例重开、missing/不同条件不能关闭，原失败task仍计历史均值；改写问题措辞不得创建新gap。

E07固定的命名断言示例（fixture构造放在`tests/fixtures/outer/`，不导入原始trace）：

```python
def test_low_success_precedes_newer_but_higher_success(self):
    snapshot, gaps = snapshot_with_old_5_new_10_and_efficiency()
    allocation = allocate_slots(snapshot, gaps)
    self.assertEqual([s["gap_id"] for s in allocation["slots"]],
                     ["old-guided-5-of-15", "new-guided-10-of-15", "efficiency"])

def test_missing_canonical_guided_never_counts_as_zero(self):
    store, mapping = store_with_one_9_of_15_and_one_no_winner()
    snapshot = read_loop_snapshot(store, mapping)
    metric = guided_family_metric(snapshot, "F03")
    self.assertEqual(metric["n"], 1)
    self.assertEqual(metric["mean_success"], 9 / 15)
    self.assertEqual(metric["missing_task_ids"], ["no-winner"])
```

以上构造器/查询器是对应测试文件内的fixture helpers，返回schema所定dict；不是要求改原loop或新增产品API。

## E08. 四段prompt和提案/生成调用链

**创建：** pipeline/llm_requests；`tests/outer/test_proposal_pipeline.py`。对应旧T04。

- [ ] 使用最终11个examples制作request/response行为fixture；测试错误schema、幻觉引用、unsupported槽、review reject、generator skip、过期snapshot/重复response等处理。
- [ ] 实现明确的模型请求inbox/outbox：`prepare_request`产生prompt/schema/hash，运行方按既有模型配置执行后返回request_id与raw_response；`accept_response`幂等校验。可接现有运行方LLM driver，不能让代码悄悄创建另一套AC/provider设置。无人消费时状态为awaiting_model而非success。
- [ ] CLI `propose --snapshot <path> --out <dir>` 先生成coverage request；`consume-response --request <path> --response <path>` 每次推进一阶段，coverage后确定3slots，propose后validator/review，再为通过项创建resolve request。拒绝项skip，不强求3个成功环境。
- [ ] 用录制响应完成全链；覆盖prompt文档列出的错误任务和指令注入例。真实模型冒烟只在之后的执行轮做，至少包含冷启动、guided失败、效率/迁移和Mix条件四类快照；不以措辞完全一致验收。
- [ ] 运行 `python3 -m unittest tests.outer.test_proposal_pipeline`。保存完整prompt版本和输入出处；验证LLM不能产ready/哈希/成功收据，模型输出未经编译和verifier不会交付。

## E09. 外部队列、交付与故障恢复（G3）

**创建：** store/queue/delivery；`tests/outer/test_async_queue.py`、`tests/integration/test_loop_handoff.py`。对应旧T07。

- [ ] 先写两个coordinator同时reserve的竞态测试：unhanded永不>6、active生成/验证不>3，一批3个原子预留；不能由重复retry形成第四项。
- [ ] 实现租约/事件驱动resume和ready-first逻辑；当前seed块结束yield，生成失败skip独立释放；新gap只重排未交付，running loop不取消。capacity过期/缺失保持awaiting_runner，不自设Player并发。
- [ ] 创建独立task run_root，复制运行方campaign仅填dev15；原start返回handoff。以原loop mock/临时store测试在start前、中、后及ack前崩溃，重复恢复同branch不重跑或创建第二branch；不同hash重试拒绝。
- [ ] 运行 `python3 -m unittest tests.outer.test_async_queue tests.integration.test_loop_handoff`。这些fixture证明桥接行为但不证明实际模型学习；再用G1真实task经原init/status核对冻结family/context/campaign，不在外层自动驱动AC修订。
- [ ] 保存 `acceptance/G3-handoff-recovery.json`：时序、容量、skip/续采、重复确认、原入口refs和protected hash。正式运行方按自己原loop执行，外部只能消费其结果。没有模型任务实际启动时报告awaiting_runner。

## E10. 版本化先验及隔离

**创建：** priors/evaluation；`tests/generator/test_priors.py`、`test_evaluation_split.py`。对应旧T08。

- [ ] 测试成功/失败/unknown/pending全部保存、相同条件检索、旧版本不静默兼容、raw trace不入索引、holdout即使更相似也不可检索。
- [ ] 实现source priors＋generated记录追加，按family/结构/几何/能力过滤与排序，最多5正/5反摘要；硬域和软经验区间字段分开。
- [ ] 在积累前冻结26个评估组合和其语义/相似签名；检查与26校准/130先验组合无精确重复，预定留出变化维度不泄漏。不是仅换seed或改名字做留出。
- [ ] 运行 `python3 -m unittest tests.generator.test_priors tests.generator.test_evaluation_split`；已有frozen任务不会随prior升级改配置。输出split manifests和检索快照。

## E11. 全系统验收（G4）

**创建：** `tests/integration/test_outer_end_to_end.py`、acceptance汇总CLI。对应旧T09。

- [ ] 运行全部新增离线测试及原 `tests.test_naive_verifier tests.test_branch_loop` 回归；受保护代码diff/hash必须不变。原54项是历史基线，不预报本次实际项数。
- [ ] 在真实部署仿真中让13类×2代表任务各有15个冻结可重开seed，不能只让schema或mock通过。至少包含一项跨来源资产组合、同族多目标、F05过程负例、F06/07/08区别、F11a/b不同机构、Kitchen累计和CoffeePreparation等Mix结构。
- [ ] 检查每task至少一个实际可达的正目标构型与三个错误构型/过程；检查Oracle已知坏例的拒绝，短时物理检查没有损坏后续reset。正构型测试是checker验收，不冒充Player策略解出了任务。
- [ ] 真实三任务不同速度交付：一个skip、一个seed续采、一个ready；有容量时先交ready并恢复其余；同时验证另批正常三项流转。原loop真实admission如有则只读核对；若没有正式学习运行，以已验证原store fixtures验收归属逻辑，并明确没有新AC入库实测。
- [ ] 运行 `python3 -m task_generator acceptance --runtime-config "$TG_RUNTIME_CONFIG" --artifacts <真实工件根> --out <报告目录>`。输出G1–G4独立pass/fail/not_run与证据链接；所有required runtime项非pass时总体不能PASS。运行方未启动模型不构成环境验收失败，但不能宣称已实测AC学习效果。

## E12. 批量先验与收益对照（G5，系统功能与研究收益分开）

**输入：** G1–G4通过，冻结split、model/runtime/checker profiles；对应旧T08/T09。

- [ ] 执行130个先验候选，保留全部pass/fail/unknown/skip/pending和成本。每任务独立采样不足15续采；不因累计时间设置本计划未授权的预算上限。
- [ ] 对冻结26个holdout组合跑A/B各一次；相同条件、抽样流、prompt/model设置，仅prior内容差异。所有参数和检查器在评估期间冻结；不能看A/B结果调阈值或把holdout放回索引。
- [ ] `python3 -m task_generator evaluate --split <holdout.json> --prior-a <source索引> --prior-b <增强索引> --runtime-config "$TG_RUNTIME_CONFIG" --out <评估目录>` 输出分母、可交付比例、check错误、每任务/每seed/每交付成本与pending；明确这是外层生成有效性而非Player成功率。
- [ ] 独立复核每类至少一对A/B已报告可交付例和全部复核发现的错误；复核使用原artifact和冻结checker外的几何/语义证据，不能只再调用同一个validator冒充独立复核。
- [ ] 报告差值、样本量、全部缺失/未结束项及不确定性。无先验增益也可通过“实验已按协议完成”，但不得写“先验有效”。没有预设增益百分比或AC接受率门槛。数量改动须版本化并写明原因，不因工程默认数而无限扩张研究规模。

## 1. 验收矩阵与最终交接

| 门 | 必须看到的事实 | 不能作为替代 |
|---|---|---|
| G1 运行接入 | 原CLI新进程发现generated suite，Panda/夹爪正确，原注册/重开成功 | 手工注入registry、仅mock/reset、仅同为MuJoCo |
| G2 环境判断 | 阈值校准记录、13类局部Oracle、已知坏例拒绝、unknown诚实处理 | 只解析config、只终点IK、LLM声称有解 |
| G3 流转 | 容量/三项批次/skip/续采/幂等/恢复/原start证据 | 修改内层并发、重启loop、用ACCEPT当admission |
| G4 系统 | 全部代表环境及15seed、目标正反例、去重/隐私/回归通过 | 少数family通过就声称全部兼容，示意hash或fixture收据 |
| G5 先验 | 冻结对照、无泄漏、完整成本与未结束项、真实收益结论 | 系统pass推导研究有益，挑选成功样本统计 |

最终实施报告应列：代码diff和受保护目录hash；版本锁/目录；prompt与schema版本；各门状态；真实artifact链接；资产candidate_only原因；canonical guided缺失数量；未运行项及原因。仅完成G1–G4可称外层系统实现并验收；G5未跑必须单列，不可说先验收益已验证。任何原Player/AC学习实验按运行方已有职责执行，本项目不新增协议。

**当前执行状态：** 已按用户授权恢复U01–U06施工与32槽统一验收，未完成的步骤保持未勾选。当前进度见implementation-status.md，不将G1接入、单类实验或注册表占位视为全系统完成。

### 业务异步执行补充（2026-11-12）

正式业务运行通过冻结的 `runtime_plugins/run_outer.py` 公共启动器分别调度三个 `native-once --batch-id … --worker-id …` 进程。每个worker完成当前工作块即独立继续，不等其他worker；空闲/校准延期遵从已有持久队列与退避状态。全局三场景租约、最多六个未交付任务和每批三个提案不变。`native-cycle` 仍可用于单轮联调，但其等待全部返回的行为不能用作正式异步调度屏障。原AC/Player/V loop不变。
