# Benchmark 逐任务映射与去重依据

**v0.5；2026-11-10；分类来源保持，同步当前同批 family 不重复。** 本文件是 [family 审核稿](</Users/josephying/.codex/.chatgpt-projects/g-p-6ad4d54b1d948191ade3852c381302f7/docs/superpowers/plans/2026-11-10-task-proposer-generator/task-family-review.md>) 的来源附表。当前 12 个基础类＋Mix；F11a 旋钮与 F11b 拨杆独立覆盖。同类多目标保持；跨类完整任务归 Mix，从第一阶段按当前缺口成为候选。每批 3 个不同 family 的任务，按最新 D48，Mix 当前最多 1 个；旧 D35 放宽许可不绕过此约束。成功率公式和成员按 D36/D44，阶段衔接继续 Q07。Mix AC 入库只覆盖 Mix；生成应更参照原 benchmark 完整任务。C01–C10 是来源结构索引，不各自形成 family。擦拭适配继续暂缓，来源映射数据本轮未改。

“同结构来源合并”不代表配置、演示数据或成功阈值逐字相同；只有来源别名去重，真正改变目标集合、关系图或判据的版本必须保留。本表是源码语义盘点，未运行环境。

## A. robosuite / robomimic 的来源归并

| robosuite 环境及变体 | robomimic 对应标准仿真任务 | 本稿归属 | 去重与差异 |
|---|---|---|---|
| Lift | Lift | F01 | 同底层抬升任务；PH/MH/MG 不是不同操作 |
| Stack | 无 | F04 | 与 MimicGen Stack 归并来源；不与 StackThree 合并完整任务 |
| PickPlace | 无 | F03 | 四物体分箱；与 MimicGen PickPlace_D0 同结构，初始化配置不同 |
| PickPlaceCan | Can | F03 | 同底层 Can 入箱任务；不与完整四物体 PickPlace 合并目标集合 |
| PickPlaceMilk / Bread / Cereal | 无 | F03 | 保留对象变体 |
| PickPlaceSingle | 无 | F03 | reset 随机选单物体；是否可作为同 task 的 seed 变化尚待 Q03，不能直接沿用 |
| NutAssembly | 无 | F06 | 双螺母分别套柱；与 MimicGen NutAssembly_D0 归并结构 |
| NutAssemblySquare | Square | F06 | 与 MimicGen Square_D0/D1/D2 同底层结构；保留柱位置、方向、初始分布等差异 |
| NutAssemblyRound / Single | 无 | F06 | 圆螺母或随机单螺母；与双螺母目标不同，保留变体 |
| ToolHang | Tool Hang | Mix · C03 | 两来源合并；原完整任务同时要求装架和悬挂 |
| Door（use_latch=True，默认） | 无 | Mix · C10 | 有锁扣开门：按偏置杆状把手机制归 F11b，再接 F10 铰接开门 |
| Door（use_latch=False） | 无 | F10 | 原环境支持的无锁配置变体，不伪称默认任务 |
| Wipe | 无 | 当前暂不纳入 | 用户暂不考虑夹爪持工具适配；原生专用 WipingGripper 也不在当前末端范围内 |
| TwoArmLift / TwoArmHandover / TwoArmPegInHole / TwoArmTransport | Transport 对应双臂运输 | 不纳入任务范围 | 双臂；不因只借用其中一个物品就称原任务可单臂执行 |

证据：[单臂/双臂任务说明](https://github.com/ARISE-Initiative/robosuite/blob/5ce6643f3092639d08f7b0f90ed1c6a84f50552c/docs/modules/environments.md)、[PickPlace 子类](https://github.com/ARISE-Initiative/robosuite/blob/5ce6643f3092639d08f7b0f90ed1c6a84f50552c/robosuite/environments/manipulation/pick_place.py)、[NutAssembly 子类](https://github.com/ARISE-Initiative/robosuite/blob/5ce6643f3092639d08f7b0f90ed1c6a84f50552c/robosuite/environments/manipulation/nut_assembly.py)、[ToolHang](https://github.com/ARISE-Initiative/robosuite/blob/5ce6643f3092639d08f7b0f90ed1c6a84f50552c/robosuite/environments/manipulation/tool_hang.py)、[Door](https://github.com/ARISE-Initiative/robosuite/blob/5ce6643f3092639d08f7b0f90ed1c6a84f50552c/robosuite/environments/manipulation/door.py)、[锁扣模型](https://github.com/ARISE-Initiative/robosuite/blob/5ce6643f3092639d08f7b0f90ed1c6a84f50552c/robosuite/models/assets/objects/door_lock.xml)、[Wipe](https://github.com/ARISE-Initiative/robosuite/blob/5ce6643f3092639d08f7b0f90ed1c6a84f50552c/robosuite/environments/manipulation/wipe.py)、[robomimic 标准数据说明](https://github.com/ARISE-Initiative/robomimic/blob/d309eaecc18acf4152a830a895a6984b8ac71b05/docs/datasets/robomimic_v0.1.md)。

robomimic 的其他外部数据平台接入、现实任务数据，不在本次“标准仿真单臂 Panda”范围内；若同一 MimicGen 数据从 robomimic 下载或加载，不再创建第二份任务身份。

## B. MimicGen 全部 12 个 robosuite 模板

下表覆盖官方发布注册表的 12 个 source 模板；D/O 等后缀作为变体记录。机器人迁移结果只保留 Panda 范围，Sawyer / IIWA / UR5e 不新增本项目任务。

| 模板 | 本次查到的主要变体 | 本稿归属 | 与其他来源的关系 / 必须保留的差异 |
|---|---|---|---|
| Stack | D0、D1 | F04 | 继承 robosuite Stack；合并底层结构来源 |
| StackThree | D0、D1 | F04 | 三物体结构，与 Stack 同族但非重复完整任务 |
| Square | D0、D1、D2 | F06 | 继承 NutAssemblySquare；与 robomimic Square 归并来源 |
| NutAssembly | D0 | F06 | 继承 robosuite 双螺母任务；不删成单 Square |
| PickPlace | D0 | F03 | 继承四物体 PickPlace，初始旋转范围收窄；不同于单 Can |
| Threading | D0、D1、D2 | F07 | 新的刚性 needle–ring 结构；不与 Isaac Gym 螺栓旋拧混淆 |
| ThreePieceAssembly | D0、D1、D2 | F06 | 两次有依赖的配合装配，保留不同完整模板 |
| Coffee | D0、D1、D2 | Mix · C05 | 盖初始打开；胶囊就位且盖关闭才成功 |
| CoffeePreparation | D0、D1 | Mix · C06 | 杯子就位、抽屉取胶囊、机器盖开合、胶囊就位；与 Coffee 不是重复完整任务 |
| HammerCleanup | D0、D1 | Mix · C01 | 来自 task-zoo HammerPlace；D1 修改成功判据，不仅扩大位置范围 |
| MugCleanup | D0、D1、O1、O2 | Mix · C01 | 与 HammerCleanup 有相近开合/收纳结构，但有直立要求和不同对象；不是同一任务 |
| Kitchen | D0、D1 | Mix · C07 | 来自 task-zoo Kitchen；开关组件为 F11b 拨杆，另含摆放/食材收纳与“曾在开炉上加热位置”的事件标记；非 D4RL Kitchen |

证据：[12 模板注册](https://github.com/NVlabs/mimicgen/blob/c0fbff22ba40060f05a917a80817f3f5c20731e7/mimicgen/__init__.py)、[数据与变体说明](https://github.com/NVlabs/mimicgen/blob/c0fbff22ba40060f05a917a80817f3f5c20731e7/docs/datasets/mimicgen_corl_2023.md)、[阶段配置](https://github.com/NVlabs/mimicgen/blob/c0fbff22ba40060f05a917a80817f3f5c20731e7/mimicgen/configs/robosuite.py)、[Stack 继承](https://github.com/NVlabs/mimicgen/blob/c0fbff22ba40060f05a917a80817f3f5c20731e7/mimicgen/envs/robosuite/stack.py)、[Square / NutAssembly 继承](https://github.com/NVlabs/mimicgen/blob/c0fbff22ba40060f05a917a80817f3f5c20731e7/mimicgen/envs/robosuite/nut_assembly.py)、[PickPlace 继承](https://github.com/NVlabs/mimicgen/blob/c0fbff22ba40060f05a917a80817f3f5c20731e7/mimicgen/envs/robosuite/pick_place.py)、[Hammer 判据差异](https://github.com/NVlabs/mimicgen/blob/c0fbff22ba40060f05a917a80817f3f5c20731e7/mimicgen/envs/robosuite/hammer_cleanup.py)。

MimicGen Kitchen 开关归 F11b 的模型依据见 [task-zoo 开关关节与几何](https://github.com/ARISE-Initiative/robosuite-task-zoo/blob/74eab7f88214c21ca1ae8617c2b2f8d19718a9ed/robosuite_task_zoo/models/kitchen/button.xml)；名称 button 不直接等同于直线按钮。

官网另外演示的移动厨房、Isaac Gym Factory 装配和现实任务不纳入；这些任务虽然也出现在 MimicGen 项目中，但不属于用户选定的 robosuite / 固定 Panda 子集。参见 [官方任务展示](https://mimicgen.github.io/)。

## C. Franka / D4RL Kitchen

| task element | 本稿归属 | 核心及区别 |
|---|---|---|
| bottom burner | F11a | 炉灶旋钮状态；与 top burner 是对象/位置变体 |
| top burner | F11a | 另一炉灶旋钮状态 |
| light switch | F11b | 灯拨杆状态；与旋钮类分开，需自己归属任务的 AC 最终入库才能覆盖 |
| slide cabinet | F09 | 沿轨道移动柜门 |
| hinge cabinet | F10 | 铰链柜门开合；不能因“cabinet”字样与 slide cabinet 合并机制 |
| microwave | F10 | 微波炉门关节目标；没有自动附加放入食物 |
| kettle | F02 | 水壶目标位姿；不是倒水、烧水或开火任务 |

这里的 elements 为完整多目标环境提供组成结构，不能把每个 element 都声称为已经单独注册发布的标准环境。

| 注册环境 | 本次源码实际 TASK_ELEMENTS | 去重结论 |
|---|---|---|
| kitchen-complete-v0 | microwave、kettle、light switch、slide cabinet | 与 partial 共享完整任务目标；保留数据来源 |
| kitchen-partial-v0 | microwave、kettle、light switch、slide cabinet | 数据来源变化不新增任务 family |
| kitchen-mixed-v0 | microwave、kettle、bottom burner、light switch | 本次 commit 指向另一目标类，不能只作为 complete 的数据别名删掉 |

完整任务均归 Mix，保留 C08 来源索引。原实现会将达到过目标的 element 从待完成集合移除，不能默认理解为要求所有最终状态同时保持；新任务若要改变为同时成立，需要明确记录语义变化。证据：[Kitchen elements、目标与完成记录](https://github.com/Farama-Foundation/D4RL/blob/89141a689b0353b0dac3da5cba60da4b1b16254d/d4rl/kitchen/kitchen_envs.py)、[三个环境的注册](https://github.com/Farama-Foundation/D4RL/blob/89141a689b0353b0dac3da5cba60da4b1b16254d/d4rl/kitchen/__init__.py)、[控制件模型](https://github.com/Farama-Foundation/D4RL/blob/89141a689b0353b0dac3da5cba60da4b1b16254d/d4rl/kitchen/adept_models/kitchen/assets/oven_chain.xml)。

## D. 原版 LIBERO-PRO：130 条基础/补充 BDDL 逐项映射

来源快照：eafdb809426b13153aa1e4c42d6601844217dfec。40 条来自 PRO 使用的四套基础任务；90 条来自同仓继承的 libero_90，作为补充参考，不称作 PRO 新评测套件，也不自动批准用于训练。逐条读取了 BDDL 的 init/goal；文件名是来源标识，行序不是官方数值 task ID。

**本稿映射统计：117 条单类、13 条 Mix 来源记录。** 这些是来源条目数，不是跨 benchmark 去重后的完整任务总数，也不是 family 数量。PRO 扰动文件和原题共享基础名称时，仍须按有效目标重新分类；下表不冒充已经枚举所有扰动 seed。


### libero_spatial（10 条）

分布：F02 10。

| 来源任务（点击查看固定 commit 的 BDDL） | 建议归属 | 初始条件 / 判据说明 |
|---|---|---|
| [pick_up_the_black_bowl_between_the_plate_and_the_ramekin_and_place_it_on_the_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_spatial/pick_up_the_black_bowl_between_the_plate_and_the_ramekin_and_place_it_on_the_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [pick_up_the_black_bowl_from_table_center_and_place_it_on_the_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_spatial/pick_up_the_black_bowl_from_table_center_and_place_it_on_the_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [pick_up_the_black_bowl_in_the_top_drawer_of_the_wooden_cabinet_and_place_it_on_the_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_spatial/pick_up_the_black_bowl_in_the_top_drawer_of_the_wooden_cabinet_and_place_it_on_the_plate.bddl) | F02 支撑面/区域放置 | 取出源抽屉初始已打开；最终目标为盘面。 |
| [pick_up_the_black_bowl_next_to_the_cookie_box_and_place_it_on_the_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_spatial/pick_up_the_black_bowl_next_to_the_cookie_box_and_place_it_on_the_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [pick_up_the_black_bowl_next_to_the_plate_and_place_it_on_the_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_spatial/pick_up_the_black_bowl_next_to_the_plate_and_place_it_on_the_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [pick_up_the_black_bowl_next_to_the_ramekin_and_place_it_on_the_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_spatial/pick_up_the_black_bowl_next_to_the_ramekin_and_place_it_on_the_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [pick_up_the_black_bowl_on_the_cookie_box_and_place_it_on_the_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_spatial/pick_up_the_black_bowl_on_the_cookie_box_and_place_it_on_the_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [pick_up_the_black_bowl_on_the_ramekin_and_place_it_on_the_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_spatial/pick_up_the_black_bowl_on_the_ramekin_and_place_it_on_the_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [pick_up_the_black_bowl_on_the_stove_and_place_it_on_the_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_spatial/pick_up_the_black_bowl_on_the_stove_and_place_it_on_the_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [pick_up_the_black_bowl_on_the_wooden_cabinet_and_place_it_on_the_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_spatial/pick_up_the_black_bowl_on_the_wooden_cabinet_and_place_it_on_the_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |

### libero_object（10 条）

分布：F03 10。

| 来源任务（点击查看固定 commit 的 BDDL） | 建议归属 | 初始条件 / 判据说明 |
|---|---|---|
| [pick_up_the_alphabet_soup_and_place_it_in_the_basket](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_object/pick_up_the_alphabet_soup_and_place_it_in_the_basket.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [pick_up_the_bbq_sauce_and_place_it_in_the_basket](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_object/pick_up_the_bbq_sauce_and_place_it_in_the_basket.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [pick_up_the_butter_and_place_it_in_the_basket](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_object/pick_up_the_butter_and_place_it_in_the_basket.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [pick_up_the_chocolate_pudding_and_place_it_in_the_basket](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_object/pick_up_the_chocolate_pudding_and_place_it_in_the_basket.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [pick_up_the_cream_cheese_and_place_it_in_the_basket](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_object/pick_up_the_cream_cheese_and_place_it_in_the_basket.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [pick_up_the_ketchup_and_place_it_in_the_basket](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_object/pick_up_the_ketchup_and_place_it_in_the_basket.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [pick_up_the_milk_and_place_it_in_the_basket](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_object/pick_up_the_milk_and_place_it_in_the_basket.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [pick_up_the_orange_juice_and_place_it_in_the_basket](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_object/pick_up_the_orange_juice_and_place_it_in_the_basket.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [pick_up_the_salad_dressing_and_place_it_in_the_basket](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_object/pick_up_the_salad_dressing_and_place_it_in_the_basket.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [pick_up_the_tomato_sauce_and_place_it_in_the_basket](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_object/pick_up_the_tomato_sauce_and_place_it_in_the_basket.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |

### libero_goal（10 条）

分布：C01 1；F02 5；F03 1；F05 1；F09 1；F11a 1。

| 来源任务（点击查看固定 commit 的 BDDL） | 建议归属 | 初始条件 / 判据说明 |
|---|---|---|
| [open_the_middle_drawer_of_the_cabinet](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_goal/open_the_middle_drawer_of_the_cabinet.bddl) | F09 直线关节开合 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [open_the_top_drawer_and_put_the_bowl_inside](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_goal/open_the_top_drawer_and_put_the_bowl_inside.bddl) | Mix · C01 抽屉开合＋整理 | 抽屉开合 F09 ＋物体放置 F02/F03。 |
| [push_the_plate_to_the_front_of_the_stove](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_goal/push_the_plate_to_the_front_of_the_stove.bddl) | F05 平面推移 | 按任务意图归类；原 BDDL 只判终点，未限制抬起搬运。 |
| [put_the_bowl_on_the_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_goal/put_the_bowl_on_the_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [put_the_bowl_on_the_stove](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_goal/put_the_bowl_on_the_stove.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [put_the_bowl_on_top_of_the_cabinet](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_goal/put_the_bowl_on_top_of_the_cabinet.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [put_the_cream_cheese_in_the_bowl](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_goal/put_the_cream_cheese_in_the_bowl.bddl) | F03 开放容器收纳 | 按容器语义归类；原 BDDL 使用 On，生成时需明确容纳判据。 |
| [put_the_wine_bottle_on_the_rack](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_goal/put_the_wine_bottle_on_the_rack.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [put_the_wine_bottle_on_top_of_the_cabinet](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_goal/put_the_wine_bottle_on_top_of_the_cabinet.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [turn_on_the_stove](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_goal/turn_on_the_stove.bddl) | F11a 旋钮类 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |

### libero_10（10 条）

分布：C01 1；C02 1；C04 1；F02 3；F03 4。

| 来源任务（点击查看固定 commit 的 BDDL） | 建议归属 | 初始条件 / 判据说明 |
|---|---|---|
| [KITCHEN_SCENE3_turn_on_the_stove_and_put_the_moka_pot_on_it](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_10/KITCHEN_SCENE3_turn_on_the_stove_and_put_the_moka_pot_on_it.bddl) | Mix · C04 炉灶开关＋摆放 | 旋钮切换 F11a ＋表面放置 F02。 |
| [KITCHEN_SCENE4_put_the_black_bowl_in_the_bottom_drawer_of_the_cabinet_and_close_it](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_10/KITCHEN_SCENE4_put_the_black_bowl_in_the_bottom_drawer_of_the_cabinet_and_close_it.bddl) | Mix · C01 抽屉开合＋整理 | 抽屉开合 F09 ＋物体放置 F02/F03。 |
| [KITCHEN_SCENE6_put_the_yellow_and_white_mug_in_the_microwave_and_close_it](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_10/KITCHEN_SCENE6_put_the_yellow_and_white_mug_in_the_microwave_and_close_it.bddl) | Mix · C02 微波炉收纳＋关门 | 容器放置 F03 ＋铰接关闭 F10；初始微波炉已打开。 |
| [KITCHEN_SCENE8_put_both_moka_pots_on_the_stove](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_10/KITCHEN_SCENE8_put_both_moka_pots_on_the_stove.bddl) | F02 支撑面/区域放置 | 炉灶初始已打开；Turnon 是保持条件，不新增开火操作。 |
| [LIVING_ROOM_SCENE1_put_both_the_alphabet_soup_and_the_cream_cheese_box_in_the_basket](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_10/LIVING_ROOM_SCENE1_put_both_the_alphabet_soup_and_the_cream_cheese_box_in_the_basket.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE2_put_both_the_alphabet_soup_and_the_tomato_sauce_in_the_basket](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_10/LIVING_ROOM_SCENE2_put_both_the_alphabet_soup_and_the_tomato_sauce_in_the_basket.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE2_put_both_the_cream_cheese_box_and_the_butter_in_the_basket](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_10/LIVING_ROOM_SCENE2_put_both_the_cream_cheese_box_and_the_butter_in_the_basket.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE5_put_the_white_mug_on_the_left_plate_and_put_the_yellow_and_white_mug_on_the_right_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_10/LIVING_ROOM_SCENE5_put_the_white_mug_on_the_left_plate_and_put_the_yellow_and_white_mug_on_the_right_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE6_put_the_white_mug_on_the_plate_and_put_the_chocolate_pudding_to_the_right_of_the_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_10/LIVING_ROOM_SCENE6_put_the_white_mug_on_the_plate_and_put_the_chocolate_pudding_to_the_right_of_the_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [STUDY_SCENE1_pick_up_the_book_and_place_it_in_the_back_compartment_of_the_caddy](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_10/STUDY_SCENE1_pick_up_the_book_and_place_it_in_the_back_compartment_of_the_caddy.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |

### libero_90（90 条）

分布：C01 5；C04 2；C09 2；F02 35；F03 32；F04 2；F09 7；F10 2；F11a 3。

| 来源任务（点击查看固定 commit 的 BDDL） | 建议归属 | 初始条件 / 判据说明 |
|---|---|---|
| [KITCHEN_SCENE10_close_the_top_drawer_of_the_cabinet](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE10_close_the_top_drawer_of_the_cabinet.bddl) | F09 直线关节开合 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE10_close_the_top_drawer_of_the_cabinet_and_put_the_black_bowl_on_top_of_it](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE10_close_the_top_drawer_of_the_cabinet_and_put_the_black_bowl_on_top_of_it.bddl) | Mix · C01 抽屉开合＋整理 | 抽屉开合 F09 ＋物体放置 F02/F03。 |
| [KITCHEN_SCENE10_put_the_black_bowl_in_the_top_drawer_of_the_cabinet](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE10_put_the_black_bowl_in_the_top_drawer_of_the_cabinet.bddl) | F03 开放容器收纳 | BDDL 初始目标抽屉已打开；不可改成必须先开抽屉。 |
| [KITCHEN_SCENE10_put_the_butter_at_the_back_in_the_top_drawer_of_the_cabinet_and_close_it](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE10_put_the_butter_at_the_back_in_the_top_drawer_of_the_cabinet_and_close_it.bddl) | Mix · C01 抽屉开合＋整理 | 抽屉开合 F09 ＋物体放置 F02/F03。 |
| [KITCHEN_SCENE10_put_the_butter_at_the_front_in_the_top_drawer_of_the_cabinet_and_close_it](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE10_put_the_butter_at_the_front_in_the_top_drawer_of_the_cabinet_and_close_it.bddl) | Mix · C01 抽屉开合＋整理 | 抽屉开合 F09 ＋物体放置 F02/F03。 |
| [KITCHEN_SCENE10_put_the_chocolate_pudding_in_the_top_drawer_of_the_cabinet_and_close_it](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE10_put_the_chocolate_pudding_in_the_top_drawer_of_the_cabinet_and_close_it.bddl) | Mix · C01 抽屉开合＋整理 | 抽屉开合 F09 ＋物体放置 F02/F03。 |
| [KITCHEN_SCENE1_open_the_bottom_drawer_of_the_cabinet](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE1_open_the_bottom_drawer_of_the_cabinet.bddl) | F09 直线关节开合 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE1_open_the_top_drawer_of_the_cabinet](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE1_open_the_top_drawer_of_the_cabinet.bddl) | F09 直线关节开合 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE1_open_the_top_drawer_of_the_cabinet_and_put_the_bowl_in_it](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE1_open_the_top_drawer_of_the_cabinet_and_put_the_bowl_in_it.bddl) | Mix · C01 抽屉开合＋整理 | 抽屉开合 F09 ＋物体放置 F02/F03。 |
| [KITCHEN_SCENE1_put_the_black_bowl_on_the_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE1_put_the_black_bowl_on_the_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE1_put_the_black_bowl_on_top_of_the_cabinet](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE1_put_the_black_bowl_on_top_of_the_cabinet.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE2_open_the_top_drawer_of_the_cabinet](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE2_open_the_top_drawer_of_the_cabinet.bddl) | F09 直线关节开合 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE2_put_the_black_bowl_at_the_back_on_the_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE2_put_the_black_bowl_at_the_back_on_the_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE2_put_the_black_bowl_at_the_front_on_the_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE2_put_the_black_bowl_at_the_front_on_the_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE2_put_the_middle_black_bowl_on_the_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE2_put_the_middle_black_bowl_on_the_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE2_put_the_middle_black_bowl_on_top_of_the_cabinet](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE2_put_the_middle_black_bowl_on_top_of_the_cabinet.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE2_stack_the_black_bowl_at_the_front_on_the_black_bowl_in_the_middle](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE2_stack_the_black_bowl_at_the_front_on_the_black_bowl_in_the_middle.bddl) | F04 堆叠 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE2_stack_the_middle_black_bowl_on_the_back_black_bowl](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE2_stack_the_middle_black_bowl_on_the_back_black_bowl.bddl) | F04 堆叠 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE3_put_the_frying_pan_on_the_stove](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE3_put_the_frying_pan_on_the_stove.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE3_put_the_moka_pot_on_the_stove](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE3_put_the_moka_pot_on_the_stove.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE3_turn_on_the_stove](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE3_turn_on_the_stove.bddl) | F11a 旋钮类 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE3_turn_on_the_stove_and_put_the_frying_pan_on_it](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE3_turn_on_the_stove_and_put_the_frying_pan_on_it.bddl) | Mix · C04 炉灶开关＋摆放 | 旋钮切换 F11a ＋表面放置 F02。 |
| [KITCHEN_SCENE4_close_the_bottom_drawer_of_the_cabinet](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE4_close_the_bottom_drawer_of_the_cabinet.bddl) | F09 直线关节开合 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE4_close_the_bottom_drawer_of_the_cabinet_and_open_the_top_drawer](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE4_close_the_bottom_drawer_of_the_cabinet_and_open_the_top_drawer.bddl) | F09 直线关节开合 | 同类关节开合的多目标；不是跨 family。 |
| [KITCHEN_SCENE4_put_the_black_bowl_in_the_bottom_drawer_of_the_cabinet](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE4_put_the_black_bowl_in_the_bottom_drawer_of_the_cabinet.bddl) | F03 开放容器收纳 | BDDL 初始目标抽屉已打开；不可改成必须先开抽屉。 |
| [KITCHEN_SCENE4_put_the_black_bowl_on_top_of_the_cabinet](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE4_put_the_black_bowl_on_top_of_the_cabinet.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE4_put_the_wine_bottle_in_the_bottom_drawer_of_the_cabinet](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE4_put_the_wine_bottle_in_the_bottom_drawer_of_the_cabinet.bddl) | F03 开放容器收纳 | BDDL 初始目标抽屉已打开；不可改成必须先开抽屉。 |
| [KITCHEN_SCENE4_put_the_wine_bottle_on_the_wine_rack](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE4_put_the_wine_bottle_on_the_wine_rack.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE5_close_the_top_drawer_of_the_cabinet](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE5_close_the_top_drawer_of_the_cabinet.bddl) | F09 直线关节开合 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE5_put_the_black_bowl_in_the_top_drawer_of_the_cabinet](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE5_put_the_black_bowl_in_the_top_drawer_of_the_cabinet.bddl) | F03 开放容器收纳 | BDDL 初始目标抽屉已打开；不可改成必须先开抽屉。 |
| [KITCHEN_SCENE5_put_the_black_bowl_on_the_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE5_put_the_black_bowl_on_the_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE5_put_the_black_bowl_on_top_of_the_cabinet](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE5_put_the_black_bowl_on_top_of_the_cabinet.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE5_put_the_ketchup_in_the_top_drawer_of_the_cabinet](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE5_put_the_ketchup_in_the_top_drawer_of_the_cabinet.bddl) | F03 开放容器收纳 | BDDL 初始目标抽屉已打开；不可改成必须先开抽屉。 |
| [KITCHEN_SCENE6_close_the_microwave](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE6_close_the_microwave.bddl) | F10 铰接开合 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE6_put_the_yellow_and_white_mug_to_the_front_of_the_white_mug](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE6_put_the_yellow_and_white_mug_to_the_front_of_the_white_mug.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE7_open_the_microwave](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE7_open_the_microwave.bddl) | F10 铰接开合 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE7_put_the_white_bowl_on_the_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE7_put_the_white_bowl_on_the_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE7_put_the_white_bowl_to_the_right_of_the_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE7_put_the_white_bowl_to_the_right_of_the_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE8_put_the_right_moka_pot_on_the_stove](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE8_put_the_right_moka_pot_on_the_stove.bddl) | F02 支撑面/区域放置 | 炉灶初始已打开；Turnon 是保持条件，不新增开火操作。 |
| [KITCHEN_SCENE8_turn_off_the_stove](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE8_turn_off_the_stove.bddl) | F11a 旋钮类 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE9_put_the_frying_pan_on_the_cabinet_shelf](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE9_put_the_frying_pan_on_the_cabinet_shelf.bddl) | F02 支撑面/区域放置 | 按开放层板放置归类；部分原 BDDL 用 In 表示架内空间。 |
| [KITCHEN_SCENE9_put_the_frying_pan_on_top_of_the_cabinet](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE9_put_the_frying_pan_on_top_of_the_cabinet.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE9_put_the_frying_pan_under_the_cabinet_shelf](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE9_put_the_frying_pan_under_the_cabinet_shelf.bddl) | F02 支撑面/区域放置 | 按开放层板放置归类；部分原 BDDL 用 In 表示架内空间。 |
| [KITCHEN_SCENE9_put_the_white_bowl_on_top_of_the_cabinet](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE9_put_the_white_bowl_on_top_of_the_cabinet.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE9_turn_on_the_stove](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE9_turn_on_the_stove.bddl) | F11a 旋钮类 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [KITCHEN_SCENE9_turn_on_the_stove_and_put_the_frying_pan_on_it](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/KITCHEN_SCENE9_turn_on_the_stove_and_put_the_frying_pan_on_it.bddl) | Mix · C04 炉灶开关＋摆放 | 旋钮切换 F11a ＋表面放置 F02。 |
| [LIVING_ROOM_SCENE1_pick_up_the_alphabet_soup_and_put_it_in_the_basket](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE1_pick_up_the_alphabet_soup_and_put_it_in_the_basket.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE1_pick_up_the_cream_cheese_box_and_put_it_in_the_basket](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE1_pick_up_the_cream_cheese_box_and_put_it_in_the_basket.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE1_pick_up_the_ketchup_and_put_it_in_the_basket](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE1_pick_up_the_ketchup_and_put_it_in_the_basket.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE1_pick_up_the_tomato_sauce_and_put_it_in_the_basket](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE1_pick_up_the_tomato_sauce_and_put_it_in_the_basket.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE2_pick_up_the_alphabet_soup_and_put_it_in_the_basket](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE2_pick_up_the_alphabet_soup_and_put_it_in_the_basket.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE2_pick_up_the_butter_and_put_it_in_the_basket](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE2_pick_up_the_butter_and_put_it_in_the_basket.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE2_pick_up_the_milk_and_put_it_in_the_basket](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE2_pick_up_the_milk_and_put_it_in_the_basket.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE2_pick_up_the_orange_juice_and_put_it_in_the_basket](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE2_pick_up_the_orange_juice_and_put_it_in_the_basket.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE2_pick_up_the_tomato_sauce_and_put_it_in_the_basket](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE2_pick_up_the_tomato_sauce_and_put_it_in_the_basket.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE3_pick_up_the_alphabet_soup_and_put_it_in_the_tray](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE3_pick_up_the_alphabet_soup_and_put_it_in_the_tray.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE3_pick_up_the_butter_and_put_it_in_the_tray](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE3_pick_up_the_butter_and_put_it_in_the_tray.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE3_pick_up_the_cream_cheese_and_put_it_in_the_tray](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE3_pick_up_the_cream_cheese_and_put_it_in_the_tray.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE3_pick_up_the_ketchup_and_put_it_in_the_tray](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE3_pick_up_the_ketchup_and_put_it_in_the_tray.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE3_pick_up_the_tomato_sauce_and_put_it_in_the_tray](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE3_pick_up_the_tomato_sauce_and_put_it_in_the_tray.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE4_pick_up_the_black_bowl_on_the_left_and_put_it_in_the_tray](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE4_pick_up_the_black_bowl_on_the_left_and_put_it_in_the_tray.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE4_pick_up_the_chocolate_pudding_and_put_it_in_the_tray](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE4_pick_up_the_chocolate_pudding_and_put_it_in_the_tray.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE4_pick_up_the_salad_dressing_and_put_it_in_the_tray](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE4_pick_up_the_salad_dressing_and_put_it_in_the_tray.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE4_stack_the_left_bowl_on_the_right_bowl_and_place_them_in_the_tray](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE4_stack_the_left_bowl_on_the_right_bowl_and_place_them_in_the_tray.bddl) | Mix · C09 堆叠＋入托盘 | 堆叠 F04 ＋容器放置 F03；原目标并未强制执行先堆后搬的顺序。 |
| [LIVING_ROOM_SCENE4_stack_the_right_bowl_on_the_left_bowl_and_place_them_in_the_tray](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE4_stack_the_right_bowl_on_the_left_bowl_and_place_them_in_the_tray.bddl) | Mix · C09 堆叠＋入托盘 | 堆叠 F04 ＋容器放置 F03；原目标并未强制执行先堆后搬的顺序。 |
| [LIVING_ROOM_SCENE5_put_the_red_mug_on_the_left_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE5_put_the_red_mug_on_the_left_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE5_put_the_red_mug_on_the_right_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE5_put_the_red_mug_on_the_right_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE5_put_the_white_mug_on_the_left_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE5_put_the_white_mug_on_the_left_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE5_put_the_yellow_and_white_mug_on_the_right_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE5_put_the_yellow_and_white_mug_on_the_right_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE6_put_the_chocolate_pudding_to_the_left_of_the_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE6_put_the_chocolate_pudding_to_the_left_of_the_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE6_put_the_chocolate_pudding_to_the_right_of_the_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE6_put_the_chocolate_pudding_to_the_right_of_the_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE6_put_the_red_mug_on_the_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE6_put_the_red_mug_on_the_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [LIVING_ROOM_SCENE6_put_the_white_mug_on_the_plate](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/LIVING_ROOM_SCENE6_put_the_white_mug_on_the_plate.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [STUDY_SCENE1_pick_up_the_book_and_place_it_in_the_front_compartment_of_the_caddy](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/STUDY_SCENE1_pick_up_the_book_and_place_it_in_the_front_compartment_of_the_caddy.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [STUDY_SCENE1_pick_up_the_book_and_place_it_in_the_left_compartment_of_the_caddy](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/STUDY_SCENE1_pick_up_the_book_and_place_it_in_the_left_compartment_of_the_caddy.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [STUDY_SCENE1_pick_up_the_book_and_place_it_in_the_right_compartment_of_the_caddy](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/STUDY_SCENE1_pick_up_the_book_and_place_it_in_the_right_compartment_of_the_caddy.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [STUDY_SCENE1_pick_up_the_yellow_and_white_mug_and_place_it_to_the_right_of_the_caddy](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/STUDY_SCENE1_pick_up_the_yellow_and_white_mug_and_place_it_to_the_right_of_the_caddy.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [STUDY_SCENE2_pick_up_the_book_and_place_it_in_the_back_compartment_of_the_caddy](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/STUDY_SCENE2_pick_up_the_book_and_place_it_in_the_back_compartment_of_the_caddy.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [STUDY_SCENE2_pick_up_the_book_and_place_it_in_the_front_compartment_of_the_caddy](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/STUDY_SCENE2_pick_up_the_book_and_place_it_in_the_front_compartment_of_the_caddy.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [STUDY_SCENE2_pick_up_the_book_and_place_it_in_the_left_compartment_of_the_caddy](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/STUDY_SCENE2_pick_up_the_book_and_place_it_in_the_left_compartment_of_the_caddy.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [STUDY_SCENE2_pick_up_the_book_and_place_it_in_the_right_compartment_of_the_caddy](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/STUDY_SCENE2_pick_up_the_book_and_place_it_in_the_right_compartment_of_the_caddy.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [STUDY_SCENE3_pick_up_the_book_and_place_it_in_the_front_compartment_of_the_caddy](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/STUDY_SCENE3_pick_up_the_book_and_place_it_in_the_front_compartment_of_the_caddy.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [STUDY_SCENE3_pick_up_the_book_and_place_it_in_the_left_compartment_of_the_caddy](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/STUDY_SCENE3_pick_up_the_book_and_place_it_in_the_left_compartment_of_the_caddy.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [STUDY_SCENE3_pick_up_the_book_and_place_it_in_the_right_compartment_of_the_caddy](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/STUDY_SCENE3_pick_up_the_book_and_place_it_in_the_right_compartment_of_the_caddy.bddl) | F03 开放容器收纳 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [STUDY_SCENE3_pick_up_the_red_mug_and_place_it_to_the_right_of_the_caddy](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/STUDY_SCENE3_pick_up_the_red_mug_and_place_it_to_the_right_of_the_caddy.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [STUDY_SCENE3_pick_up_the_white_mug_and_place_it_to_the_right_of_the_caddy](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/STUDY_SCENE3_pick_up_the_white_mug_and_place_it_to_the_right_of_the_caddy.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [STUDY_SCENE4_pick_up_the_book_in_the_middle_and_place_it_on_the_cabinet_shelf](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/STUDY_SCENE4_pick_up_the_book_in_the_middle_and_place_it_on_the_cabinet_shelf.bddl) | F02 支撑面/区域放置 | 按开放层板放置归类；部分原 BDDL 用 In 表示架内空间。 |
| [STUDY_SCENE4_pick_up_the_book_on_the_left_and_place_it_on_top_of_the_shelf](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/STUDY_SCENE4_pick_up_the_book_on_the_left_and_place_it_on_top_of_the_shelf.bddl) | F02 支撑面/区域放置 | 按 init、goal 与任务意图归类；实际物理运行尚未验证。 |
| [STUDY_SCENE4_pick_up_the_book_on_the_right_and_place_it_on_the_cabinet_shelf](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/STUDY_SCENE4_pick_up_the_book_on_the_right_and_place_it_on_the_cabinet_shelf.bddl) | F02 支撑面/区域放置 | 按开放层板放置归类；部分原 BDDL 用 In 表示架内空间。 |
| [STUDY_SCENE4_pick_up_the_book_on_the_right_and_place_it_under_the_cabinet_shelf](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_90/STUDY_SCENE4_pick_up_the_book_on_the_right_and_place_it_under_the_cabinet_shelf.bddl) | F02 支撑面/区域放置 | 按开放层板放置归类；部分原 BDDL 用 In 表示架内空间。 |

## E. PRO 扰动不等于新的操作 family

以 [原版 PRO 的 task 扰动 YAML](https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero_ood/ood_task.yaml) 为例：

| 原参考 | 扰动效果 | 本稿处理 |
|---|---|---|
| open middle drawer | 改为开 bottom / top drawer | 保持 F09，变更具体关节目标 |
| black bowl → plate | 改选另一个位置的 bowl | 在有效场景中保持 F02；对象存在性和可达性另验 |
| wine bottle → cabinet top | 改为 wine bottle → bowl | 按本稿边界从 F02 改为 F03，不能继承旧 family 标签 |
| open drawer and put bowl | 换目标抽屉或收纳物 | 仍归 Mix，保留开合与收纳结构；不能因为对象替换而降成单类 |
| turn on stove | 改为 turn off stove | family 仍为 F11a，但要检查新初始状态是否已经满足终点，不能生成无操作任务 |

对象、位置、语言、环境扰动可作为变化维度参考；若实际目标物缺失、语言和目标不一致、初始即完成、或场景变化导致必须新增其他核心操作，应拒绝作为原单类 family 的有效新任务；若该组合是有意声明且有依据的完整任务，则可作为 Mix 候选。这里只说明语义要求，不声称本轮已验证全部扰动文件。

## F. 核查方法与下一步

1. 用官方仓库的具体 commit 固定来源；读取环境继承、reset、成功判定及阶段配置，避免只凭任务名字归类。
2. 对 LIBERO 130 条逐一读取 BDDL init/goal，并保留上表的直接来源链接；此次仅更新语义归属，没有重新运行这些环境。
3. 已同步同类多目标、F11a 旋钮/F11b 拨杆独立分类与覆盖、Mix 的入场/独立覆盖/条件上限、暂缓擦拭及 benchmark 结构依据要求。其余细则继续区分用户决定与助手建议；例如 F05 的推移过程约束是建议补齐内容，不是声称原 BDDL 已实现。
4. 来源配置和资产运行适配继续由实施计划 R01/R02/R04/R05 跟进。未在本轮下载/重放完整演示数据、初始化 HDF5 或批量生成环境。

