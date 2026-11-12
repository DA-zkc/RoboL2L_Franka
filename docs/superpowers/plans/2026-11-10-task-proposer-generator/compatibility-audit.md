# 资产、现有接口及 verifier 参数核对 v1.0

2026-11-10，只读源码/文件审计。**已核实接口与资产资料；没有安装依赖、构建仿真、执行 Player 或完成运行兼容验收。** 本文把可据源码确定的路线与后续运行门分开，不能将“同为 MuJoCo”直接当作全部资产已经兼容。

## 1. 代码与来源锁定

| 用途 | 来源 | 核查快照 |
|---|---|---|
| 固定内层与实施基线 | 本地 `work/robol2l-main-audit` main | `735069658cca2fdc4b0fe33080a6ebda40563515`；本次读取工作区干净 |
| 用户 GitHub main proposer 写法 | [Hpesojyjx/agentic-robotics-rsi](https://github.com/Hpesojyjx/agentic-robotics-rsi/tree/91a685d8558cb7ed444814329b115899f0434056/src/task_generator) | `91a685d8558cb7ed444814329b115899f0434056`，本次查询 main 得到；不是前一行 RoboL2L 仓库的同一 commit |
| 原版 LIBERO-PRO 数据/资产/语义 | [Zxy-MLlab/LIBERO-PRO](https://github.com/Zxy-MLlab/LIBERO-PRO/tree/eafdb809426b13153aa1e4c42d6601844217dfec) | `eafdb809426b13153aa1e4c42d6601844217dfec` |
| robosuite 源结构 | [ARISE-Initiative/robosuite](https://github.com/ARISE-Initiative/robosuite/tree/5ce6643f3092639d08f7b0f90ed1c6a84f50552c) | `5ce6643f3092639d08f7b0f90ed1c6a84f50552c` |
| robomimic 元数据/别名 | [ARISE-Initiative/robomimic](https://github.com/ARISE-Initiative/robomimic/tree/d309eaecc18acf4152a830a895a6984b8ac71b05) | `d309eaecc18acf4152a830a895a6984b8ac71b05` |
| MimicGen 子集 | [NVlabs/mimicgen](https://github.com/NVlabs/mimicgen/tree/c0fbff22ba40060f05a917a80817f3f5c20731e7) | `c0fbff22ba40060f05a917a80817f3f5c20731e7` |
| MimicGen 依赖的 task-zoo | [robosuite-task-zoo](https://github.com/ARISE-Initiative/robosuite-task-zoo/tree/74eab7f88214c21ca1ae8617c2b2f8d19718a9ed) | `74eab7f88214c21ca1ae8617c2b2f8d19718a9ed` |
| Kitchen 来源 | [Farama-Foundation/D4RL](https://github.com/Farama-Foundation/D4RL/tree/89141a689b0353b0dac3da5cba60da4b1b16254d) | `89141a689b0353b0dac3da5cba60da4b1b16254d` |
| 环境检查参考 | [Playful-RATs/RATs](https://github.com/Playful-RATs/RATs/tree/1fd2ef56857cfde6d5d815fc49a9fe9b0a531beb) | `1fd2ef56857cfde6d5d815fc49a9fe9b0a531beb` |
| Player harness 源码核查 | [NVlabs/ASPIRE](https://github.com/NVlabs/ASPIRE/tree/fa00f0ef2bc1d91d594b9aa502c22133c9f538f7) | `fa00f0ef2bc1d91d594b9aa502c22133c9f538f7` |

RoboL2L README 指向的 `Wzz-D/RoboL2L` 远端 main 本次连接器访问返回 404，无法据此确认它的远端最新 SHA；不把本地快照说成最新远端。用户实际可访问的 generator main 已另行读取，完整采用其写作风格见 prompts 文件。

**来源版本不等于运行依赖版本。** ASPIRE 的[依赖锁](https://github.com/NVlabs/ASPIRE/blob/fa00f0ef2bc1d91d594b9aa502c22133c9f538f7/configs/dependency-lock.json) 指向 `uynitsuj/LIBERO-PRO@47aaa8038930bcdc84ab9ea2867e2ffc8039ab4a` 与 `Max-Fu/robosuite@a498b087d4bc5a3981e3d27030d09bc537a537f3`。不能把所选官方 source commit 当作可直接一同升级安装的运行版本。实施时保留原已工作的 ASPIRE runtime，导入上表原版资产与任务结构；记录 source→adapter→runtime 三层版本。先比较 fork 与官方相关解析/模型接口，再跑 G1；不改 Player 依赖来凑兼容。当前机器未提供实际部署环境锁，G1 在运行机器记录 Python、MuJoCo、robosuite、LIBERO、ASPIRE、渲染/控制版本及文件哈希，随后所有任务固定该 lock。

## 2. 资产适配与来源去重

### 2.1 统一导入合同

每个 `AssetManifest` 至少含：`asset_ref/source_commit/source_paths/source_hashes/license_ref/adapter_version/status`，SI 单位与坐标变换、依赖闭包、collision/visual 区别、质量/惯量来源、关节类型/限位/阻尼、body/joint/site/geom 名称、抓取/支撑/容器内腔/配合口等 affordance、校准报告。所有对引用文件的修改只发生在新的适配目录，原源文件只读。

构建时给每实例的 body、joint、geom、site、mesh、material、texture、actuator、tendon、equality、sensor 和 default class 加命名空间，重写所有交叉引用和 includes。不能只重命名顶层 body。检测器使用具名绑定，不沿用 Kitchen qpos 下标或 robosuite 内部对象序号。free joint 与固定装置分开；删除被导入环境的第二套机器人、相机/控制器和全局 option，保留所需装置的关节/约束。

| 来源 | 已核实的适配依据 | 具体工作及能力门 |
|---|---|---|
| LIBERO-PRO | [HopeBaseObject](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/envs/objects/hope_objects.py) 引用 `assets/stable_hope_objects/<name>/<name>.xml`；存在原生固定旋转轴/角。articulated 资产引用独立 XML | 保留 native orientation，不让 generator 的任意 yaw 覆盖不支持的朝向；导出内腔/关节/命名绑定并验证 reset。`WoodenCabinet` 来源 open 范围约 -0.16 至 -0.14，close 约 0 至 0.005，须绑定正确关节，不推广为所有柜子阈值 |
| robosuite | XML 与 Python procedural object/环境建模混用；构造参数不包含全部 task | 将 procedural 资产导出成独立 MJCF，使每对象有稳定 `.file` 和依赖哈希，供原注册工具读取；继承其物理值，按 Panda/当前 MuJoCo 重编译 |
| robomimic | `env_meta` 描述底层环境及 env_kwargs，不是独立物理模型库 | Lift/Can/Square/ToolHang 等映射 robosuite canonical 来源；独有参数、初始化、checker 差异保留 variant，不重复复制成新 family |
| MimicGen | 环境类经常继承 robosuite/task-zoo；task_spec 多为示范生成配置 | 保留 D/O 变体真实初始化和 checker 差异；不用演示插值/噪声参数充当物理配置，不把示范分段强制成解题顺序 |
| D4RL Kitchen | 固定厨房模型＋具名 element 的目标向量/阈值，原 `TASK_ELEMENTS` 有累计完成记忆 | 抽出厨房装置资产，替换为本项目固定 Panda/夹爪；把源状态索引映射具名关节/物体。拆分 fixture 的 F09/F10/F11 与完整 Mix 均保持参考来源；原 Franka 名称不保证 robot/gripper 可直接替用 |

逐任务去重表已在 `benchmark-task-mapping.md`：例如 Lift/Can/Square 来源别名合并，StackThree 不与 Stack 删除成同任务，Coffee 与 CoffeePreparation 不合并，MimicGen Kitchen 与 D4RL Kitchen 分开。ToolHang 完整任务归 Mix（装架＋悬挂）；只有预装支架才成为 F08。Door 的 latch=True 归 Mix，latch=False 可用于 F10。擦拭与双臂任务不进入可选清单。

### 2.2 用户两个资产的实际只读盘点

| 文件 | 大小/几何结果 | SHA-256 |
|---|---|---|
| `/Users/josephying/Downloads/shovel/shovel.obj` | 5,044,187 bytes；37,516 vertices；包围盒跨度约 (0.070708, 0.310000, 0.072012) **原坐标单位** | `ae7059d64e114d9813f0386ee8dce4a42c2573ada4142fca0ab51fd61bcadc27` |
| shovel.stl | binary STL；75,028 triangles | `8eff88d14ac26ae6d219f7fcf2f00fe107ddc81a93e062d55a3aec69f12c3f0e` |
| shovel.usdz | 仅发现 `model.l38y389n.usdc` | `f7929e0f4918269ee059c82befc9939bc5ae0eda54601aeb7880d48b36200d33` |
| `/Users/josephying/Downloads/ice_hammer/ice_hammer.obj` | 4,121,915 bytes；30,940 vertices；包围盒跨度约 (1.887147, 0.247000, 0.247153) **原坐标单位** | `895a9c74f91e17a68d8eb1ccb0e47b6398a3add8f9ebe5b1cc3abf05b8ed5e26` |
| ice_hammer.stl | binary STL；61,876 triangles | `88c45ee524297cf92a3158415ee2e8a5d25589e9d0386f13a8b113bf528ff294` |
| ice_hammer.usdz | 仅发现 `model.890kr3th.usdc` | `6fdb3f3e9ddf5669e8d550761114c43263cbc766cecdc6e285ec361d09074937` |

OBJ/STL 本身没有可据本次检查确认的米制单位；USDZ 内是二进制 USDC，本轮未解码其 metersPerUnit/upAxis。未发现 MJCF、质量/惯量和碰撞适配，不根据长度猜“米”或擅自缩放 ice_hammer。

实施状态先为 `candidate_only`。T02 中使用已有 USD 工具只读解析单位/轴；若单位仍缺，独立记录 `units_unresolved`，不阻塞其余 benchmark。必须取得可靠尺度或明确命名为新的合成尺寸版本并有授权后，才能生成物理适配；本计划不擅自确定真实尺寸。处理为普通刚体被抓取/放置的资产，不暗示破冰、散粒或形变能力，不启用夹爪持工具擦拭。

## 3. 生成后端与不改内层的接入路线

选择 **LIBERO 兼容的 generated Panda 环境作为统一交付宿主**；robosuite/MimicGen/Kitchen 是资产与任务语义来源，不要求把各原生整套后端安装到 Player。源任务之外的新组合明确标记 generated，不能宣称是原 benchmark 分数。

源码支持以下扩展点：

- [LIBERO benchmark 注册](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/benchmark/__init__.py) 有 `register_benchmark` 和 `get_benchmark_dict`；[环境映射](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/envs/bddl_base_domain.py) 有 `register_problem/TASK_MAPPING`；对象通过 `register_object` 注册。
- [ASPIRE LiberoSuiteRegistry](https://github.com/NVlabs/ASPIRE/blob/fa00f0ef2bc1d91d594b9aa502c22133c9f538f7/src/cap_harness/libero/registry.py) 读取上述 benchmark mapping；suite 提供 `n_tasks/get_task/get_task_init_states` 即可描述任务，task 可提供直接 `bddl_path`。
- [ASPIRE reset](https://github.com/NVlabs/ASPIRE/blob/fa00f0ef2bc1d91d594b9aa502c22133c9f538f7/src/cap_harness/libero/adapter.py) 的 seeded路径不使用saved state；实施时发现部署registry仍拒绝空init-state list，因此生成suite须附真实采集并哈希冻结的非空原生状态资料。正式seeded路径不恢复这些资料；saved模式才用 `(seed-1)%len(states)`。现有 Player 的 LIBERO profile 已是 seeded。
- [OffScreenRenderEnv 的入口](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/envs/env_wrapper.py) 从 BDDL problem 名称定位 `TASK_MAPPING`，使用 Panda、OSC_POSE 和默认夹爪。

具体实现为独立环境插件包 `runtime_plugins/tg_generated_env`。使用注册 API 增加自有命名空间的 suite/object/problem，不替换 ASPIRE registry 类、不 monkey-patch Player。每任务一个稳定 `tg_<fingerprint前缀>` suite，task_id=0；suite `get_task()` 返回准确语言/BDDL，`get_task_init_states()`返回真实采集并哈希冻结的原生状态列表，满足registry的非空要求；正式seeded reset仍从冻结config采样，不做saved-state回放。

原入口没有通用插件加载参数，因此需要在**专用仿真虚拟环境**安装该包及一个受环境变量控制的 `.pth` bootstrap。仅当 `TG_BUNDLE_REGISTRY` 指向本次只读 registry 时加载；否则无副作用。启动所有相关 Python 进程前同时设置现有 `LIBERO_CONFIG_PATH`，不能等 bootstrap 之后才设。bootstrap 只调用环境库注册 API，不改源文件/Player 工具表；使用不同前缀、检查注册碰撞。所有原 runner 子进程继承同一 registry 和 runtime lock。此路线是本次确定的工程实现，**还没有证明实际部署版本的加载顺序兼容**；G1 必须从原 cap-harness CLI 的全新子进程验证，不能拿手工注入 registry 的进程通过来替代。

`GeneratedPandaDomain` 继承来源基类并实现自己的模型/初始化/目标检测。需满足现有注册器实际访问的 `objects_dict/fixtures_dict/obj_body_id/obj_of_interest/model/sim`，各 object 有 `.file/category_name/joints`。固定目标图编译为 BDDL 表达和对应 checker；新 predicate 的解析/绑定在环境插件内实现并用原 wrapper 测试，不使用无意义永真 BDDL 目标欺骗接口。累计/有序目标的 episode 状态属于**环境状态**，由 reset 清空并由仿真 step 更新，不改 Player 或 V。

资产在编译时成为实体 MJCF 文件；如果源是 procedural class，则导出为新适配文件。插件/sidecar config/checker 的哈希由外部 build manifest 额外绑定，因为原注册收据未必覆盖自有插件 Python。既有 native registration 所要求的模型 XML、对象、目标身份和源码依赖仍全部通过。

G1 如果不能做到“原 CLI 新进程自动发现＋原注册器15 seed重开”，即记兼容门失败，停止交付；后续可在外部插件修正加载/模型适配。若唯一可行方案需修改 AC/Player/ASPIRE API，则报告具体冲突，不按本计划越界修改；这不是把尚未证明兼容说成已经通过。

## 4. 原 loop 接口事实与外部字段映射

| 读取/调用 | 实际合同 | 外层行为 |
|---|---|---|
| `tools/register_libero_family.py` | 只核验已安装任务，正好 15 个非负 distinct seeds；≤0.05 m/15°；真实 initial/reopen 收据 | 先安装 generated suite；调用原工具，不把它当安装器 |
| `acv/task_family.py:validate` | `task_family_v1` 是同一完整任务15布局，固定 objects/goal/type/target | 新的语义 family 保存在外层，不能把 F03 塞进内层当它已有含义 |
| `player/context.py:build/read_campaign` | context 的 benchmark/suite/task_id/aspire_root/run_root/gpu；campaign 提供 dev/unseen/heldout 等 | 为每新 task 创建独立 run_root 和 campaign，dev=最终15，其余沿用运行方 |
| `BranchStore.start` | 校验 family 和 context、准备 handoff；同 branch 同内容可重试 | 只负责启动原流程入口；不代表已自动调度 Player 模型 |
| `BranchStore.status/library` | 状态、round refs 和最终 admissions；引用有完整性校验 | 外部映射到 family/task，统计 coverage；不修改 DB 内部结构 |
| `verdict.baseline/guided` | 原 V 的 solved/final_successes/final_trials/solve_iterations | 原样读取；admission winner 指向 canonical guided；无 winner 不发明最终 guided |

本地参考路径均相对固定 main checkout。已有注册重开容差：位置 `1e-7 m`、旋转 `1e-5 deg`、joint qpos `1e-7`。这些是**同 seed 重开一致性阈值**，不是碰撞/任务成功阈值。

历史实现差异：用户 generator main 的 `aspire_bridge.py` 使用限定进程内 registry 替换，且有硬编码机器路径；旧 native adapter 路线还涉及不同机器人/场景与忽略 seed 的 reset。它们不是本计划满足 D45 的默认接入方式。可借用原 prompt、已有 schema/报告思路和解析辅助，不能整包合并旧 selector、单 source、预算、RoboCasa 或 monkey-patch bridge。

## 5. Environment verifier 的实际检查与参数

RATS 的 [creator 运行检查](https://github.com/Playful-RATs/RATs/blob/1fd2ef56857cfde6d5d815fc49a9fe9b0a531beb/rats/agents/environment_creator.py#L865) 包括 seed 0/1 reset、图像基本有效、对象存在/位姿有限、谓词可调用和初始接触。它的机器人约3 mm、其他物体约30 mm 穿透界限有排除规则；没有完整任务 IK/路径或可解证明。本项目保留这些检查职责，增加以下有明确作用域的检查，不直接照抄全局30 mm阈值。

### 5.1 profile-v1 工程起始参数

以下为**待实际校准的实施默认值**。生产 `enabled=true` 必须附 G2 校准报告；LLM 无权修改，失败后不能在线放宽。时间、采样分辨率和 IK 次数是单次检查算法参数，不是外层累计预算。

| 项 | 首版值/计算 | 检查和结果解释 |
|---|---|---|
| 静态语义 | 所有 asset/profile 引用存在；非零正惯量/质量；合法 joint limits；目标不自相矛盾；所有 required checks 有实现 | 缺库/不支持 checker 为 global fail→skip；不是换 seed |
| 初始化 | 原 reset 完成后观察、qpos/qvel 有限；模型绑定准确；goal 初始为 false；初始关系和关节满足 config | 局部重叠/初态已成功为 seed fail；全局命名/构建错误 skip |
| 图像 | H/W>0，RGB 通道正确，像素有限，`max-min>0`；继承原相机 profile | 空白/异常图为 fail；不把遮挡程度或任务难度当图像无效 |
| 短时保持 | 原 reset/settle 后复制状态，零目标位移且保持夹爪，模拟 1.0 s；每原 control step 检查，末0.2 s看静稳 | 原 task/Player 不消耗这些步骤；使用独立实例/副本并再reset确认 |
| 非预期穿透 | robot–scene 起始 cap 0.003 m；其他刚体 pair cap=`min(0.003 m,0.05×较小特征尺寸)`；精密配合另 cap≤最小净间隙/4 | 每 pair 阈值由来源有效接触分布校准且≤cap；超界是观察到的物理失败；非接触起始体不允许深穿透 |
| 接触例外 | profile 显式列出相邻 link、关节连接、容器底/支撑和合法装配接触 pairs | 不像宽泛排除那样忽略所有 table/ground；支持接触仍测穿透，例外不免除稳定性 |
| 无动作漂移 | 需静稳刚体初值≤0.01 m、≤5°；末0.2 s线速度≤0.02 m/s、角速度≤0.2 rad/s | 仅适用声明静稳者；source 允许的自由关节按其合法平衡范围校准，不能对运动装置一刀切 |
| 支撑/掉落 | 预定支撑几何/接触存在；COM 不穿过支撑面，底部越界>0.005 m或离开允许工作区报错 | 支撑面/内腔由模型几何和profile获取，不用全局 z=0 判断 |
| 几何容差 | `max(1e-5 m, 1e-4×特征尺寸)` 做计算误差；功能性间隙由资产 profile | 解析孔比部件小等可证矛盾 fail；几何资料不充分 unknown，不用粗 bounding box 假装内腔 |
| IK | 每关键位姿8个确定性起点，每起点最多100迭代；末端误差≤2 mm/5°，精密配合须进一步≤净间隙/4 | 检查关节范围、自碰撞/环境碰撞；找到局部 witness 才pass，有限搜索无解仅unknown |
| 局部路径 | approach/retract 及关节操作/装配扫掠；平移采样步≤5 mm、转动≤2°；狭窄处≤净间隙/4，自适应细化 | 中间碰撞候选无效；找不到通路unknown，不宣称整个任务不可解。离散检查只作为局部必要证据 |
| 重开 | 原注册器 15 seed 的1e-7 m/1e-5°/1e-7 qpos；再核对 plugin/config/runtime hashes | 不一致拒绝交付，不通过放宽阈值“解决” |

校准方法固定：每 family 的2个来源忠实/变化例，各取20个**外部校准 seed**，保存所有 reset/hold 测量；pair 门限建议 `max(数值误差底限, 有效例观测最大值+数值误差)`，且不能超过上表 cap。再逐项构造已知穿透、悬空、越限、遮断通路、目标错误和重开漂移坏例。若好例与坏例不能被同一 profile 区分，修资产/接触分类/检测实现或拆 profile；禁止仅提高阈值直到全部通过。校准样本数量不证明充分性，G2 报告保留原始例和异常。

### 5.2 各 family 必做 Oracle 证据

所有行还要求目标初始未完成、所有目标分别检查、固定 Panda 的关节/碰撞约束和场景关系成立。相同 family 多目标还检查共同终态空间能否同时容纳；不得分别可行就忽略互相占位。

| Family | 必要条件和局部 witness |
|---|---|
| F01 | Panda 夹爪宽度/接触与对象抓取区匹配；可达抓取/抬起位姿；抬高所需扫掠空间 |
| F02 | 目标支撑面积、方向和物体底面可兼容；放置/释放/退让空间；终态支持稳定 |
| F03 | 已开放入口和**真实内腔**可容纳对象及必要夹爪退让；到入口/放下位姿与局部通道；不需要开盖 |
| F04 | 上下物体支撑/重心投影与接触面，stack pose及退出空间；不会同时要求别类操作 |
| F05 | 物体始终受平面支持，推触位置/方向与通道可达；checker 检测接触推动、无超限抬起/抓起搬运 |
| F06 | 配合件尺寸/轴线/入口间隙、插入深度与装配顺序必要性；接近及插入扫掠 witness |
| F07 | rigid needle 与 ring 孔径、穿越轴线/两侧局部空间；真实穿越关系，而非中心距离近似代替 |
| F08 | 支架初始已安装，挂孔/挂钩与物体匹配，悬挂后有支撑及释放空间；不含装架 |
| F09 | 目标滑动关节/把手具名绑定、目标范围合法，操作路径局部可达/无阻挡；不会要求解锁另一类核心 |
| F10 | 铰链轴/限位/把手与整段门板扫掠可行；无未解除 latch，或应归 Mix |
| F11a | 旋钮转轴、目标区间/方向、夹持/旋转空间；不凭关节 hinge 名称把拨杆归旋钮 |
| F11b | lever 运动轴、偏置接触部位/目标区间及扫掠；使用真实机构机制 |
| Mix | 对来源完整结构的每节点套用相应检查，依赖边无矛盾、所需装置状态相容、后续局部空间仍存在；achievement_set 记忆/顺序按来源，不要求整任务成功 rollout |

判定聚合：有明确失败→fail；无fail但任一required unknown或缺证据→unknown；所有必检pass且全局门通过→pass。不适用的检查必须由 profile 声明并说明原因，不能把未实现必检写 not_applicable。所有有限搜索 miss 都记录原因，不能统计成“物理不可解”。

### 5.3 验证层的隐私与效率

Oracle 可在协调器检查真值几何、局部 IK 和仿真状态，但不发布给 Player。局部姿态/路径只记录在私有检查证据；对 proposer 仅返回精炼失败条件和出处。独立 verifier sidecar 不改变内层 `V`。候选轮次不会增加 AC 轮次，1秒保持不会消耗正式 Player 步数，未知 seed 换样规则不增加外层总预算限制。

## 6. 调查闭合与剩余执行门

R01–R07 的**计划所需源码调查**已形成来源清单、去重、导入合同、扩展路线、参数和字段映射；它们不再是待用户定夺的问题。真实兼容、物理标定、13类构建、重开、性能/先验收益仍是 `execution-plan.md` 的 G1–G5，不能在本轮标记通过。自有资产单位缺失及无入库 guided-final 缺口已给出保留/降级方式，不要求改变内层或阻止其余工作。


### 实施核验更新（2026-11-10）

G1已在独立运行目录通过3项真实测试（原生任务发现、公开API的RGB像素检查、原工具15-seed注册/重开）。运行使用801abf6原loop及未修改的ASPIRE源码副本；共享cap-harness是既有计算代理，会过滤自定义环境变量，因此专用runtime使用同一官方CLI函数的独立入口，原代理/共享环境未改。原始空init-states推断已按实际registry行为纠正。G1仅证明接入，不代表统一编译器、13类资产/Oracle、系统验收或训练验收已完成。
