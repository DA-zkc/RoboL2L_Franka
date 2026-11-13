# 轻量 Oracle 方案与范围审计（2026-11-12）

用户已明确认可“局部可行性检查＋共同目标构型＋短时稳定检查”，并要求同场景再测一轮量化加速。下文历史审计中的“只读/未修改”描述审计时点；当前已授权实施和对照测试。


结论：必检种类基本符合原计划；额外门槛主要来自 automatic collector 将多个局部证据耦合成同一个完整 stage 的同源抓取、全程携物和真实释放搜索。它并未执行完整 Player rollout，但已经承担了接近专家规划器的长距离路径和组合求解。下面区分必检内容与当前采用的、更强的取证方法；本次没有修改检查标准或代码。

## 原约定

- `implement plan.md:117` D59：几何适配、关键姿态、必要局部空间、阶段兼容，不要求每 seed 完整成功演示。
- `implement plan.md:206–208` U03：统一物理/几何/IK/局部扫掠；静态或 IK 证据不包装成动态动作阶段；实际接触/受力/稳定仍须实测。
- `execution-plan.md:63–64,79,142–144`：公共必要检查，不以专家 executor、固定完整动作阶段为前置。
- `compatibility-audit.md:112–113`：原 IK 次数/误差、所有碰撞约束、局部 approach/retract/操作扫掠分辨率保持；finite miss 为 unknown。
- `compatibility-audit.md:120,124–136`：每目标分别检查；共同终态容纳、Mix 状态/依赖/后续局部空间必须验证；明确不要求完整任务成功 rollout。
- `config-verifier-priors-acceptance-draft.md:124,136–144`：携物的**局部**通过空间、局部必要证据；不要求 candidate seed 完整成功演示。

## 必检与额外门槛对照

| 项目 | 计划要求保留的真实证据 | 当前更强的取证/耦合 | 代码证据 |
|---|---|---|---|
| required checks | 每个条件的 grasp/功能几何/key poses/local path/object sweep、适用的短稳/机构或push过程，以及shared scene | required kinds本身不是主要偏差；应保留每项覆盖和三值聚合 | `oracle_registry.py:131–165`; `oracle_checks.py:137–153,156–176` |
| 源接近 | 抓取区/夹爪实际匹配、带原碰撞阈值的关键接近/接触姿态及其必要局部段 | 要求从实际home/opened整条机械臂路径一直连到接触姿态；不是仅接触附近局部approach | `target_continuation.py:22–83`; `path_search.py:11–48` |
| 携物 | 来源真实姿态/孔口/支撑所需局部运动区间，含物体几何和机器人碰撞 | 固定同一个源抓取变换，从源位置一路规划至完整终态，目标IK/全部携物RRT/原目标精度全部贯通才认可；失败会否定原本合法的静态目标/关键姿态 | `attached_path.py:19–56`; `target_continuation.py:135–147` |
| 共同终态/组合 | 所有同时条件在同一真实模型中能容纳、无穿透/共享关节矛盾；Mix依赖与后续局部空间相容 | 静态完整stage已合法后仍必须让每个条件找到同源grasp的接近+全携物/释放；因此跨目标候选×源抓取做完整continuation回溯 | `native_auto.py:89–95`; `native_candidates.py:397–427,468–478`; `target_continuation.py:131–157,199–209` |
| 释放/短稳 | 真实释放空间/退让空间、终态无夹持接触及任务所需短时支撑稳定；声称接触/稳定仍须实测 | 携物到静态目标失败后，枚举释放候选与实际开指端点；每次重跑attached路径、原控制器开指+1s settle+1s稳定（当前F04）；还要求所有其他实体保持在IK级误差内，然后将释放终态重新拼合全stage | `target_continuation.py:140–145,162–197`; `native_release.py:88–143`; `native_candidates.py:397–412` |
| shared scene判定 | DAG、状态区间交集、同时终态占位以及实际局部空间证据 | evaluator本身检查这些局部条件；automatic采集却把geometry_complete设置为“所有stage continuation及所有pose groups成功”，因而放大成上述全程求解门槛 | `oracle_checks.py:103–127`; `native_auto.py:230–233` |

需要避免误读：`oracle_registry.py:64–75,172–178` 中旧 `StrategyOracleAdapter` 的完整动作 phases 不是当前 automatic 生产检查入口。当前入口是 `native_verifier_child.py:104–107` → `native_auto.measure`，并由 `OracleRegistry.plan` + `run_checks` 聚合。

## 每个当前 required check 的边界

以下15种是当前 `OracleRegistry.plan` 联合集；`clearance` 有通用checker但当前family映射没有单独required该kind。行内“额外耦合”不是说已有几何结果均被改错，而是说明其采集/完成返回受哪些更重操作阻挡。

| check | 原计划要求 | 当前额外耦合/阻塞 | 必须保留的真实证据及建议修正 | unknown 的含义 |
|---|---|---|---|---|
| grasp | 夹爪宽度、抓取区和实际接触匹配（audit:124） | stage continuation要同一源grasp通过后续完整运输/释放才结束选源 | 保留真实源geom、碰撞检查、原IK、实测双边接触和closure；source抓取witness单独记录，不宣称动态抓取成功 | 没找到合格接触构型，非“任务不可能抓” |
| support | 底面/支撑面积/COM/接触相容（audit:125,127） | 几何raw可独立pass，但collector等待全stage continuation返回；释放实现可替换终态 | 保留同一共同终态真实支撑几何/COM/接触/原物理检查；依据静态stage结果取证，不等待源到目标运输 | 支撑几何或构型证据未得；明确几何矛盾仍fail |
| cavity | 实际开放入口、内腔、放下和退让空间（audit:126） | 几何raw独立，但完整运输/释放成为返回及其他required门槛 | 保留来源内腔certificate、入口、放置姿态与必要局部段；外包围盒不可替代内腔 | 内腔/入口/退让资料或局部witness缺失 |
| fit | 配合尺寸、轴线、间隙、深度及插入段（audit:129） | 接收目标同时要求同源grasp从源贯通至装配终点 | 保留精密原阈值与整个几何定义插入操作区间的机器人/物体扫掠；无需连接工作区全程搬运 | 配合/必要插入段没有证据；不能用无碰撞短段充数 |
| thread | 真实穿越关系、孔径、轴线、两侧空间（audit:130） | 固定源grasp全运输目标IK/RRT | 保留真实needle/ring几何及足以覆盖穿越的局部操作段，原碰撞和净间隙采样不变 | 穿越关系或所需局部通道未证实 |
| hang | 已预装支架、孔/钩匹配、支撑和释放空间（audit:131） | 固定源grasp运输至悬挂终点，可能再枚举动态release | 保留已安装绑定、真实挂接/支撑、释放/退出姿态及必要局部扫掠；悬挂短稳仍实测 | 必要挂接/释放空间/支撑证据未得 |
| joint | 机构类型/轴/目标区间/limit/解锁状态（audit:132–135） | 该check本身无必要全运输耦合 | 原具名关节和机制判据保留，不能只看hinge名称 | 绑定或机制证据缺失；确定越限/类型矛盾仍fail |
| key_poses | 每必要关键姿态有原碰撞约束的IK（audit:112,124–135） | `native_auto.py:205–207` 与local_path共用pose_groups；carried_target_group只有transport.path pass才pass，IK成功也可能被整段RRT拖成unknown | 将关键IK与路径状态分开；在正确的实际局部场景中记录姿态/关节/碰撞证据。独立IK不冒充连接路径 | 必要IK未找到，而非“某条全程路径没找到” |
| local_path | approach/retract/操作附近连续段（audit:113） | home→contact全RRT，加固定源grasp→目标全运输；和key_poses共享status | 明确每个required局部段的几何起终点/操作区间，原连续方向、非arm状态保护、碰撞阈值和自适应采样全部保留；段本身无证据仍unknown | 一个真正required局部段未证实；不因取消全程要求自动变pass |
| object_sweep | 携物在必要操作邻域的实际通过空间（draft:124,136; audit:124–131） | `native_auto.py:216–217` 直接用同源完整attached transport作为唯一证据 | 为同一必要局部段实测完整payload碰撞体积；carried段保持测得hand/object相对变换与真实接触，或对明确不随手刚性附着的物体用原rigid-body sweep；只换取证区间，不能忽略夹爪/负载或绕过scene碰撞 | 该必要局部物体扫掠缺失/被阻；不能由终点IK、空手通路或未走过的几何断言替代 |
| mechanism_sweep | 整个请求关节操作区间及所有后代几何扫掠（audit:132–135） | 当前直接check_joint_sweep，属于必要内容 | 完整保留原请求区间、真实机构碰撞体及采样；不能缩成一小段 | 必要机构扫掠未证实 |
| short_stability | 初始化/适用目标的原短时保持、支撑/漂移/速度等（audit:106–110,125,127） | `native_auto.py:219–228` 先要求stage.status pass，而该status已受全运输/动态release耦合；另release额外重复settle+稳定 | 在已验证共同目标构型执行正确持有/释放控制的原短稳；仍测所有适用实体/接触/速度/漂移。不要求先完成源→目标的真实释放动作才允许probe | 实际短稳不合格或缺失；稳定观测不可由静态IK替代 |
| push | 支撑、接触方向/部位/通道（audit:128） | 当前局部push有真实probe，但先要求home→接触全路径 | 保留真实接触几何与局部可达段；全workspace源接近可独立诊断 | 必要推触几何/通道未得 |
| push_process | 真实非抓取接触推动、受支持、无超限抬起（audit:128） | 当前`native_push.py:6–13`已是bounded local motion，不是完整终点策略，勿误删 | 保留原控制器真实接触、运动分辨率、支撑/抬起/不抓取及原短时协议；不强加完整推到目标 | 实际局部过程证据未得；几何合法不等于过程pass |
| shared_scene | 共同终态容纳、依赖DAG/共享状态相容、每阶段后续局部空间（audit:120,136） | `native_auto.py:232–233` 将geometry_complete绑定所有完整stage continuation及pose_groups | 直接绑定实际共同构型的物理/所有目标关系、状态与局部空间证据；不用同源运输/realized-release合成终态充当前置，也不能只填布尔true | 真正共同构型/阶段相容/所需局部空间证据缺失；所有单目标独立pass仍不足 |

## 恢复原范围的具体方案（待root实施；此处只读）

1. **分离静态共同构型与动作连通性。** `construct_native_target_scene` 继续在完整真实模型中寻找所有目标同时成立、物理无矛盾的构型，并保留必要的目标接触/短稳证据；不再因为端到端 continuation miss 让这个静态构型失效。`shared_scene` 的证据必须直接来自实际共同构型、依赖/状态区间和局部空间，不能简单把空 terminal_boxes 加 geometry_complete=True 当作通过。
2. **独立生成必需的局部 witness 计划。** 每个条件的source、目标关键姿态仍按原8×100确定性IK、原碰撞/精密间隙阈值测量；局部approach/retract和物体扫掠必须覆盖来源功能几何定义的整个必要操作区间。例如孔口要覆盖真实穿越，门板要覆盖原目标角度区间；不得用任意很短的无碰撞小段充数。保持同一局部段内抓持/物体/机器人状态一致，但不要求源抓取必须跨整个工作区一路连接至目标，也不把不同局部配置伪称为一条已经执行的轨迹。
3. **保留短稳和过程。** 实际构造目标状态后以正确开指/持有语义执行原短时物理检查，保留全部实体碰撞、漂移、速度及支撑标准。终态released/支持空间可直接实测，不要求先完成一次从源开始的真实动态释放。F05仍保留真实非抓取接触、受支撑、不抬起和局部运动probe；`native_push.py:6–13` 已明确不是完整到目标区域策略，不能退为几何标记。机构扫掠同样完整保留。
4. **将全程求解保留为诊断可选项。** 原home到contact、同源整段attached运输、多开指动态释放和全stage realization搜索可继续产额外私有诊断，但不作为原计划必要项的通用pass前置。没有某个真正required局部witness，仍是unknown；明确局部碰撞/几何矛盾仍按原规则判定。
5. **版本化重新测量。** 不回写旧report，不把既有unknown直接改pass；新collector/profile/证据schema明确写“初步必要条件/局部证据”，旧完整轨迹搜索结果仍保留。重新跑同一26-case/seed公共流程和正负例，再按实际required结果汇总。

## 必须先补的范围回归

- 真实几何/关键姿态/必要局部段/共同终态均成立，而某个指定源grasp的全程附着路线未找到：局部必检可独立通过，全程演示仍单独unknown，不能串改其结果。
- 缺一个必需局部段/物体扫掠/真实接触/短稳证据：整体仍unknown，不能仅靠静态目标或IK通过。
- 两目标互相占位/共享关节冲突、真实局部通道被堵、释放终态掉落：原负例继续检出；保持全部实体/候选、全部物理阈值和必要采样分辨率。
- Mix前置状态矛盾或后续局部空间不存在：仍不能pass；但不要求把整个Mix执行成功。

## 运行状态

旧F08-source1002 PID259722与F04-composition1002 PID268236的完整Connect/source overlay诊断继续保留运行，最后读取53m42s/49m06s均100%CPU、无result/error。它们没有frame-forward优化，尚不能提供完整seed加速结论。
