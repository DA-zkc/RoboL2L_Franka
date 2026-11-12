# 固定源平面的公共几何处理诊断

本次只读分析，没有修改生产代码、源资产、碰撞掩码、阈值或 Oracle 策略。建议仅处理当前真正受影响的公共观测入口和工作空间推导；不重写全部几何消费者。

## 实际证据

统一源码 `01ed073ac60d8cdb0456c09ba0e5c1e2ab69213c84b2e3fdb28ebcac6559dd8c` 已有1210项软件回归通过（139 skip）和12项真实原生回归通过。以下是另外一次真实源布局诊断，不能转记为任务通过。

目录：`B/runtime-preparation/active165-six-repair-v1/f11a-source-world-01ed-v1`。source workspace 验证在3.055s完成，完整新闭包后的 workspace 验证在14.404s完成，真实 NativeCompile 在33.165s完成。build Ref SHA `175b1050f3f48d4fa215ea2bd9af1a378e6d2dc1a5d5586af23f3a9a2f6ab51f`；实际 live/export fidelity 是 pass，compiler report 为 native_compiler_smoke_pass，workspace 收据是固定底座且 reachability_validated=false。随后38.598s在 `open_native_context → snapshot → body_collision_bounds` 拒绝 `unbounded or unsupported collision geometry`，尚未完成机制/场景/可达性验收。

实际导出模型 SHA `bb4c71dd6e47163dd66208b9688f55f6dcc545858e201db5be37efb378ad8fbe`，130 geoms、37 bodies、5 equalities。只读证据在 `.test-temp/01ed-oven-plane-readonly-evidence.json` 和 `.test-temp/01ed-oven-finite-inventory-readonly.json`。

| 实际几何 | 归属和固定证据 | 几何语义 |
|---|---|---|
| arena `floor`，geom0 | world body0 | normal=[0,0,1]，plane offset=0，mask=1/1 |
| 源 `device_floor`，geom71 | device_bulk_root body22；到world无joint，weld_id=0，mocap_id=-1 | world point=[-.1,.75,0]，normal=[0,0,1]，plane offset=0，mask=1/1 |

两平面物理共面，仍保留两份真实几何及所有原生接触，不去重或删除。MuJoCo `geom_size=[5,5,.1]` 不是有限碰撞范围；`geom_aabb=[0,0,-5e9,1e10,1e10,5e9]` 是不应当作有限实体尺寸的哨兵。

源device共有18个物理碰撞geom：17个现有支持的有限geom、1个固定plane、0个其他不支持类型。仅17个有限部分的真实world AABB为 lower=[-.502,.0459,-.0016]、upper=[.502,1.3629,2.404]；这**不是完整源实体的边界框**。目标knob joint15的实际运动后代只有geom121/122（box/cylinder），不含plane。

## 消费者范围

| 消费者 | 当前用途/是否必须完整有限体积 | 本次结论 |
|---|---|---|
| `native_context.py:82–88` snapshot | 对每个绑定实体无条件取整实体AABB；当前内部未发现读取 snapshot.bounds 数值的判定逻辑，主要是原始证据记录 | **必须改**：记录完整几何清单及明确的有限部分/无限plane描述，不因观测无法给完整有限bbox而全入口崩溃 |
| `native_protocol.py:20–41` derive_workspace_bounds | 完整physics profile开启后，再次对全部实体取AABB；最终 `judge_native.target_workspace` 实际检查的是实体根位置，不是无限plane是否装进有限盒子 | **必须改**：工作空间推导显式使用有限物理部分、真实实体根锚点、原固定机器人reach项；固定plane单列为无限基础设施，不声称被有限workspace包住。不能把1e10哨兵或显示size当体积 |
| `physics.measure_native/static_cross_entity_contacts` | 全模型原生接触、静态跨实体geom distance、质量/关节/根位置；plane只跳过有限AABB broadphase，后续仍做原生距离 | **保留**：不得用finite列表替换其全物理geom；碰撞/穿透原阈值不变 |
| `kinematics._collision_free/collision_evidence` 与局部sweep | 原生全场景碰撞，包括机器人与地面 | **保留**：plane及其mask不得过滤 |
| `local_mechanism._contact_configuration/_full_requested_sweep`、`kinematics._scalar_sweep_step` | 实际目标joint的后代几何；本例knob后代是2个有限geom | **本例无需改**：仍全场景碰撞；不因资产根含地面而把地面当把手或转动半径。若未来plane确实在运动后代，不能默认为固定或套有限半径 |
| `native_candidates.native_grasp_candidates` | OBB/compound候选；可由调用者限定实际操作部件geom | 本例机制已显式限定上述2geom，无需改候选集合。其他调用若请求含无限geom的完整可操作体，不得把哨兵转成有限抓取尺寸，须明确缺有限体积证据 |
| `parts.collision_bounds_in_frame`、`native_candidates.oriented_bounds`、`local_witness.functional_intervals` | payload完整体积、功能区间/入口扫掠的有限边界 | **保持严格**：不允许用有限子集冒充完整payload；无法提供所需完整范围时measurement必须明确unknown/缺适配，不能pass |
| `native_domain.observe_generated_goal` | 非joint目标的subject底高/完整subject几何；inside分支对target bounds仅取geom IDs算穿透 | 当前fixed mechanism在此前joint分支返回，不触发整实体bounds；无需为本例改goal。将来仅需geom IDs的调用应直接枚举全物理geom，不能靠partial AABB取得子集；真正需要完整体积者保持严格 |
| `stack_push.native_box_support/native_push_sample`、`native_push_candidates`、短push probe | 被操作subject完整footprint/底高 | 现有自由刚体用法保持不变；不借固定基础设施例外给无限payload通过 |
| `native_verifier_child.apply_calibration_fault` | workspace_exit直接用根位置；标准deep_penetration采用独立实际运动碰撞对，无AABB；legacy非独立fault用整实体中心 | 标准路径无需改。legacy中心不可对无限实体伪造；若实际触发，明确无可用注入/pending，不能把unknown→unknown计为检出 |
| `reference_layout` | 旧tabletop布局搜索的有限组包围框；此前原生碰撞/settle检查仍独立 | 不改成新的world布局求解器。若此旧搜索实际被请求处理无限组，缺适配明确unknown，不能用裁平面或有限子集证明布局合法 |
| `source_geometry.measure_source_envelope`、catalog envelope→`source_domains/source_scene/proposal_inputs` | 来源几何域/推荐位置与半径；旧有限envelope路径拒绝plane，bulk记录里有1e10哨兵 | 本轮不全量迁移目录/重写域系统。现有plane envelope不得作为有限完整体积证明；新的实测推荐若使用有限部分必须显式标scope，硬物理检查仍原生全量 |

## 可实现的最小设计

1. 在 `geometry.py` 增加只读几何inventory/extent分解，统一枚举原来的全部物理geom。分为现有支持的有限geom、真正的plane、其他未支持类型。固定plane必须由实际body祖先链无joint、world weld以及无mocap证明；记录native名字/ID、owner链、world法向/offset、mask、源model Ref。不能按family、资产名或root是fixture就认固定；移动或无法证明固定的plane不得走例外。
2. 保留现有 `body_collision_bounds` 的**完整有限体积**合同。全有限实体继续原算法/原返回值，不暗中“skip plane”。新inventory提供 `physical_geom_ids` 全集、`finite_component_bounds`（可为空且明确仅有限部分）、`fixed_planes`、unsupported/unresolved清单；完整实体含plane时 `whole_asset_bounds` 明确不可给有限值。不要把finite子集放到旧的全体 `geom_ids` 字段以免碰撞消费者丢地面。
3. snapshot只改为可记录该分类事实。它不是一个新的Oracle pass；物理采样和全场景碰撞照旧。正常有限桌面实体的bounds保持原精确结果。
4. `derive_workspace_bounds` 是本例完整verifier中第二处必须接入。其原机器人reach公式、扩张公式和阈值保留；输入使用明确的有限部分及实际根锚点，固定无限plane单列。此输出只界定原已有的根位置检查，不认证整个无限实体处于一个有限盒子中。对移动plane/其他未支持类型不能静默忽略，须给明确未支持/unknown测量原因，不产生pass。该证据scope随新代码/私有profile元数据绑定，不能冒用01ed的既有测试结果。
5. 其他确需完整payload/容积/局部区间的消费者继续要求完整有限证据；这次不为了让含plane资产无条件通过而改写它们。只有后续真实同场景指出调用点确有纯geom枚举需求时，才最小替换该调用。原生碰撞路径不变。

不建议把source plane从asset XML移动到arena来解决：即使world几何相同，源所有权、geom绑定、parent contact及静态跨实体测量都可能改变，现阶段没有必要承担这层额外语义变化。只读分区足够解决当前观测合同缺口。

## 下一步最小验证

按用户批准的加速流程，在独立server调试目录仅同步公共变更与测试，先重跑同一真实失败场景，再正常有限桌面对照，然后受影响测试，最后整库和正式封存。

- 同一完整oven仍130 geoms/5eq、两个plane的pose/mask/碰撞保持；snapshot和完整physics profile都可真实执行，不提前认定scene或Oracle通过。
- 全有限fixture新旧bounds逐值相等；inventory严格覆盖全部物理geom且finite/plane互斥。
- 固定斜面/平移平面记录实际法向/offset，不能按显示size裁切；真实物体穿过plane的negative仍由相同原生碰撞和阈值检出。
- joint/mocap或未知类型不能静默标固定；plane-only实体无有限体积则不造零尺寸框。
- 完整payload bounds要求仍拒绝有限子集冒充；必要区间与原采样精度不变。

这只恢复D59/U03的统一观测、物理和局部必要证据流程，不新增运输策略/完整求解器，不保证任务可解，不修改原AC/Player/V。

## 实际公共修复诊断（aab685bc）

在独立服务器调试目录 `debug-workspaces/fixed-plane-v1` 中应用三处公共源码差量。新代码身份为 `aab685bcb77713ea5482093913e62467a52023ca3134c62caae87eb66cc77372`。原冻结版本及 AC/Player/V 未修改。

- 9 项针对性软件检查通过。
- 5 项原生回归全部通过，1.129 秒，无跳过：真实完整炉具导出几何保持、固定平面与穿透负例、移动/mocap 平面拒绝、有限桌面与冻结旧版边界逐值一致、仅平面场景不伪造有限体积。
- 同代码并行真实案例：炉具构建 21.29 秒、输入准备 15.21 秒；桌面对照构建 18.59 秒、输入准备 14.67 秒。炉具已越过原固定平面 snapshot 报错。
- 初轮全局/seed 收集均因诊断脚本漏传 `registration_closure` 失败，实际异常 `KeyError: registration_tool`。这是诊断接线缺项，不能报告 Oracle 通过。修订诊断脚本复用已完成构建，接回原字节不变的注册接口重跑。
- 本轮不是正式校准或训练准入；`qualified=false`，训练未启动。动态分配实际使用 GPU 0/1 构建和准备，seed 检查分配 GPU 2/3，各预留五个场景位置。


补齐原注册闭包后的run-v2完成：桌面global/seed均pass；炉具global三项pass、goal controls unknown，seed因源关节微越界及mount穿透fail。具体几何映射：mount0_pedestal_feet_col与device_bulk_geom_22重叠0.1498786m，mount0_pedestal_col与bulk_geom_22/28重叠0.0470998/0.0495242m；floor与bulk_geom_22为0.0016m。所有源knob正侧约2.43e-5rad，来源初始化为0，未修改容差。

公共安装配置修复：workspace.robot_mount.mount_type可显式null/default/SDK模型名；未声明保留旧默认。LIBERO构造函数硬编码mount_types=default，首个c72版本重复传参数导致真实compile fail；保留该失败。后续2c1d432a在公共_load_model前设置SDK robot_configs的mount_type，经原SDK装配，不删除已生成碰撞几何。20项软件回归通过。run-v4炉具与桌面均实际compile及prepare通过；后续结果待核对。此修复不改变固定机器人根坐标、资产坐标、原训练loop或物理阈值。
