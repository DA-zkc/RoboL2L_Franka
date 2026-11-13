# Task family 分类审核稿

> 2026-11-11边界补充：基础类同类多目标与背景物体仍允许，没有统一单目标上限；Mix经用户D67明确允许来源支持的步骤组合/增减，不要求照搬单个来源的全部阶段。当前代码额外限制见family-boundary-audit.md；本表是分类边界，不是当前实现能力保证。

**状态：v0.9，2026-11-10；保持分类，按最新规则同批 family 不重复。** 当前分类为 12 个基础操作 family ＋ Mix，共 13 类；F11a 旋钮与 F11b 拨杆独立覆盖。同类多目标和既有类别拆分保持。每批 3 个不同 family 的任务，所以 Mix 当前最多 1 个，历史 D35 放宽不能绕过最新 D48。Mix 从第一阶段即可按缺口入选，其 AC 最终入库只覆盖 Mix；组合生成更参照原 benchmark 完整任务。擦拭持工具适配继续暂缓，AC/Player/现有 loop 全部保持。

本稿落实的边界为：**单一操作 family 不得引入其他 family 的核心操作；跨类组合统一进入用户新增的 Mix family。** Mix 以原 benchmark 完整任务的操作结构和完成方式为重要依据，结合可用资产生成新变体；收回上一稿过于开放的组合描述。MuJoCo、固定底座 Panda、可用资产与物理/Oracle 验证等要求继续适用。Mix 只覆盖自身、从第一阶段按缺口成为候选均已确认；具体结构保持与允许变化在原任务对照中细化。

配套文件：[逐任务来源与去重映射](</Users/josephying/.codex/.chatgpt-projects/g-p-6ad4d54b1d948191ade3852c381302f7/docs/superpowers/plans/2026-11-10-task-proposer-generator/benchmark-task-mapping.md>)；[持续维护的实施计划](</Users/josephying/.codex/.chatgpt-projects/g-p-6ad4d54b1d948191ade3852c381302f7/docs/superpowers/plans/2026-11-10-task-proposer-generator/implement plan.md>)。本次只整理分类、来源和边界，未修改 Player、AC、V 或生成器。

## 1. 怎样参考 benchmark 原分类

| 来源 | 原有划分 | 本项目采用的方式 |
|---|---|---|
| 原版 LIBERO-PRO | 继承 Spatial、Object、Goal、Long（代码名 libero_10）任务套件；另有对象、位置、语言、任务、环境扰动设置 | 套件与扰动保留为来源/变化标签；根据有效目标、初始状态及必要交互重新归入操作 family。不能把 Spatial 或 Long 直接当成操作类别。[任务表][LP-map]、[扰动配置][LP-task] |
| robosuite | Lift、Stack、PickPlace、NutAssembly、Door、Wipe、ToolHang 等环境类；区分单臂与双臂 | 环境类是主要分类依据，但检查内部是否含多个核心操作、是否要求专用末端。[官方任务说明][RS-tasks]、[ToolHang][RS-hang] |
| robomimic 仿真任务集 | Lift、Can、Square、Transport、Tool Hang；另按 PH/MH/MG 等演示来源划分 | 纳入其中四个单臂任务 Lift、Can、Square、Tool Hang；Transport 为双臂，不纳入。PH/MH/MG 是数据来源，不是新的任务或 family。[数据说明][RM] |
| MimicGen 的 robosuite 子集 | 12 个任务模板；D0/D1/D2 初始化分布，O1/O2 对象变化，另有机器人迁移数据 | 保留任务模板和真正的结构差异；同任务的分布/对象/数据来源变体不扩充 family 数量。仅取 Panda；不扩入移动底盘、真实机器人或 Isaac Gym 装配任务。[发布注册表][MG-reg]、[数据说明][MG-data] |
| Franka / D4RL Kitchen | 7 个具名 task elements，以及包含多个 elements 的完整任务；complete/partial/mixed 数据集 | 按关节和物体交互把 elements 映射到 family；完整多设备任务单列，不能整体叫“开合类”。[elements 与目标][D4RL-env]、[环境注册][D4RL-reg] |

**实际核查范围：** 读取原版 LIBERO-PRO 仓库内四套基础任务的 40 个 BDDL，以及同仓继承的 libero_90 的 90 个 BDDL，核对 init/goal；读取其任务扰动规则；核查 robosuite 单臂环境、robomimic 单臂数据来源、MimicGen 12 个模板及 Kitchen elements 的源码。libero_90 是同仓的补充参考，**不是 PRO 新增的 90 个评测任务**；是否允许用于训练先验仍受计划 Q16 的评测隔离讨论约束。

没有逐个运行 Hugging Face 中全部扰动初始化文件，也未验证跨库实际运行兼容性。下文“原生参考”表示有官方源码依据，“提取结构”表示使用原任务的部分结构构造新任务，二者分开标记。

## 2. 分类边界的共同规则

### 2.1 Family 的核心不等于所有底层动作

建议用“**要建立/改变什么关系，必须采用什么交互机制，有什么必要依赖**”定义核心结构。

例如，F01 抬升的终点是物体被提离支撑面；F06 装配的终点是零件完成配合。装配中的接近、抓取、移动、释放是共用执行动作，不能据此认定它额外包含一个完整的 Lift family。反过来，装配之前若必须开抽屉取零件，就确实加入了 F09 的关节开合核心结构。

F02 的自由空间搬运也不是一个可被任意加入的独立前置目标：把零件拿到装配位置属于 F06 的对象获取；要求先把另一件物品整理到指定区域，才允许开始装配，是额外的 F02 任务，禁止加入。

### 2.2 同类多目标保留，跨类组合进入 Mix

**用户已确认：** 保留同类多目标。单一操作 family 下的多个目标保持同类核心结构；跨类组合归 Mix，并可参考 benchmark 原生结构生成新组合。

- 两个物体分别入篮：F03 的重复收纳。
- 两层到三层堆叠：F04；Stack 与 StackThree 保留为不同完整任务模板。
- 先装第一片、再装第二片：F06 的同类配合依赖；保留 ThreePieceAssembly 的装配关系。
- 关一个抽屉、开另一个抽屉：F09 的多目标关节开合。
- 开抽屉再收纳、堆好再收进托盘：包含不同类核心，归 Mix；不能仍标为单独的 F03 或 F04。

同类目标数尚未设硬上限；Mix 的操作步骤、依赖和复杂度优先参照原 benchmark 的完整任务，不自行扩成无依据的长流程。用户已确认 D43：同一 task 固定资产、目标集合和采样规则，15 seeds 只改变规则内初始状态；更换资产、场景关系或同类目标数量作为新 task 提出。任务预算和具体采样数值继续随 config 细化，不能借 seed 变化引入其他 family 核心操作。

### 2.3 初始条件与保持条件必须一起看

对于 F02/F03 单类任务，已打开的容器可用于取放；生成器不能仍标单类却将容器关闭，从而迫使 Player 新学开门。目标中保留某状态也不必然新增操作：LIBERO 的“两只摩卡壶放到炉灶”初始炉灶已经开启，目标只要求保持它开启。若将初始状态改为关闭，就新增 F11a 旋钮操作，应归 Mix，不能仍作为 F02 的普通变体。

单类任务中的装饰物和干扰物可变化，但不能偷偷引入必须搬走、推开、拆掉或打开的另一类任务。若这些交互是完整任务有意包含的目标/前置结构，应显式归 Mix；不能用“这个前置步骤很简单”维持错误的单类标签。

## 3. 基础操作 family：当前 12 类及边界

以下允许变化均以资产实际支持、固定 Panda 可达和物理有效为前提。表中“禁止”指**不得加入后仍标为当前单类 family**；跨类完整任务可归 Mix。F02/F03、F06/F07/F08 及旋钮/拨杆的拆分已获用户确认。原 F11 使用 F11a/F11b 区分两个独立 family；F01–F10 编号保持，旧 F12 擦拭编号不复用。

| ID / family | 核心操作／结构 | 允许变化 | 禁止新增的其他类核心操作 | 原 benchmark 参考与状态 |
|---|---|---|---|---|
| **F01 抓取与抬升** | 从可直接接近的支撑面抓取自由物体，使其离开支撑面、达到抬升目标；不追加另一个目的地任务 | 可抓物体、质量/摩擦、可抓部位、起始姿态、抬升方向/高度；夹持与释放判据在具体 task 内明确 | 抬起后必须入篮/摆盘（F02/F03）、堆叠（F04）、插接（F06）；先开容器取物（F09/F10） | robosuite Lift、robomimic Lift；完整任务参考。[Lift 源码][RS-lift] |
| **F02 搬运与支撑面／区域放置** | 将物体移到已就绪的支撑面或目标区域；满足位置/朝向/支撑关系。终点不是机械配合或新建叠层结构 | 物体、桌面/盘/层板/炉面、目标方位、朝向、同类多物体分配；从已经打开的抽屉取出；已开启炉灶作为保持条件 | 必须打开/关闭门或抽屉（F09/F10）、操作旋钮/拨杆开火（F11a/F11b）、创建叠层（F04）、机械插接/穿环（F06/F07）；追加容器收纳目标（F03） | LIBERO-PRO Spatial、多数 Goal、部分 Long；D4RL kettle 的目标位姿结构。开放层板虽可在原 BDDL 中使用 In，仍按承接层板的角色审查。[任务目录][LP-map]、[Kitchen 目标][D4RL-env] |
| **F03 开放容器收纳** | 将指定物体放入可直接进入、无需操作开口的容器/分格；目标强调容纳关系及对象到容器的对应 | 篮、碗、托盘、箱格、笔筒分格、已打开的抽屉；单物体/多物体分类收纳；容器大小和可行入场方向 | 先开或最后关容器（F09/F10）、堆叠后收纳（F04）、螺母套柱/精密配合（F06）、用工具铲入/倒入；搬动容器本身成为额外目标（F02） | robosuite PickPlace 及单物体版本、robomimic Can、MimicGen PickPlace；PRO Object 和同类 Long。[PickPlace][RS-place]、[MimicGen 变体][MG-place] |
| **F04 堆叠与叠层结构形成** | 创建自由物体之间的上下承载或同类嵌叠关系；释放后形成要求的叠层结构 | 两件到多件、对象形状/尺寸、堆叠顺序、指定支撑关系、初始分散布局；保留纯堆叠结构 | 堆叠后必须整体搬运/入篮（F02/F03）、把零件插入配合孔（F06）、打开存放物体的抽屉（F09） | robosuite Stack；MimicGen Stack / StackThree；PRO 同仓 libero_90 的 bowl stacking。[Stack][RS-stack]、[StackThree][MG-stack] |
| **F05 平面接触推移** | 通过非抓取的持续/分段接触，使物体主要在支撑面上平移或转向并到达目标；推移方式是任务的一部分 | 可推物体、目标平面区域、摩擦、姿态、可绕行障碍、推触位置；不要求新增障碍清理目标 | 抓起跨越障碍（F01/F02）、用铲/锤作中介工具、推开抽屉（F09）、顺带把表面擦干净（当前范围外） | PRO Goal 的 push plate；**原判据仅检查终点，尚不能保证实际采用推移**。必须在生成配置中明确动作方式的可验证约束，或明确将其改归 F02。[原任务表][LP-map]、[谓词实现][LP-pred] |
| **F06 刚体插接／套接装配** | 对齐几何配合件，使其沿可行装配方向形成要求的配合/就位关系；可含同机制的多件装配依赖，无螺纹加工 | 方/圆等真实配合几何、配合间隙、方向、初始位姿、装配次序；单螺母与多螺母、原生三片装配结构作为不同完整任务 | 开箱取件（F09/F10）、先装支架再挂工具（F08）、拧螺纹、敲击压装、胶合/变形；不能仅因名称含 assembly 就认为这些受支持 | robosuite NutAssembly / Square / Round；robomimic Square；MimicGen Square、NutAssembly、ThreePieceAssembly。[NutAssembly][RS-nut]、[三片装配][MG-assembly] |
| **F07 刚体穿环** | 让刚性杆/针穿过已就绪环孔，建立穿越关系；核心是孔轴对齐与通过，不要求成为插座式装配或承重悬挂 | 刚性杆/环的兼容尺寸、孔轴方向、位置、可用握持部位及进入方向 | 穿绳、柔性线缆、缝纫、打结、拧螺纹；先装环架（F06）、穿过后必须释放并悬挂承重（F08） | MimicGen Threading；是刚体 needle / ring，不是柔性穿线。[Threading 源码][MG-thread] |
| **F08 已就绪支架上的悬挂** | 将有实际挂接结构的物体挂到已装好、无需再次装配的支架上；释放后由挂接结构支撑 | 具有兼容挂孔/挂点的物体、挂杆方向/高度、接近方向、初始位姿 | 先组装/插好支架（F06）、开柜取工具（F09/F10）、挂好后再敲击或使用工具；无挂点模型不能仅改名后投入 | 从 robosuite / robomimic ToolHang **提取悬挂结构**。原版完整 ToolHang 属 C03；新场景必须明确预装支架，不能冒称原任务。[ToolHang 成功判定][RS-hang] |
| **F09 直线关节开合** | 操作被轨道约束的抽屉或滑门，使其达到指定开/闭程度；作用对象仍连接在装置上 | 抽屉、滑门、直线轴方向、把手形状/位置、行程、起止开度、同类多个关节目标 | 放入/取出另一物品成为独立目标（F02/F03）、旋钮/拨杆控制或解锁（F11a/F11b）、铰链门（F10）；物品阻挡导致必须先清理其他目标 | PRO drawer open/close；D4RL slide cabinet；同仓“关下抽屉、开上抽屉”。[PRO 目录][LP-map]、[Kitchen elements][D4RL-env] |
| **F10 铰接门／盖开合** | 围绕既定铰链打开或关闭门/盖，达到目标开度；装置不要求额外解锁或装配 | 微波炉门、柜门、盖板；铰链轴、把手、开向、目标开度；同机制多个开合目标 | 开门后取放物品（F02/F03）、插胶囊再关盖（F06）、先操作旋钮/拨杆锁扣（F11a/F11b）、拉动直线抽屉（F09） | PRO 同仓 microwave open/close；D4RL microwave / hinge cabinet；robosuite Door 的 **use_latch=False 配置变体**。默认有锁 Door 单列 C10。[Door][RS-door]、[Kitchen elements][D4RL-env] |
| **F11a 旋钮类** | 使旋钮绕自身旋转轴转到目标角度/状态；核心是旋钮转动与装置状态控制 | 旋钮形状/半径、安装方向、目标角度、开启/关闭、阻尼、同类多个旋钮目标 | 拨杆操作（F11b）、开火后摆锅/装食物（F02/F03）、解锁后开门（F10）、螺纹旋拧装配；未建模的热变化 | PRO stove on/off；D4RL top/bottom burner。按实际模型机制归类。[PRO 炉灶][LP-stove]、[D4RL 控制件][D4RL-oven] |
| **F11b 拨杆类** | 通过推/拉拨杆，使其绕支点摆动到目标位置/状态；核心是拨杆位移与状态控制 | 杆长、接触部形状、安装方向、摆动方向/行程、目标状态、阻尼、同类多个拨杆目标 | 旋钮操作（F11a）、解锁后开门（F10）、开火后摆锅/装食物（F02/F03）；未有来源支持的直线按压按钮机制 | D4RL light switch；MimicGen Kitchen 开关部分仅作结构参考。已核对关节和几何，**不因名称叫 button 就认定为直线按压按钮**。[D4RL 控制件][D4RL-oven]、[MimicGen 依赖模型][Zoo-button] |

### 3.1 表面擦拭：当前暂不纳入

用户已明确先不考虑 Panda 夹爪持工具的擦拭版本。原生 robosuite Wipe 强制 WipingGripper，与当前 Panda 夹爪约束不一致，因此擦拭暂不进入基础 family、Mix 可组合操作或课程覆盖分母。旧稿 F12 编号只保留历史含义，不复用为 Mix。[Wipe 源码][RS-wipe]

shovel、ice_hammer 等资产仍可作为被抓取、搬运、收纳的普通刚体；本次暂缓针对此前讨论的擦拭末端适配，不取消用户已授权的资产复用，也不宣称模型外观已支持铲取或敲碎。

### 3.2 分类粒度的确认状态

1. **F02 / F03 已确认分开：** 支撑面/区域放置与开放容器收纳分别记录；开放层板、箱格等实际边界仍按目标角色审查，不能只看 In / On 字符串。
2. **F04 与普通摆盘：** 沿用当前稿的任务角色区分；创建叠层承载/嵌叠结构归 F04，已有盘面承接物体归 F02。模糊新任务需要明确目标结构。
3. **F06 / F07 / F08 已确认分开：** 配合就位、刚体穿环、释放后挂接承重分别记录。
4. **F11a / F11b 已确认分开：** 旋钮类与拨杆类是两个独立 family；各自至少有一个归属 task 的 AC 最终入库才算覆盖，不能互相代替。
5. **F08 与 Mix：** 预装支架的悬挂归 F08；原生 ToolHang 的装架＋悬挂归 Mix。F08 衍生实例仍须标记来源结构，不能伪称原题完整复现。

### 3.3 Mix：跨类组合 family

| 项目 | 当前定义与状态 |
|---|---|
| 已确认的用途 | CoffeePreparation、Kitchen 等跨类任务及基于原 benchmark 结构生成的跨类变体统一归 Mix；不退回只选择原任务 ID |
| 核心结构 | 一个 task 中包含不同基础 family 的核心操作；纯粹重复同一类操作仍归对应基础 family |
| 允许变化 | 延续跨来源资产复用与组合生成；优先变化对象、场景、位姿及有参考依据的条件。新增操作、顺序和目标关系需有 benchmark 结构依据，具体范围继续对照原任务细化 |
| 共同边界 | 操作/资产/物理配置必须有实际支持，遵守固定 Panda 与环境验证要求；Mix 不自动引入暂缓的擦拭或未支持的破碎、柔性加工等机制 |
| 提案数量 | 每批 3 个完整任务，按最新 D48 同批 family 不重复，Mix 当前为 0–1 个；历史 S4／非 Mix 全部 100% 放宽许可当前不绕过该约束 |
| AC 单位 | 一个 Mix task 仍对应自己的 task-level AC 与完整任务 V 流程；没有改为每个组成操作各建一条 AC loop |
| Mix 自身覆盖 | 沿用 D13：至少一个归属于 Mix 的 task，其 AC 最终入库，才将 Mix 标为已覆盖 |
| 跨类覆盖（已确认） | Mix task 的 AC 入库不覆盖组成基础 family，基础类继续需要各自归属任务的最终入库 AC |
| 入场与名额（已确认） | 从第一阶段即可按当前缺口成为候选；选中时占现有三个名额之一，说明覆盖、成功率或效率/迁移用途 |
| 继续细化 | 原 benchmark 的必要结构、初始条件和成功判据怎样映射到新资产/场景；具体允许变化范围及配置字段 |

**覆盖与入场已确认：** 一个 Mix task 的 AC 入库只覆盖 Mix；Mix 从第一阶段即可按缺口入选。组成 family 与依赖关系可另行记录，用于检索和诊断，不计为基础类 admission。

**依据用户最新纠正提出的落实方式：** 每个 Mix proposal 展示参考的完整 benchmark 任务、沿用的核心结构、变化的对象/场景，以及成功条件的来源。优先基于这些原生结构生成变体，不让模型任意列若干操作后再补一个新完成规则；精确字段与变化边界尚未冻结。

## 4. Mix 的原生任务参考与结构样例

以下完整跨类任务现归 **Mix**。C01–C10 保留为来源结构索引，**不拆成 10 个新的 family；作为 Mix 生成时应重点参照的原生结构**。同样的资产可用于单类衍生任务，但必须去掉跨类必要操作并明确衍生身份。

| Mix 来源索引 | 原始任务 / 来源 | 实际核心结构 | Mix 与单类衍生方式 |
|---|---|---|---|
| **C01 抽屉与物体整理** | PRO open drawer and put bowl；put bowl in drawer and close；同仓 close drawer and put bowl on cabinet；MimicGen HammerCleanup / MugCleanup | F09 开合 ＋ F03 收纳（部分是 F02 支撑面放置）；Cleanup 初始开抽屉、放入物品、关抽屉，MugCleanup 还要求直立 | 原完整任务归 Mix。新 F03 任务可使用已打开的抽屉且不要求关闭；新 F09 只考关节目标。**锤子在此是被收纳物，不提供敲击经验依据。**[HammerCleanup][MG-hammer]、[MugCleanup][MG-mug]、[阶段配置][MG-config] |
| **C02 微波炉收纳并关门** | PRO Long 的 mug in microwave and close | F03 收纳 ＋ F10 关门；BDDL 初始门已开 | 原完整任务归 Mix；若生成单类实例，只保留所选核心，其余条件初始化满足。[任务目录][LP-map] |
| **C03 装架并悬挂** | robosuite ToolHang = robomimic Tool Hang | F06 将挂架装入底座 ＋ F08 挂工具；原成功条件同时检查两者 | 原完整任务归 Mix，只保留一次并记录两个来源；F08 的新任务必须预装支架。[成功判定][RS-hang] |
| **C04 控制件与摆锅** | PRO turn on stove and put pot/pan | F11a 旋钮切换炉灶 ＋ F02 摆放 | 原完整任务归 Mix；与初始已开火、只需摆锅的 F02 任务区分。[任务目录][LP-map] |
| **C05 胶囊插入与关盖** | MimicGen Coffee | F06 胶囊就位 ＋ F10 关盖；Coffee 默认盖已打开，成功仍要求盖关闭 | 原完整任务归 Mix；提取单类插入任务时要让盖不再是操作目标，并重写相应目标判定。[Coffee][MG-coffee] |
| **C06 咖啡准备流程** | MimicGen CoffeePreparation | F02 杯子放到机器 ＋ F09 打开装胶囊的抽屉 ＋ F10 机器盖开合 ＋ F06 胶囊就位 | 原完整任务归 Mix，也可作为新跨类组合的结构参考。源码 reset 明确抽屉和机器盖初始关闭；不照搬注释中“杯子也在抽屉”的概括。[reset 与目标][MG-coffee]、[阶段配置][MG-config] |
| **C07 做饭与上菜流程** | MimicGen Kitchen | F11b 拨杆开关炉灶 ＋ F02 锅的摆放/上菜 ＋ F03 食材入锅；成功还记忆“带食材的锅曾在开启炉灶上” | 原完整任务归 Mix。沿用其目标时须保留过程事件，不能简化成最后几何位置；它与 D4RL Kitchen 不是重复版本。[Kitchen 成功逻辑][MG-kitchen] |
| **C08 多设备 Kitchen 任务** | D4RL Kitchen 完整任务 | 多个 elements 的组合，例如微波炉 F10、滑柜 F09、水壶 F02、灯拨杆 F11b；另一个注册组合含 burner 旋钮 F11a | 完整任务归 Mix，elements 作为组成操作记录。Mix AC 入库只计 Mix，组成基础类不因此变为已覆盖。[目标类][D4RL-env]、[注册表][D4RL-reg] |
| **C09 堆叠与容器放置** | PRO 同仓 libero_90：stack bowls and place them in tray | F04 叠层 ＋ F03 托盘收纳 | 原完整任务归 Mix；BDDL 是两个最终关系的合取，未强制“先堆好、再整体搬运”，不能凭任务标题增加动作顺序保证。[任务目录][LP-map] |
| **C10 解锁后开门** | robosuite Door 默认 use_latch=True | 操作偏置杆状把手解除阻挡 ＋ F10 铰接开门；依据锁扣模型按 F11b 拨杆与 F10 的组合处理 | 带锁完整任务归 Mix；纯 F10 使用无锁配置，并明确它是配置变体。[Door 参数与对象构造][RS-door]、[锁扣几何与关节][RS-door-lock] |

**当前决定：** 这些原生结构进入 Mix 参考库，生成新任务时更紧贴其完整操作结构与完成方式；对象和场景仍可组合变化。Mix 从第一阶段即可按缺口入选，当前按 D48 同批最多 1 个。单类衍生任务保持各自边界与来源说明，Mix 的最终 admission 只更新 Mix 覆盖。

## 5. robosuite / robomimic / MimicGen 的去重结果

去重分三层：相同底层任务的来源别名合并；初始化/对象/成功判据差异保留为变体；同族但结构不同的完整任务保留。这里只建议语义归并，正式 canonical ID 后续再定。

| 参考任务组 | robosuite | robomimic | MimicGen | 归并结论 |
|---|---|---|---|---|
| 抬升 | Lift | Lift | 本次 12 模板中无 Lift | 合并底层 Lift 来源；F01。演示质量和数据量不新增任务 |
| 两物体堆叠 | Stack | 该标准五仿真任务集中无 Stack | Stack_D0/D1 继承 Stack | 同一 Stack 结构，保留分布/尺寸/相机等实现差异；F04 |
| 三物体堆叠 | 无独立原生 StackThree | 无 | StackThree_D0/D1 | 与 Stack **同 family、不同完整结构**，不能去重删掉第三物体和依赖 |
| 单方螺母套柱 | NutAssemblySquare | Square | Square_D0/D1/D2 继承 NutAssemblySquare | 合并同一底层任务的来源，保留更宽初始化及柱姿态变化；F06 |
| 双螺母装配 | NutAssembly | 无独立同名标准数据任务 | NutAssembly_D0 继承 NutAssembly | 合并双螺母来源；与单 Square 是同族不同目标集合，不压成一项 |
| 圆螺母 / 随机单螺母 | NutAssemblyRound / Single | 不另设本次标准任务项 | 无额外独立模板 | 保留 robosuite 原生配置变体，不新增 family |
| 单物体 Can 入箱 | PickPlaceCan | Can | 无独立 Can 模板 | 合并底层 Can 来源；F03 |
| 四物体分箱 | PickPlace | 无独立同名标准任务 | PickPlace_D0 继承 PickPlace | 合并结构来源；MG 将初始 z 旋转限制到 0–90°，不是完全相同配置；不与单 Can 合并目标集合 |
| Milk / Bread / Cereal / 随机 Single | PickPlace 对应子类 | 不另设本次标准任务项 | 无额外独立模板 | 保留原生变体；F03 |
| 装架并挂工具 | ToolHang | Tool Hang | 本次 12 模板中无 ToolHang | 同一底层任务两个来源；Mix（C03），不能重复计两个 family |
| Door | Door | 不在该标准五任务中 | 无对应模板 | 独有来源；按带锁/无锁分开记录 Mix（C10）/F10 |
| Wipe | Wipe | 不在该标准五任务中 | 无对应模板 | 独有来源；专用末端限制，当前暂不纳入 |
| 其余 MG 模板 | 无相同基础环境 | 通过 robomimic 加载这些数据不形成新 benchmark 任务 | Threading、ThreePieceAssembly、Coffee、CoffeePreparation、HammerCleanup、MugCleanup、Kitchen | 保留各自完整任务，按 F07/F06 或 Mix 的 C 来源索引归类；Hammer 与 Mug 结构相近但直立条件/对象不同，不冒充完全重复 |

证据：[robosuite 子类][RS-place]、[NutAssembly 子类][RS-nut]、[MimicGen Stack 继承][MG-stack]、[Square / NutAssembly 继承][MG-nut]、[PickPlace 变体][MG-place]、[robomimic 数据范围][RM]、[MimicGen 12 模板注册][MG-reg]。

另有两个易错点：

- HammerCleanup_D1 **改变了成功检查**，使用物体与抽屉底部接触及抽屉关闭；相对于 D0，不只是扩大初始化分布。不能统一宣称所有 D0/D1/D2 只改位置。[差异源码][MG-hammer]
- 在本次核查的 D4RL commit 中，complete 与 partial 注册到同一个四元素目标类；mixed 注册到另一个四元素目标类（含 bottom burner，替代 slide cabinet）。因此同场景、同系列不等于同一个完整任务，需按该版本实际注册去重。[注册表][D4RL-reg]

## 6. LIBERO-PRO 的映射及允许变化证据

按本稿分类，四套基础 40 题分布为：

| 原套件 | F02 表面/区域 | F03 容器 | F05 推移 | F09 直线开合 | F11a 旋钮 | Mix 来源 | 合计 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Spatial | 10 | 0 | 0 | 0 | 0 | 0 | 10 |
| Object | 0 | 10 | 0 | 0 | 0 | 0 | 10 |
| Goal | 5 | 1 | 1 | 1 | 1 | 1 | 10 |
| Long / libero_10 | 3 | 4 | 0 | 0 | 0 | 3 | 10 |
| 合计 | 18 | 15 | 1 | 1 | 1 | 4 | 40 |

这是**本稿的映射结果，不是官方发布的 family 数量**。另外 90 条补充参考为 81 条单类、9 条 Mix 来源；全部 130 条逐任务链接、归属和特殊初始条件见配套映射文档。

下面几条原题特别适合作为 generator 的边界先验：

- **Spatial 的 drawer → plate：** BDDL 明确初始抽屉已打开，因此 F02 不要求再学习 F09。[原题 init/goal][LP-spatial-drawer]
- **Long 的 two moka pots → stove：** 初始 Turnon 已满足，最终保留该状态；属于 F02 的同类多目标与状态保持。不能关掉炉灶再声称任务仍只考摆放。[原题 init/goal][LP-two-pots]
- **Goal 的 open drawer + put bowl：** 虽然最终 goal 只写 In，标题和初始结构要求打开抽屉；不能仅凭 goal 的谓词数将它归为 F03。[原题 BDDL][LP-open-place]
- **Goal 的 cream cheese in bowl：** 原 BDDL 实际用 On，说明自然语言、对象语义和源谓词之间需要显式映射，不宜只把 In 当容器、On 当堆叠。[原题 BDDL][LP-cheese]
- **Goal 的 push plate：** 原 BDDL 只判位置，若我们要使 F05 覆盖代表推移经验，必须补上过程约束。该过程约束属于任务成功规格，不是用 environment verifier 代替 Player 成功检查。[原题 BDDL][LP-push]
- **PRO task perturbation：** 原规则会把“瓶子放柜顶”改成“瓶子放碗里”，在本稿里可能从 F02 变为 F03；源 task 名未变也必须重新分类。对象/语言扰动还可能使目标不匹配现有场景，不能自动当作有效生成先验。[原规则][LP-task]

## 7. 跨来源资产怎么使用

资产来源不是 family 边界。只要实际资产角色和交互机制保持一致，就可跨来源组合：

| 例子 | 本稿判断 | 原因 |
|---|---|---|
| 将 LIBERO 的可抓取食物盒放进 robosuite 的开放箱格 | F03 候选，允许 | 来源变化不改变开放容器收纳结构 |
| 使用 MimicGen 的杯子，在 LIBERO 层板上完成指定摆放 | F02 候选，允许 | 容器/场景资产可作已就绪支撑，未新增开合 |
| 将用户 shovel 或 ice_hammer 作为被抓取物，放到指定桌面/合适开放盒中 | F02 / F03 候选，允许；具体尺寸、惯性、碰撞等仍需导入验证 | 工具外形也可当普通刚体物品；不声称已完成资产导入 |
| 把同一个容器初始关上，要求先打开再放入 | 归 Mix | 同时包含 F03 与 F09/F10 |
| 新增挡路物，必须先推走才能完成放置 | 若作为有意声明的完整组合目标，归 Mix | 包含推移与放置；不能偷偷保留 F02/F03 单类标签 |
| 因为有 shovel 模型就提出铲沙，或有 ice_hammer 就提出敲碎冰 | 当前目录不支持 | 这些任务缺少本次参考的对应交互结构与物理配置，不能由外观资产推出 |
| 用相同资产重复同一目标，只换名字 | 不因此成为有学习价值的新任务 | family 合法、物理合法与经验价值是不同判断，最终由 proposer 结合 AC 缺口说明 |

## 8. 已确认：控制件拆分与当前同批去重

用户已明确选择将旋钮与拨杆拆成两个独立 family。F11a 旋钮类与 F11b 拨杆类分别有自己的任务集合和覆盖状态；每个 task 仍对应 task-level AC。旋钮任务的 AC 最终入库只覆盖 F11a，拨杆任务的 AC 最终入库只覆盖 F11b。Mix AC 入库仍只覆盖 Mix。Q05 因此关闭；具体生成变化继续由 Q02 细化。

每批总数始终为 3 个完整任务。用户最新明确同批不允许多个同 family，所以当前 Mix 最多 1 个；这是 D48 的一般约束，没有单列 Mix 例外。历史 D35 的“S4 或非 Mix 全部 100% 放开”保留在计划修订记录中，当前不绕过同批去重。

每个 Mix 仍须说明服务覆盖、成功率或效率/迁移的哪类缺口，并参照原 benchmark 完整任务。此限制只针对同一批，不自动禁止不同批次再次选择 Mix 或其他相同 family。

这里的“通过率 100%”用于 Player 任务表现判断，不以 V 接受率或 environment verifier 通过率替代。D36/D44 已确认：对已结束学习且具备完整最终 15-seed 结果的 task 按 x/15 等权平均，每 task 计一次，AC 未入库仍计入；生成失败、排队和仍在学习的任务单列、暂不计 n。按 D45 只读取现有 loop 的结果，不修改 AC/Player/V 或内部协议，不再要求用户选择 AC 轮次；广义 family 映射保存在外部。D15 的方向是分别观察 baseline/guided 并优先指导后残留缺口。缺失或不足的证据不能自行记作 100%。

## 9. 来源快照与证据限度

核查日期：2026-11-10。下面是本次读取的仓库快照，**不是已选定的统一运行依赖版本**。

| 仓库 | 本次源码 commit | 用途 |
|---|---|---|
| Zxy-MLlab/LIBERO-PRO | eafdb809426b13153aa1e4c42d6601844217dfec | 原版 PRO；任务、BDDL、扰动、对象关节 |
| ARISE-Initiative/robosuite | 5ce6643f3092639d08f7b0f90ed1c6a84f50552c | 单臂环境与成功判定 |
| ARISE-Initiative/robomimic | d309eaecc18acf4152a830a895a6984b8ac71b05 | 标准仿真数据任务及版本说明 |
| NVlabs/mimicgen | c0fbff22ba40060f05a917a80817f3f5c20731e7 | 12 个 robosuite 模板、继承、阶段配置 |
| Farama-Foundation/D4RL | 89141a689b0353b0dac3da5cba60da4b1b16254d | Kitchen elements、注册目标及关节 |
| ARISE-Initiative/robosuite-task-zoo | 74eab7f88214c21ca1ae8617c2b2f8d19718a9ed | MimicGen 引用的 Hammer/Kitchen 原始模型补查；未扩大 benchmark 范围 |

源码已有若干仅近似目标语义的检查，例如 Lift 只看高度、Threading 主要看针与环的相对位置。分类采用任务意图与实际机制；未来新生成任务的判据是否增加夹持、释放、稳定性、过程约束，必须在 Q02/Q12/Q18 的规格中明确，不能把本稿描述当成“上游已经逐项检查”的事实。

**本轮更新边界：** 分类保持，按最新 D48 同步同批 family 去重及 Mix 当前最多 1 个；覆盖归属、入场时机及结构依据保持。学习问题、输入与异步草案另见配套文档；实际资产导入、统一 config、seed 重放与运行验收仍属后续阶段。

[LP]: https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/README.md
[LP-map]: https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/benchmark/libero_suite_task_map.py
[LP-task]: https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero_ood/ood_task.yaml
[LP-pred]: https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/envs/predicates/base_predicates.py
[LP-stove]: https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/assets/articulated_objects/flat_stove.xml
[RS-tasks]: https://github.com/ARISE-Initiative/robosuite/blob/5ce6643f3092639d08f7b0f90ed1c6a84f50552c/docs/modules/environments.md
[RS-lift]: https://github.com/ARISE-Initiative/robosuite/blob/5ce6643f3092639d08f7b0f90ed1c6a84f50552c/robosuite/environments/manipulation/lift.py
[RS-stack]: https://github.com/ARISE-Initiative/robosuite/blob/5ce6643f3092639d08f7b0f90ed1c6a84f50552c/robosuite/environments/manipulation/stack.py
[RS-place]: https://github.com/ARISE-Initiative/robosuite/blob/5ce6643f3092639d08f7b0f90ed1c6a84f50552c/robosuite/environments/manipulation/pick_place.py
[RS-nut]: https://github.com/ARISE-Initiative/robosuite/blob/5ce6643f3092639d08f7b0f90ed1c6a84f50552c/robosuite/environments/manipulation/nut_assembly.py
[RS-door]: https://github.com/ARISE-Initiative/robosuite/blob/5ce6643f3092639d08f7b0f90ed1c6a84f50552c/robosuite/environments/manipulation/door.py
[RS-hang]: https://github.com/ARISE-Initiative/robosuite/blob/5ce6643f3092639d08f7b0f90ed1c6a84f50552c/robosuite/environments/manipulation/tool_hang.py
[RS-wipe]: https://github.com/ARISE-Initiative/robosuite/blob/5ce6643f3092639d08f7b0f90ed1c6a84f50552c/robosuite/environments/manipulation/wipe.py
[RM]: https://github.com/ARISE-Initiative/robomimic/blob/d309eaecc18acf4152a830a895a6984b8ac71b05/docs/datasets/robomimic_v0.1.md
[MG-data]: https://github.com/NVlabs/mimicgen/blob/c0fbff22ba40060f05a917a80817f3f5c20731e7/docs/datasets/mimicgen_corl_2023.md
[MG-reg]: https://github.com/NVlabs/mimicgen/blob/c0fbff22ba40060f05a917a80817f3f5c20731e7/mimicgen/__init__.py
[MG-config]: https://github.com/NVlabs/mimicgen/blob/c0fbff22ba40060f05a917a80817f3f5c20731e7/mimicgen/configs/robosuite.py
[MG-stack]: https://github.com/NVlabs/mimicgen/blob/c0fbff22ba40060f05a917a80817f3f5c20731e7/mimicgen/envs/robosuite/stack.py
[MG-nut]: https://github.com/NVlabs/mimicgen/blob/c0fbff22ba40060f05a917a80817f3f5c20731e7/mimicgen/envs/robosuite/nut_assembly.py
[MG-place]: https://github.com/NVlabs/mimicgen/blob/c0fbff22ba40060f05a917a80817f3f5c20731e7/mimicgen/envs/robosuite/pick_place.py
[MG-thread]: https://github.com/NVlabs/mimicgen/blob/c0fbff22ba40060f05a917a80817f3f5c20731e7/mimicgen/envs/robosuite/threading.py
[MG-assembly]: https://github.com/NVlabs/mimicgen/blob/c0fbff22ba40060f05a917a80817f3f5c20731e7/mimicgen/envs/robosuite/three_piece_assembly.py
[MG-coffee]: https://github.com/NVlabs/mimicgen/blob/c0fbff22ba40060f05a917a80817f3f5c20731e7/mimicgen/envs/robosuite/coffee.py
[MG-hammer]: https://github.com/NVlabs/mimicgen/blob/c0fbff22ba40060f05a917a80817f3f5c20731e7/mimicgen/envs/robosuite/hammer_cleanup.py
[MG-mug]: https://github.com/NVlabs/mimicgen/blob/c0fbff22ba40060f05a917a80817f3f5c20731e7/mimicgen/envs/robosuite/mug_cleanup.py
[MG-kitchen]: https://github.com/NVlabs/mimicgen/blob/c0fbff22ba40060f05a917a80817f3f5c20731e7/mimicgen/envs/robosuite/kitchen.py
[D4RL-env]: https://github.com/Farama-Foundation/D4RL/blob/89141a689b0353b0dac3da5cba60da4b1b16254d/d4rl/kitchen/kitchen_envs.py
[D4RL-reg]: https://github.com/Farama-Foundation/D4RL/blob/89141a689b0353b0dac3da5cba60da4b1b16254d/d4rl/kitchen/__init__.py
[D4RL-oven]: https://github.com/Farama-Foundation/D4RL/blob/89141a689b0353b0dac3da5cba60da4b1b16254d/d4rl/kitchen/adept_models/kitchen/assets/oven_chain.xml
[Zoo-button]: https://github.com/ARISE-Initiative/robosuite-task-zoo/blob/74eab7f88214c21ca1ae8617c2b2f8d19718a9ed/robosuite_task_zoo/models/kitchen/button.xml
[LP-spatial-drawer]: https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_spatial/pick_up_the_black_bowl_in_the_top_drawer_of_the_wooden_cabinet_and_place_it_on_the_plate.bddl
[LP-two-pots]: https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_10/KITCHEN_SCENE8_put_both_moka_pots_on_the_stove.bddl
[LP-open-place]: https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_goal/open_the_top_drawer_and_put_the_bowl_inside.bddl
[LP-cheese]: https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_goal/put_the_cream_cheese_in_the_bowl.bddl
[LP-push]: https://github.com/Zxy-MLlab/LIBERO-PRO/blob/eafdb809426b13153aa1e4c42d6601844217dfec/libero/libero/bddl_files/libero_goal/push_the_plate_to_the_front_of_the_stove.bddl
[RS-door-lock]: https://github.com/ARISE-Initiative/robosuite/blob/5ce6643f3092639d08f7b0f90ed1c6a84f50552c/robosuite/models/assets/objects/door_lock.xml

