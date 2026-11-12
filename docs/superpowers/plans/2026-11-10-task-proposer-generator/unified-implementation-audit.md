# 统一实现审查与逐类开发纠偏

日期：2026-11-11。范围：当前实施 checkout 的外层 Python 源码、环境插件、实验脚本及计划；本次仅只读审查代码和修改文档，没有恢复开发、上传、仿真或训练。未重新检查远端运行状态，运行数字沿用停止前已核实记录。

用户明确方向：**先用一套代码适配全部 12 个基础 family＋Mix，再用同一套代码并行验收全部 family。** 施工单位应是公共模块，验收样本才按 family 展开。本文是修改计划的依据，不表示下面问题已经修复。

## 1. 已确认需要纠正的逐类开发

| ID | 源码事实与位置 | 为什么增加了不必要的逐类工作 | 计划处理 |
|---|---|---|---|
| A01 | `task_generator/lift_worker.py:production_subject` 写死 F01、单实体/单目标和 `asset:robosuite/lift_cube`；`LiftWorkerCallbacks` 串联专用 child/decoder/注册/冻结。`lift_production_child.py` 和 `lift_production.py` 延续这一入口。 | 通用 worker 后接的是单任务专用的完整流程，其他类若照着补，便会复制第二、第三套生命周期；同类多目标也被额外挡住。 | 新生产入口只保留一个 `NativeVerifierCallbacks` 与一个 native verifier child；任务数、实体数、检查项从 config/可信 profile 获取。不能只删除白名单后宣称通用，必须用全部 family 的合同测试和真实统一验收证明。 |
| A02 | `oracle_registry.py:FACTS/create_registry` 要求 `terminal_goal` 和完整 approach/grasp/carry/release/retreat/hold 等阶段；只登记 F01–F05。`lift_verifier.py:evaluate_seed` 要求实际目标成功与双侧受力抓持。 | 新“统一接口”仍然把完整专家动作成功当每 seed Oracle 的必过条件，导致逐类编写和调试专家控制器；其余类只是返回 unknown，并未完成适配。 | 按原 `compatibility-audit.md §5.2` 改为必要几何、关键姿态、局部扫掠、必要短时物理检查的公共组合。检查结果允许几何/IK/局部动态等不同证据类型，不强制所有结果有完整动态阶段。缺必检实现仍是实现缺口；不能用 unknown 占位声称支持。 |
| A03 | `lift_verifier.py` 的固定 `SEED_CHECKS` 含 `oracle.attached_lift`/`oracle.grasp_hold`，`evidence_id` 固定 `lift:`，解码器依赖 `private_lift_dynamic_witness_v4`；`lift_entry.py`、`lift_measurements.py` 的不少字段围绕单个 target/freebody。 | 把公共入口、RGB、物理、保持、原注册与源校验绑定在一个 lift 报告格式上；新类需要写重复 decoder 或伪装成 lift。 | 提取一次公共观测/来源/证据登记与报告生成；保留统一 `verifier_report_v1`，required checks 由可信 profile 选择。观测按实体/具名关节/部件记录；自由刚体、固定夹具和关节机构由明确类型处理。 |
| A04 | `lift_worker.py:materialize_helpers` 通过源码字符串替换，把 `tests/integration/audit_lift_*.py` 变成生产 helper；`lift_production.py` 用 `FunctionType` 替换部分函数 globals；最近另有 metadata revision 恢复脚本。 | 测试、实验、生产实现互相依赖，改一个检查会派生多份 helper/来源清单/恢复版本；上传包容易按 family 分裂。 | 生产依赖改为公共 package API，测试调用这些 API。统一部署一份完整外层代码版本，各 GPU/job 只改变数据和运行参数。历史冻结代码/报告仍保留，恢复工具不进入新生产必经路径。 |
| A05 | `lift_catalog.py:promote_lift_catalog/geometry_domains` 专用于 F01 单中心 box＋水平桌面；`placement_catalog.py` 另做 F02/F03 转换；`stack_push_experiments.py:prepare_candidate` 又在代码中构造 F04/F05 布局、角色和指令。 | 资产投影、候选配置、参数范围与启用流程按 family 分开实现，proposer 的自由组合变成少数手写样例的生成。 | 公共 catalog 合并/投影/范围计算/校准状态更新入口；源资产差异由 source adapter 和类型化 geometry/profile 表达。手写任务移到验收配置数据；样例不作为生产 generator。保留来源/单位/碰撞/机构适配的必要代码。 |
| A06 | `lift_measurements.py:fit_physics_evaluation` 要求所有样本完整 model-fields hash 相同；`lift_production.py:validate_production_model` 仅接受这一 hash。接触参数又绑定实际 geom 数字 ID。 | 当前记录只证明一个模型范围，这是合理的证据边界；但把它变成通用设计会使对象数、资产组合等变化都需要重新写专用启用逻辑，并使数字 ID 跨场景不可复用。 | 校准计算共用一套代码，适用域用资产/碰撞部件/控制器/几何尺度/接触类别及范围显式描述，实际场景编译时重新绑定 ID。每个新任务仍实际检查模型和 seeds。旧精确模型 profile 不直接扩大适用范围，超域项仍需通过公共校准流程。 |
| A07 | `audit_place_contain_native.py`、`audit_stack_push_experiments.py`、`audit_push_player_entry.py` 各自包含场景生命周期、控制序列、报告及重开；其中历史 F05 调试已深入控制步幅/参考跟踪。 | 针对局部探究的脚本逐渐成为各类实际验收入口，算力被用于调通一个手写解法，偏离统一环境生成与初步 Oracle。 | 历史实验保留为诊断资料；公共能力迁移后，同一参数化验收 runner 接收所有 case。只保留必要的几何/目标反例 fixture，不再为每类开发一套任务求解器或生产 runner。 |

以上不是说所有 `lift_*` 函数都应删除。物理数值测量、原入口调用、重开比较、哈希校验中已有正确的公共能力应迁移复用；旧证据来源不能被改写。

## 2. 还会造成逐类返工的共用问题

| ID | 发现 | 处理边界 |
|---|---|---|
| A08 | family/predicate 对应关系分别存在于 `config.py:SUPPORTED`、`composition.py:PREDICATE_FAMILY` 和 `oracle_registry.py:RELATIONS`，后者仅到 F05。 | 采用同一份可信能力描述和检查注册表，或至少在构建时强制三者完整一致；目标算法本身保留必要差异。防止“编译支持、Oracle 漏实现”。 |
| A09 | `native_serial_compile.py:main` 在一个编译 seed 下要求 goal 初始为 false；抛错将沿 `NativeCompileCallback` 走全任务构建失败。 | 模型构建错误与某 seed 初态无效分开。编译器核对结构/模型/查询纯性；原入口后的初态成功、局部重叠等交给同一 seed verifier 拒绝并换样。不能为每 family 编写不同的重试逻辑。 |
| A10 | `config.py:resolve_bindings` 把初始关系限定为 `on workspace.table`；单主结构、目标数量和夹具的具体限制分散在结构记录/代码中。 | 横向核对这些限制能否表达已选来源和同类多目标。合法初始关系通过同一初始化解析器和可信数据表达；确实未实现的关系要报能力缺失。不能仅因取消 guard 就接受尚无构建实现的关系，也不在本轮凭空扩展任意物理结构。 |
| A11 | `parallel.py:run_jobs` 硬上限 3；实际实验又依靠按 family 的手动进程/不同 runtime 编排。 | 业务外层 worker=3/unhanded≤6 保留；全 family 离线验收使用一个独立资源调度器，按用户授权的空闲 GPU 和实际可承受场景数运行，不能套每 family 一个独立池再产生嵌套并发。 |

## 3. 应保留的差异，不属于多套代码

- **目标语义不同**：`articulated.py` 的滑动/铰链/旋钮/拨杆具名关节校验，`apertures.py` 的插入/穿越/悬挂几何，以及 `stack_push.py`/`PushMonitor` 的支撑和推动过程，是不同任务定义所必需。同一接口调用这些函数，不要求一条公式判断全部操作。
- **来源资产适配不同**：procedural MJCF、mesh、关节夹具需要不同导入方法；按源格式/物理类型复用，不按 family 复制完整生成器。`shovel`/`ice_hammer` 缺失单位或物理资料不能靠统一架构补猜。
- **profile、来源引用与测试数据不同**：不同内腔/孔口/关节/接触类别可有不同数据和数值范围。独立 profile ID 或命名空间是数据隔离，不等于独立程序；不能让 F02/F03 继承 F01 的校准结论。
- **Mix 的阶段和累计语义不同**：沿用来源结构、目标历史和阶段相容性检查，由统一图遍历调用已有检查；不为每个 Mix 任务再写完整专家流程。
- **目标检测器验收仍需要正反例**：可用专门状态/过程 fixture 检查错误识别，明确标成 checker 测试。它既不要求机器人完成整段策略，也不构成 Oracle 已证明完整可解。

## 4. Oracle 范围的明确恢复

原计划是必要条件/局部 witness，不保证一定存在完整成功策略。公共报告需要保留测量、来源和 pass/fail/unknown，不要求通用 Oracle 一律给出 `terminal_goal=True`、完整 rollout 或统一的动态阶段数。

携物路径可以基于明确标记的候选抓持变换做局部几何检查，但不能把运动学附着叫成真实动态抓取成功。若某检查确实声称接触/受力/稳定，则需对应实际测量。F05 保留推面、连续支撑、推移走廊和过程检测反例；不能因为抓取搬运可达就通过。Mix 不能把互不相容状态的单步 IK 结果简单相加。所有这些均复用公共求值器与同一报告格式。

`oracle_registry.py` 当前未部署的新草案也必须先纠正；将现有完整专家轨迹 executor 换个统一函数名，不满足本次方向。

## 5. 验收范围与待确认边界

- “支持全部 family”指全部 13 类的可信结构、目标和必要检查都在同一实现中具备实际能力；不是声称任意资产组合都有效。
- 全 family 代表用例进入一张矩阵、一个资源队列；不是 F01 验收完才开启 F02。实现和修复以公共组件为单位，回归以受影响用例集合为单位。
- 原计划的 13 类×2代表配置、20候选 seed、15交付 seed、130先验候选与26留出组合是已有工程安排；本次不再增加逐类专家任务规模。先验收益实验保持后置。
- 审查发现Mix“严格保持单来源操作图”可能过度收紧，已用具体例子询问用户；用户明确允许有依据的步骤组合/增减，现写为D67。profile 适用域的具体数值和旧函数可迁移程度属于执行时需要证据确认的工程事项，不能将未确认的泛化范围写成“用户已同意”。若后续必须新增任务核心、扩大已同意的验证强度或改变内层协议，再提出具体问题。

处理任务对应新版 `implement plan.md §4` 和 `execution-plan.md U01–U06`；本报告所有修复项在本轮仍为待实施。

## 6. 后续核查新增结论（同轮）

- A12：默认结构 `max_conditions=1`、核心role `max_count=1` 与 `config.py` 的全实体=核心角色组合，使schema虽有distractor仍无法在普通模板外加入背景。用户截图所示F03候选又在数据中明确省略背景；这不是正式LLM提案多样性的证明。U01/U02需同时修数据和绑定，U05加入丰富场景验收，不能只放宽一个计数字段。
- A13：原Mix严格同构约束已由用户D67明确放开，旧 `composition.py`、`bindings.py`、文档prompt/规则要按阶段来源和新任务依赖统一校验。背景增减与操作步骤增减分别处理；generator不得自行改已批准task。
- 更细的几何/数量/目标语义限制见 `family-boundary-audit.md`；如box支撑、至少4个孔壁、固定fixture/有限位关节均属于当前实现范围，不能冒充用户对整个family的限制。
