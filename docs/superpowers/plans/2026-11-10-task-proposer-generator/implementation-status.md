## 2026-11-13：公共固化修复完成，原 Player 单次试验待交付后启动

当前仅交付 layout-six-v2 的 F01/F05/F10，不是旧 model-six-v1 的 F01/F09/F11b。原三份任务配置未修改，native 54a44124 下 60/60 seed、90/90 初态采集与重开、3/3 注册装配均通过。公共外层 71cf0b3d 修复原生 state 数组被误当字典扫描的问题，仍保留数组数值、哈希及注册绑定验证；1339项总测试、161跳过、零失败，独立复审完成。

当前同一 run 的三项 freeze 已全部通过，报告517a205e62a1；原CLI handoff-generated已启动，正式交付收据尚待返回。耗时已定位到公共缓存恢复/固化路径反复校验相同 SDK、资产和证据依赖，并非新增 Oracle 或修改任务。旧失败记录保留；150条已通过 seed/capture结果及耗时未改写。

用户已授权固化交付后直接启动原 Player 试启动流程：本批 F01、冻结名单中的 seed 1007（交付后复核）、单 Player、单 v00、单 iter；由原 GPT-6.1-sol/high agent生成程序，独立 smoke run_root 和单 seed campaign。SAM3/PyRoki已实测可用；已开始公开初态观察，尚未启动控制v00。保持以前启动方式及原默认参数，不新增 verifier/Player 参数对齐门槛，不改 AC/Player/V/SDK。实际步数与成功状态须由运行结果报告，不能用 handoff 或程序无异常代替训练启动证据。

新版163资产目录及来源闭包已发布并写入版本化业务草稿；workers尚未绑定、activated=false，未改变活动指针。以下为历史阶段记录。

## 2026-11-13：公共目录与新一批真实生成任务的固化交付（进行中）

本段为当前进度；下文F01/F09/F11b属于更早的model-six-v1，不能和layout-six-v2的任务混淆。本次layout-six-v2原六模型输出不变：F04/F05/F10/F01在统一7a51运行各20/20通过，F06全局检查unknown，F08原始skip。F04全部零扰动，20个seed不是20个不同初态，已由公共distinct检查阻止固化，不手工加半径。

当前优先交付layout-six-v2的F01/F05/F10。a317续接恢复原60份seed证据并各选择15个不同初态，但真实capture暴露公共交付参数不一致：原注册工具实例默认10步，而已验证profile为20步/20Hz（静置1秒）。该轮失败证据保留；没有修改任务来通过。公共适配已使原工具实例collect/provenance使用完整且经原adapter签名认可的profile选项，原注册源码与AC/Player/V未改。恢复缓存缺失不再触发预算外仿真。

统一54a44124新版native正在原服务器`generated-native-v4-54a44124/run`通过公开`qualify-generated`入口，从原三份config重新compile→environment verifier→15个不同初态→capture/reopen→freeze。32总场景槽、GPU1–7动态分配、4 Oracle子进程；原48文件hash不变。新旧runtime证据不混用。尚未完成本轮固化/原loop交付，训练未启动。

新版公共目录e01e已发布：163资产内容不变；插入source profile显式版本化，预装安装关系及功能几何对模型公开。旧任务不重新绑定目标；新目录仍需独立business spec/来源闭包接入，不能把“目录发布”当作环境或训练通过。

软件回归1331项总测试、161跳过、零失败；新冻结快照45项定向测试通过。完整记录见`.test-temp/catalog-finalization/plan.md`、`catalog-publication-report.md`与`.test-temp/layout-six-v2/generated-finalization-review.md`。

## 2026-11-13：初始化修订六任务复验已完成

五个构建成功任务各20seed、共100次已完成：F01/F09/F11b各20/20完整环境检查pass；F02 20初始化unknown；F03初始化由2/20升至20/20，但20个仍Oracle grasp/key_poses/local_path unknown。F07仍因动态ring fixed_to绑定不支持而在编译阶段拒绝。F11b完整检查由2/20提高到20/20。原六配置与资产引用逐项一致，冻结源码仅physics.py/native_protocol.py两文件改变。三个通过任务各随机保留15seed；未启动训练、未宣称正式qualification、无追加无限采样。详见docs/results/2026-11-13-initial-hold-recheck.md。

## 2026-11-13：用户批准一秒静置与微抖判据修订，原六任务复验中

公共协议改为20 Hz下静置20步（1秒）。仅初始化观测增加明确的微抖例外：整段位置变化≤0.5 mm、旋转≤0.5°时不单凭有限的瞬时速度尖峰拒绝；逐步物理检查、原安全上限、释放/目标稳定性不变。该数值是根据既有cereal测量提出的工程起始范围，尚不能称为完成生产校准。

用户明确拒绝复用benchmark摆放方式；六份agent模拟生成配置及资产未修改。API仍不能视为已恢复。本轮公共源码30ed291fe5ca，原SDK/AC/Player/V哈希保持；服务器model-six-v1/run-initial-hold-v1，32场景预算、动态GPU、4子进程，固定1002–1021首20seed对照，不盲目无限补seed。F07固定夹具绑定问题保留失败。最终至少15个合格seed及正式准入要求不变，未启动训练。

本地1242项测试OK、148项原生依赖skip。首次默认临时目录运行有1失败/3错误（macOS /var符号链接路径）；用TMPDIR=/private/tmp重新运行全部通过。详细日志和运行记录见.test-temp/agent-proposer-six-v1/acceptance-progress.md。结果待收集，不宣称六任务全部通过。

## 2026-11-13：用户移除完整厨房并暂停推进，先讨论验收方式

活动目录已从164项减为163项，排除完整厨房manifest:bulk/76cb3efe8d7ad49bcce770d1630a19873458019cbc23e2bb219b32f8a4e1e5f0，与此前完整炉具一并列入suspended。新catalog e1fca5b81675d6e9792e0d5b6f3e6b2bcbee53092c6a5bd2aef7a7eb06153b06；annotations 6ea86abf4c6904a8d34d79ff6435ed95b854af0d97f0309bcc4dd7a68374dced。原资产文件和历史证据保留，AC/Player/V未修改。

用户认为当前验收方式有问题，要求先讨论。停止继续实现、六配置拼装和新验收启动；历史26输入不得视为固定任务清单或必须逐一修到通过的目标。后续验收目标、范围及通过条件须与用户重新确认。

## 2026-11-13：用户移除完整炉具，活动目录164项

用户明确要求去除完整炉具。服务器business-preparation/active-catalog.json已版本化切换：catalog 481a64f745ca50dc63f15d65eeb9ff1f69524523a8ee732e536f3ee9a26c33fe，annotations dc4d82dab510bcd5d177e7cecaf3cc31f8fb7f0c75a40b2bec9a8a62a6bea4c1。从165中移除manifest:bulk/cb0bfd841ab20e3ea99b1302950ed969bc53ad79ef37dc4895994e8e6aa6da85及其physical语义，加入suspended；源文件和旧快照保留。没有启动新验收，AC/Player/V未改。

停止基于完整炉具的六案例拼装与派生cook_region适配。已有26案例方案中的相关输入必须调整，不能用已移除资产继续启动。完整厨房manifest:bulk/76cb3efe8d7ad49bcce770d1630a19873458019cbc23e2bb219b32f8a4e1e5f0仍在164目录，包含同类炉具机构，不得未经用户明确讨论作为替代绕过删除意图。F11a独立旋钮资产和不依赖炉具的Mix输入尚需核对，不能声称全family已具备资产支持。

用户新要求：每轮验收先说明具体目标、服务的整体目标与通过条件，并得到确认后才启动。此轮仅目录移除及计数核对。

## 2026-11-12：固定平面、安装配置及耦合初态真实诊断已通过

统一调试代码 `2c1d432a90721d264276e6af1b6dbbc02e26c96219b10fdcfcd64d379010f988`。run-v4默认桌面global/seed1002全部通过；run-v5源炉具采用显式bare fixed arm和完整10关节/5约束合法内部初态后，compile、prepare、global、seed1002全部通过。global包括目标正负对照、模型保真和原注册重开；seed包括原物理标准、初始保持及joint/key poses/mechanism sweep/shared scene Oracle。无阈值变化，原AC/Player/V未改。该初态是有来源依据的新候选配置，不冒称原benchmark reset。

服务器结果：`B/debug-workspaces/fixed-plane-v1/run-v5/result.json` SHA `47e3ef085ed5ea5100eb2fd47712643ea635b3e0521e587debf5d7bf92ad4987`，新config `dcb27614850418a05291cebf95b5ffbaa1f4492dae0698a6616823059e162015`，初态proof `d2e98942b892b921422d16aa4ec194db323d4d08ddd92d4dea7d5d7d8b60490a`。实际初态脚本SHA `c0982e8084dc95d70641e215282a8d7adc34f356258ff5d959a8261c4b3fde71`，不是后续仅整理evidence字段名的本地36c31efd版。四步耗时18.49/14.05/42.03/31.54秒，后两步并行，完整本轮约75秒；不据此宣称原Oracle算法整体加速倍数。

合并回归：1224项/78.046秒，OK(skipped144)，日志`.test-temp/common-plane-mount-final-suite.log`。服务器同代码fixed-plane5项通过；workspace生命周期首跑因启动cwd缺fixture失败，纠正启动目录后1项/7.746秒通过，未改测试或生产代码。共6项原生通过，无跳过。真实案例与回归均是局部诊断；qualified=false，尚未全family校准/15seeds准入/真实API与原训练串通。下一步将合法配置和公共修复用于剩余场景矩阵及统一32槽验收，不能把这两例作为全部family通过。

## 2026-11-12：按加速流程完成真实固定平面复测，推进公共安装配置

独立调试代码aab685bc：9项软件、5项原生检查通过（零跳过，原生1.129秒）。真实炉具已越过旧snapshot报错。诊断脚本补齐原注册闭包后，同代码桌面global和seed1002均pass；炉具global的binding/fidelity/reopen通过、goal controls unknown，seed的joint_limits/penetration fail，Oracle正确未执行。全任务仍未合格，训练未启动。

真实失败数据明确：SDK自动RethinkMount pedestal与炉具相交约15cm，另源floor与炉具1.6mm；源零位关节settle后约2.43e-5rad正向越界。没有放宽阈值。公共workspace增加显式SDK mount_type（null/default/模型名）并保持未声明时旧默认；源D4RL固定裸臂场景选择null。新增回归先RED再GREEN，20项软件检查通过。调试代码c72f6521首轮裸臂因LIBERO重复mount_types参数失败；后续2c1d432a在公共模型装配前设置SDK配置，run-v4完成：桌面global/seed全通过，炉具penetration已通过（15cm底座穿透消失，仅源地面1.6mm接触保留且满足原标准）。炉具仍有源零位关节微越界/初始hold不通过，目标正例本身原checker为true但被其他关节初态阻断。新初始化候选正在生成。原aab失败配置和结果保留，未覆盖。

本轮采用差量同步和真实失败优先，不反复全库打包。只有一个agent协助分析源关节初始化，root整合安装配置。仍待后续实际检查、其他6场景修复、全family正式校准/资格及API到原训练链路；未将调试通过冒认为正式验收。

## 2026-11-12：完整能力证据封存与20案例接入通过

当前统一代码为`01ed073ac60d8cdb0456c09ba0e5c1e2ab69213c84b2e3fdb28ebcac6559dd8c`。补修公共`stage_functional_source_closure`同样封存annotations中的typed文件证据；真实5dbe封存失败精确指向stackable能力proof里的外部active_xml，最小回归先RED后GREEN，未放宽`verify_tree`。整库1210项/88.045秒OK（139本机原生依赖skip），日志`.test-temp/common-semantic-closure-final-suite.log`；服务器同版本12/12 native、零skip，`B/common-repair-review/01ed073a-{constraints,workspace,frame,joint,files}-v1/result.json`。原48文件未变，代码包SHA`60e88cccc0c27315bb1c72119b1b387edaa6ec071edb23187bef8ca6b40b1ed0`。

独立runtime `B/runtime-01ed073a`，lock `b3db1502279bb4de2fa2dc593129138a161a916423706d7f324438695cc44561`。真实20兼容案例重绑、逐任务projection、完整165资产/能力来源闭包和递归引用校验均通过：`B/runtime-preparation/active165-compatible20-01ed073a-v1/result.json` SHA`113d2337a65540c1b163075d87e15db55e59ff88b7ebd6d6dd399d17f86f55e8`；catalog `269d486a636d73e9f7635e002af3977623661e6c6fb1d951d136c57af6e85ddb`，annotations `cae7fd6e61ccad1d94bcda03d25730cd61f8a4498138a00d7c9323975f9e6811`，fragment `b472426d1e1643b16321d487e292161767a3482ad602cb23ab4a94cfadea96d2`。这是静态接入/封存通过，仍qualified=false、all26_ready=false、无训练。活动目录指针未改。

剩余6场景数据继续使用同一公共路径。F11a真实源场景诊断用01ed运行，输出`B/runtime-preparation/active165-six-repair-v1/f11a-source-world-01ed-v1`，脚本为原已核对world-v2（SHA d9ba7668...）。真实native compile已完成，后续38.598秒在`open_native_context→snapshot→body_collision_bounds`因完整源oven内plane拒绝`unbounded or unsupported collision geometry`，未到paired-goal/Oracle验证。不得删plane、裁平面或伪造有限bbox通过；root分配仅1名agent(native_speed_sol)只读分析公共bounds消费者与源plane归属，dynamic已停工。6场景全部接入及全26校准/资格仍待完成；不固定维持两个agent。

## 2026-11-12：最终公共依赖、目标与资产语义修复回归

最新统一快照 `5dbe3553df53c5b91cd7125466fadf415082f51e647bbc755865aa7eee80f538`，148源码、257测试文件。整库1209项/80.301秒，OK（139本机原生依赖skip）；日志`.test-temp/common-dependencies-final2-suite.log`。同快照服务器五组原生回归12/12、零skip：constraints4、workspace1、frame3、joint1、files3，收据`B/common-repair-review/5dbe3553-{constraints,workspace,frame,joint,files}-v1/result.json`。原保护48文件实hash一致，代码包SHA`396a4e8b2e43403d7ce24652f1ac03fcf50a6d4bc87cd3fd5db395fe599efffc`。

共同修复：场景/参考帧/导出共用MuJoCo源文件解析，保留include主目录优先与当前文件fallback、完整compiler目录继承、mesh/hfield/texture全部依赖及真实数据；源文件与导出文件分别记录实际SHA，来源证据任意字段/列表顺序不影响结果；保留绝对compiler目录无需source_base的原接口。原生差分与实际D4RL完整闭包均通过。缺失具名区域明确拒绝，不再偷换整物体；关节目标按真实关节绑定处理，别名不改变身份、换真实关节改变身份。资产重绑只在既有来源能力与实际物理字节等价证据成立时合并能力及其provenance，保留共享资源根，不转移旧资格。

交叉审查指出的引用顺序问题已修并回归；此前1194项中的6个关节类型错误、931来源根缺漏和D4RL include错误均保留失败记录。最终12项不是26案例环境资格。20案例仍待用本版重新投影及封存（旧931只18/20投影），6个替换场景仍待原生编译/完整物理和Oracle；全family新校准、资格化及API→原训练尚未完成。按用户最新要求不固定保持两个agent，两名agent已完成当前工作并停止，由root整合后续运行。

## 2026-11-12：公共场景与源约束修复完成合并回归

后续集成中发现的待修项（不属于下述931已通过范围）：真实来源闭包遗漏原项目`.test-temp`内的toolhang源parent XML及F03 cavity证据目录，文件与哈希均存在，按精确来源根补入新runtime锁，不跳过校验。另具名目标区域缺失时原`target_state_name`会默默退回整物体，正在修复为明确拒绝；26真实案例原具名区域均有显式site绑定。首轮局部修复整库1194项出现6个关节目标错误（`.test-temp/common-part-target-final-suite.log`），原因是compiler把关节语义目标也送入site/body解析，仍在修正公共类型分流，不将该轮记为通过、不按family特判。

统一快照 `931219dc1452a13d7dfa05935e9af1a21d498340fd1b60beb2dbf45d5aa985ad`（147源码、251测试文件）已上传原lq15，当前工作源码与此快照一致，原AC/Player/V等48文件再次哈希验证不变。没有family编号分支，没有恢复暂停资产，没有降低物理/Oracle阈值。

- 场景：通过原`workspace_profile`选择显式源场景与固定Panda安装帧，可选`mount_transform`只作用机器人，资产坐标仍为world；参数纳入物理身份及输入来源。支持world固定根，保留旧table默认。源场景材质/几何不为SDK纹理命名假设而改造；完整geometry、mesh顶点/face、hfield数据及安装姿态在实际setup/reset校验，编译结果持久绑定安装收据。
- 约束：修复真实LIBERO装配丢equality、SDK默认参数展开丢source solver参数、源资产导出漏约束，以及带空格标识多实例冲突；核最终模型全部源约束与非零joint参考坐标，不仅核目标涉及的那一条。
- 源参考帧：从锁定XML/includes提取完整固定祖先链，再由MuJoCo测量；实际D4RL旧场景可读，重复compiler按原生逐属性覆盖语义处理。此参考测量不删除任务资产几何，也不冒充任务可达证据。

软件最终回归：1191项，77.467秒，OK（136项因本机原生依赖跳过），日志`.test-temp/common-workspace-constraints-final2-suite.log`。服务器同一快照并行原生回归9/9、零跳过：constraints 4项7.169秒；workspace 1项8.240秒；source frame 3项0.192秒；joint scheduler 1项4.806秒。收据在`B/common-repair-review/931219dc-{constraints,workspace,frame,joint}-v1/result.json`，其中`B=/mnt/local_data/agentic-rsi/yingjixuan/task-generator-common-acceptance-v1`。失败诊断快照/收据保留；不把旧通过结果扩成新代码通过。

仍未完成：6替换案例的合法完整场景数据、26案例最终新目录矩阵/校准/资格化，以及真实API自由提案→环境→原训练链路。20兼容案例目前仅静态绑定通过；没有把它们标记为原生合格。度制源片段与最终弧度环境不一致、无完整tendon依赖保真合同的导出仍明确拒绝，而不是默默改变物理；这不代表所有MJCF变体均已支持。

931隔离runtime已准备完成：`B/runtime-931219dc`，runtime lock `0d45adbf48ec5b3890b77f407d2b1572e566ab02f2cc66859cbb8fe0ad0b6192`，收据 `B/runtime-preparation/931219dc-active165-runtime.json`（SHA `0f30e2444a50491e261a3233a4a699cd00d88387306b47361e423cea62d4b605`）。使用931自身的新版serial helper，不复用旧9dcf helper；165资产指针未动、SDK和原harness哈希一致、bootstrap registry为空。准备脚本首次因未显式加入原main模块路径而在写入前失败，修正启动路径后逐48实hash和actual import root验证通过；没有修改原AC/Player/V。该准备步骤未启动仿真、API或训练。

## 2026-11-12：原子组预约与真实动态 GPU 联合验证

用户要求把新165资产目录与全family联合调度接起来。正式活动目录仍为 `business-preparation/active-catalog.json`：catalog SHA `e0c9ef8a420a6aa35416cef10e91a6dab85f6206d9b334185ef08c468395e04a`，annotations SHA `a25020baf33539edfcbd042176ddd3638eb93291f075382ec7b89fb3b5134ccd`；本轮调度验证没有覆盖或回退此指针。

公共生产冻结 `a826b4d0df8735f742d1f1303fdabf54c04dc84c420dbd08050a7147d4534634`（142源码/246测试，原48文件不变）新增原子组预约：重seed以及calibration的collect/seed在父进程启动前一次保留1parent+4worker的5份scene/CPU/内存和同GPU配额；最多6组占30，轻job只能使用余量，不能32个parent先抢满后退回串行。组内worker借已预约partition，不重复收费；跨GPU借用拒绝，父被杀后child继承group FD保持占用直到实际退出。不同scheduler共享同一budget，实际预约失败会试其它GPU后有heartbeat等待。显存准入按整组5份估计计算。submit/heartbeat/expand异常有取消事件与owned进程树回收，future真正结束才释放其group。1152项软件回归OK（128原生依赖skip），51项最终budget/pool/device/compile针对性回归通过。

真实联合验证已完成：在GPU0、GPU4各实际打开1parent+4child的MuJoCo/EGL渲染和20步物理，第三个排队重组在完成后自动复用GPU4。预约峰值10、已知owned原生进程实测峰值10、每GPU峰5；509次采样，结束scene/CPU/内存/GPU预算全部归零。每组8个原生任务、160个worker物理样本与父场景串行参考完整物理量相等，原始state不变。收据 B/joint-dispatch-review/a826b4d0-native-v3-fixture/joint-three-group-receipt.json，SHA `b2a8ec32eee539fd4e4fc90cf160a8b7d19c41c2161bcf922c988cfa0c35f4f4`；测试1项5.354s、0skip/failure/error。另实际SDK重复source equality保留约束测试已通过。

保留真实失败证据：首fixture没有明确光源/相机，parent的nonuniform RGB断言先失败，尚未进入worker pool；后续EGL清理报错不是根因。同生产a826不变，仅fixture-v3补光源/固定view、保留原RGB和物理断言并用finally关闭renderer、assert前持久保存owned logs，源码SHA `30d2cb2a99cb978730cb3d914eca06645cb384d1f1d4f26931540992e61c50e5`。v1/v2失败目录均保留，未覆写为成功。首次代码包/新fixture上传分别被自动审查要求具体包授权，均在用户明确批准原包原路径后正常执行，未换通道绕过。

这证明公共联合调度的短原生fixture，不是完整seed或全family资格。当前旧26矩阵里6case含暂停的flat_stove/yellow_stove整机（F02、F11a、Mix各source/composition），不可直接复用；20兼容case正在canonical rebind并保留原profile/structure overlay，6case由源几何/真实benchmark关节修复，未删除family或复活暂停资产。全26新目录矩阵、完整新语义校准/qualification、真实API与原训练仍未完成。

## 2026-11-12：公共并行同 seed 完整对照（以下保留串行与并行基准）

用户要求把公共检查内部独立工作并行，而非仅并行不同任务。新统一诊断冻结 `da3c747134a59ff12ef3e8e50a036b630e3aac44eb3fbe219966d20f59191fd6`：142 源码文件、241 测试文件，原 AC/Player/V 等 48 个保护文件逐字节等于 `801abf6493c862b4142816b468e323830834e504`。包 SHA `549f73464bb9380b591da8f0b04f3ac29e436550bbaa543d4306a0e3ac52e4ba` 已在原 lq15/B 验证，未修改 d315 串行快照或其结果。

公共实现为持久 fresh-interpreter worker、跨 condition/source/target 候选的 grouped ordered 调度，以及同一 artifact root 的跨进程 scene/CPU/内存租约。独立候选在独立原生上下文中检查，按原输入顺序选择证据；不按完成先后改变结果。内部 worker 与外层 compile/global/seed/capture/registration 实际子进程共用总 32 场景预算，禁止嵌套倍增；预算不足保留原串行计算，不删候选、不改阈值。4 worker 为本次运行默认，可按机器预算配置，不是任务域限制。完整物理时间序列、必要 stage 前驱、原控制器 push probe 和一次 target hold 保留原父上下文顺序，未把 MuJoCo integration state 冒充全部 SDK latent state。

验证：公共软件回归 1135 项 OK、126 项原生依赖 skip；最终来源/预算接线另有 15 项 targeted 通过。服务器此冻结真实 MuJoCo 3 项差分 0.780s、零 skip/failure/error，覆盖 d315 接触候选分解全字典对照、完整 integration state 不变、实际 fresh worker 正例与中段障碍负例。不同进程争用联合预算、父退出后 child 保留 request owner 与 scene lease 两锁、取消回收、持久初始化复用和慢 group 不阻塞其他 group 均有真实进程测试。

原 F08-source seed1002（原 request SHA `f5473f4095c20f1b7055dcb8ec00d8cc092603cc0fd7dff39493783a854e10f3`）完整并行诊断已结束：**891.565265108s → 307.944035335s，2.8952 倍，耗时减少 65.4603%**，含 worker 初始化。原/新 task、config、seed 完全一致，17 项 required/status/reason 无差异，两版均为真实 `unknown`；不是 unknown 翻绿。新 report SHA `b356f80febdde2eb2d6bab33b63724476a367d4ac7bd486d83e117db7eb9e388`。独立深比较进一步确认：7 个逐条件 raw measurement 完整字典及各自 canonical SHA 全部严格相等，coverage 除证据引用 ID 外完全相等，build/config/seed/task/实际数值及 scope profile 全等。样本计数按 grasp/hang/key_poses/local_path/object_sweep/short_stability/shared_scene 仍为21/17/49/644/2/500/1；原500步 hold 的 physics/goal/control 完整序列相等。逐真实 status 的 claim 合同全部通过；正式 qualification 仍按预期拒绝3项unknown。深比较本地收据为 `.test-temp/f08-da3c-parallel-raw-comparison.json`。

结果目录为 B/necessary-local-review/f08-source1002-da3c7471-parallel4-v1，含 result.json、aggregate-comparison.json、monitor.jsonl、monitor-summary.json 与 parallel-workers 实际源码/PID/任务结果。实际 parent PID30089、worker30274/30308/30309/30310，峰值 5 场景进程≤32，峰 CPU 求和约368.5%，RSS 求和峰7297136KiB（包含共享页，不代表私有内存）。worker 初始化各4.96–5.29s；7783个候选任务，stage_candidates274.660s、target hold3.736s。原始 d315 F04 同 seed 诊断为81.192s、17检查/25局部条件通过，scope合同独立校核通过。

所有本轮结果均 diagnostic_only=true、qualified=false、full_solution_validated=false、formal_cache_written=false；不代表完整任务策略可解，也未完成全 family 新语义校准、qualification、真实提案 API 或原训练。当前不启动其它场景。迁移 lq18 已按用户取消，仅只读查询、未写入；原 lq15 的既有运行目录复用，全部连接遵守直连且不自动回退 VPN。

## 2026-11-12：此前统一验收状态（以下为历史记录）

用户新增执行授权：将固定 GPU 排队改为动态设备派发，空闲 GPU 承接就绪任务，全局仍最多 32 槽；与公共单检查性能优化由两个 GPT-6.1-sol / high agent 并行完成（替换此前 GPT-6-astra / low）。`dynamic_gpu_sol` 负责调度/运行设备绑定及恢复证据，`native_speed_sol` 负责公共检查性能和 F04/F08 完整诊断。原冻结 b26 图暂保留，部署前核对设备归属、缓存身份和已完成结果恢复；验收标准、任务自由度及原 AC/Player/V 不变。

服务器只读复核业务草稿：proposer model=gpt-6.1-sol、reasoning_effort=high，绑定用户既有 private/model.env，端点和 key 均非空（未输出内容）；草稿 api_called=false。本轮真实提案 API 和训练仍须等待实际验收，不把配置存在视为已成功调用。


### 最新正式运行：b26d8cb9 / v12 / 32槽

Oracle范围审计（用户追问后的当前优先事项）：D59/U03明确初步必要条件与局部witness，不要求完整成功演示。当前automatic collector在native_auto传stage_access_continuation，令完整stage的接受依赖同源抓取→携物全路径→释放搜索；native_candidates又据continuation覆盖stage.status并回溯。这是必需check名称之外的实现耦合，可能把局部筛查扩成重求解。两名agent独立审计一致后，按已确认D59/U03开始公共实现纠偏：native_speed_sol负责collector去除全链共同前置并保留真实操作邻域witness，dynamic_gpu_sol负责局部证据scope强合同、校准版本隔离和负例。此为恢复原计划范围的工程纠偏，不新增用户批准记录；不删required检查、不改物理阈值、不把旧unknown记pass。e4ff动态调度/等价优化已通过回归，但新大图暂不切换，先核清是否仍在重复超出计划的强门槛；旧主图/诊断原样保留，用户原总目标仍在执行。


新统一版本 e4ff25286574cc08db30f11c5b74df60240c928d709fe8f4312204df0a9c7d6d 已冻结并上传，132源码文件、48原loop保护文件一致。最终本地整库1069项OK、110原生依赖skip、74.114秒。部署内容为动态GPU调度、原附着sweep等价微优化、实际source approach corridor与完整原路径fallback。未证明困难场景收益的Connect前置实验撤出默认生产，原path_search逐字恢复b26；实验代码和原完整诊断证据单独保留，不削减原候选/标准。真实保存路径微优化33.100→21.905秒，115802样本及返回证据一致；不能推断完整seed同等加速。

隔离服务器runtime已完成，模板68c346bb73165b767d3ebcecf00b0dddddcaee8269e28184de675ebf4cf80b1d。首轮原生回归因两处残留Connect专属断言及一个实验fixture缺失未通过；实验测试完整移独立保存、生产仍保留真实绕障/合法端点隔墙负例。validation-v2在相同冻结e4ff源码上完整原生88项、零skip/failure/error、42.777秒OK（`native-regression-e4ff2528-v2.log`）；部署型goal-bindings仍明确另列。实际模块origins、132源码与48原loop哈希均验证一致，receipt `native-regression-e4ff2528-origins.json`。新图切换待执行。旧b26主图和补槽仍运行，F04/F08两个旧Connect叠加诊断继续跟进；切换计划必须计入保留诊断容量，总场景≤32，不把启动/回归当资格化或训练通过。


新增公共搜索诊断（非正式资格）：原冻结 b26 和正式图保持不变，root 最新只读核查仍为 248 实际 seed pass、1 unknown、205 负例符合预期。公共双向路径搜索保留完整旧搜索回退；root 重跑 8 项路径合同测试全部通过；当前工作区整库软件回归 1043 项 OK（101 项原生依赖相关 skip），73.886s，日志 `/private/tmp/common-path-draft-tests.log`。该轮含 path/native_negative 草稿，source approach 尚为独立 overlay，不是最终叠加快照回归。独立原生测试覆盖合法端点间真实障碍、原负例入口及原保存路径重放；这些局部结果不能代替完整 seed。

叠加 source approach corridor 与公共双向路径草稿的完整 F08-source seed1002 诊断包装器首轮因缺少 measurements 目录退出，保留错误记录；仅修建目录后重试 PID259722，独立目录 `source-approach-review/full-f08-source1002-combined-v2`。输入显式记录 GPU6→空闲GPU0 的诊断路由、全部 overlay 文件哈希、qualified=false，不写正式 cache；原 config/build/seed/物理阈值不变。须跟进实际结果再决定是否冻结新统一版本，不能把单段路径加速当作全流程通过或速度提升。


用户确认后root只读SSH已恢复。最新主图248实际seed pass、1既有物理unknown、205负例符合预期；F06-composition首个1004耗时9788.457s、16项全pass，result SHA839ddd24e35180606102de010b7747a97ee3d4220f1a5d44636e84b9dd666767。F10-composition1002已被主图正常消费，native-result路径及SHA与补槽完全一致；主图消费耗时5.406s仅缓存核验时间，不是完整仿真耗时。补槽余3项仍运行。未返回首seed的配置为F02/F04 composition及F08两配置。仍无完整assemble、资格化、API提案或训练启动。

公共效率诊断继续，冻结b26及主图不动：源码已有candidate.approach_pose，但source approach仅直接home/opened至contact qpos搜索；现由独立CPU诊断比较利用实际预接近姿态的路线，每段保留原IK/碰撞标准及旧RRTfallback。未据此修改阈值或声称正式资格。

运行补槽实证：GPU4的3个源case全部native检查及各20有效seed完成，后续不会再产生该资源native任务。独立公共补槽脚本de77fe35ae7d57ee24e8c4c2853e141c93ad1927e20e1bb4744e750bed0c2324（6契约测试）已执行，PID4085535，plan `native-backfill-plans/1794445342069106584/plan.json`。原主图PID3907562未重启、冻结b26未改，主未来上界28+补最多4≤32，部分目标GPU临时最多5。首补槽F10-composition1002实际pass，native result SHA `f81aae19cfa2dd71da47df3ca0268fcb4b14d2ec782d71792d5af1bd7fa9ac1f`；主checkpoint尚未消费，不计入主图通过数。其余3补槽继续运行。

最近核对主图239实际seed pass、1原短稳unknown、205负例符合预期、无jobfail，尚无完整assemble。两PGID合计23native（主20+补3），并发上界未超。root两次只读SSH请求因自动审批服务Bad Request未执行（非SSH故障或安全风险判定），已请求确认重试；服务器现有任务继续运行，未将此次查询阻断伪装成任务完成。

持续跟进实证：新图全部26global通过，最近176个实际seed pass、1个真实短稳倾倒unknown、37个负例符合预期、无job fail。此前JSON异常的F02-source seed1002已在正式b26入口完整PASS，证据 `native-verification/c52fd8cbdc61ea90a748fc5e82af69e5a88b05c16605ad3050ab89baef7e7f50/result.json`，SHA `61fef30a345d6d601738e973c6496505496931872caa6936ad6f577144cab448`；1003/1004也pass。修正F02组合布局的正式initial_hold证据 `native-verification/32bdbafbe54651ced4d2b65dd10c7085acfa6e757b235c832ab6684621abc4f3/attempt-1/measurements/evidence/5e938a1f8d0cdabbe40ef56dd558bd5ef9fc5fec12ddc8e162cc44268fcaa514.json` 已pass，完整Oracle仍未返回。未知seed1005实际位移.058522m/旋转1.267129rad，排除并续采，不改物理阈值。尚无完整calibration_assemble，不启动qualification/API/训练。

F02-source1002子进程异常已定位为新增release关节证据中的NumPy bool无法JSON封存；公共helper显式返回Python bool，物理判断/阈值不变。NumPy关节及真实MuJoCo带slide背景的完整release证据先RED后GREEN，6项原生release通过；独立审计未发现其它新字段泄漏。

新统一冻结 `b26d8cb9a20b28e03d26895d4f6e112eb76ce83ac629f375e834dd2a00a2833d`，131源码文件、原48保护文件无改动。本地完整1038项OK、99项依赖原生环境明确跳过（73.011秒）；服务器原生78项、零跳过/失败/错误（45.885秒），部署型goal-bindings测试另列未执行。完整回归不是环境资格或训练结果。

新图 `unified-calibration-b26d8cb9-v12-32slots` PID3907562 已启动，矩阵34b3a178d544ea2a61a77087d97527bbdb6ba6b6687db8a90ad1e83bcbd090e1，统一runtime c579333b7780770805d33b94ccd43ca8da9d218da244b7850f17045318921e68，26个case同一catalog/version，8GPU各4槽。使用已修复F02组合布局的v12输入；旧c00自有30进程停止、证据保留，旧pass不转算新版本。当前继续跟进全部校准/资格化；U05/U06仍未完成，真实API和原训练未启动。

### 继续执行：c00c 正式矩阵与保留全部实体的布局修正

主图仍为 `unified-calibration-c00c363a-v11-32slots`（PID3829510），同一冻结 native `c00c363a829a4f37ea28e83a1a51b7e829eb431ab1d6c59ac0b6c11849b76804`。本次最近读取 26 global、180 seed pass、6 unknown、15 负例正确检出；F02-source seed1002 子进程异常，日志根因仍在查，不能记为通过。F03/F04/F06/F08 的部分组合仍待返回，不因运行时间推定不可解。

公共离线布局候选观察已对齐原入口0.5s+完整hold1s；数值失败候选保留证据并恢复状态后继续，未修改物理阈值。26配置CPU布局检查完成，最终只F02组合需要位移，其他25配置引用逐项不变。新布局保留14实体/2目标，原入口seed1002完整1s hold实测PASS：最大位移2.9883e-10m、旋转7.30005e-8rad，旧掉桌问题消除。证据：`runtime-preparation/source-layout-v12b/receipts/d24881bcbd7736f1b713a0b833715e0f88d156fc5226f0de463cf183349ee054.json`。这仅是初态检查，不是完整资格。

v12扩展catalog仅新增2个平移目标profile及2个组合structure，全部旧记录内容不变。准备使用公共partial校准入口独立复验修正scope，另以显式多campaign清单重新组装真实证据；不修改旧checkpoint、不复制enabled或pass标记。汇总层与离线布局工具独立版本，冻结native不变。最终仍须通过完整13-family/26-case统一qualification，之后才运行真实API提案、环境交付和原AC/Player/V。原48保护文件保持不变；U05/U06仍未完成。

### 持续跟进检查点：公共性能修复与释放状态诊断

初态依赖短路实测：同一 F02-composition seed1002 原模型/原入口诊断21.350秒返回initial_hold unknown（旧完整搜索4997.736秒），Oracle collector sentinel未调用；全部7项Oracle明确required/unknown并引用初态失败证据。报告 `debug-tools/initial-gate-c00c-f02/evidence/f6c2dd9e05f1174885c5f3a5daa12f28836ce015e230078ddccda378016fca73.json`，诊断结果SHA `2a9f8acd257ba58e1472138762851748627b84336389ed5422f97f4952f637d8`。这是拒绝路径回归，不是资格化通过。


**已切换实际全矩阵**：c00c 原生完整回归77项通过、0跳过、46.511秒。现运行 `unified-calibration-c00c363a-v11-32slots`，PID **3829510**，同一13-family/26-case/v11矩阵、8GPU×4槽。运行配置 `98c08abb41d4aa18bdac305dc442fad260b50e5d97eceae59956a48f20500a4d`。旧5a23自有27进程已停止，完整证据与替换收据保留；不把旧结果转记新版本。当前仍在跟进真实global/seed/negative返回；U05 qualification与U06自由提案→合格环境→原训练均未完成。


统一合并快照现已冻结为 `c00c363a829a4f37ea28e83a1a51b7e829eb431ab1d6c59ac0b6c11849b76804`（130文件，原48文件未改）。包含公共释放实测终态的整stage重验/组合回溯、所有原候选保留的斜向外接触采样、初态失败时Oracle显式unknown短路和native-once入口。完整本地回归1029项OK、97项环境相关跳过（71.749秒）。隔离服务器运行环境/完整原生回归准备中；5a23旧图继续运行，尚未切换，更未取得U05/U06完成结果。


真实释放局部正例：原 F03 source seed1002 保存场景中，第6个真实抓取候选经原入口携物与原控制器最大开指后通过释放验证；终态误差 1.36363 mm / 0.00170933 rad，4911 个路径/物理样本，目标 placed=True。所有原接触阈值保留。证据 `release-review/b67914c208a1941e/result.json` SHA `7360b2291b73ad217ebad144fd525d440be776b196a6d0a39dde6851625addef`。前5个候选的落地冲击/终态不一致失败原样保留；此局部重放不是正式整个seed验收。F09另找到原正交接触候选遗漏的可行斜向单pad接触，正在公共补充与回归，尚未算完整机制验证通过。

业务公共CLI已补 `native-once`，可让三个worker各自续跑，避免单轮聚合等待造成慢任务屏障；33项业务/异步与17项worker租约回归通过，独立复核无阻断。48个原loop文件保持不变。


当前运行仍为 5a238dd6 全 family 32 槽；最近实际读取为 26 global pass、164 seed pass、7 seed unknown，7 个配置尚未返回首个 seed。未知不计成功。F03 两个 source seed 已返回未知；实测收敛的目标 IK 出现手掌与篮壁约 35–45 mm 穿透。现有“保持抓持直至静置位置”的候选存在不足，正在补充基于实际几何、附着运输及原控制器释放/落稳的公共 witness；不删资产、不改目标、不放宽碰撞阈值。

公共性能快照 `d2ca6fa470400a7cc3e9b1250b5e51ed74d2a7864f0805a556c6efc14109e7cf` 已冻结，原 48 文件未变。包含精确上下文内的运输结果复用和实时惯量批量计算；边界/溢出情况回原标量运算。实际 F04 组合模型完整物理测量约 1.68 倍加速，差分与独立复核通过。完整本地回归 1016 项 OK、90 项依赖环境跳过（72.950 秒）；服务器完整原生回归 70 项通过、零跳过（45.220 秒），包含全部新惯量差分和运输复用检查，实际导入路径已核验。旧图继续运行；等待公共释放修复后再合并部署，避免仅为性能改动重启全部验收。

正式 U05 qualification、自由提案 API→合格 FrozenTask→原训练及新 AC 入库仍未完成。不能用当前局部通过或回归通过替代这些结果。


### 当前修复版本：5a238dd6（最新进展）

外层独立冻结版本现为 `13727583684b8dec4380186a3c73b00fbdad93ab8bfb6e9da510e1c3e2c0d260`（129 文件）；原生算法仍统一使用上述 5a238dd6，32 槽图未因外层改动重启。完整软件回归 1011 项 OK、89 环境跳过（82.119 秒），新增公共启动器 3 项独立进程测试通过。正式启动器在 Linux 实测 45 项回归通过（3.976 秒），实际打印外层 13727583 和原 48 文件验证结果。

部署需明确使用 native Python `-S` 执行该冻结版本的 `runtime_plugins/run_outer.py`，附加只读依赖目录 `/root/codebases/yingjixuan/aspire/.venv-libero/lib/python3.10/site-packages`。原因：原 native venv 的 `.pth` 会预加载旧冻结包，单改 PYTHONPATH 不足；启动器不会执行这些钩子，不改原生环境，也不影响实际 native child 的既有启动方式。此前两次 Linux 尝试因旧模块/缺少显式依赖失败，记录保留；没有在错误版本上调用 API。

失败恢复已补齐并通过真实 SQLite 回归：瞬时执行异常 defer 保留检查点，终止生成失败 skip 并保留真实证据；若 ledger.fail 与 worker skip 之间中断，下一轮在无活跃租约时原子补记 skip，避免永久占满六个任务容量。接入原训练的绑定脚本已准备，仍要求 U05 实际完整 qualification pass 后执行，不用测试 fixture 代替。

补充实测：Mix-composition seed1002 已从同一正式入口整体 pass，182.09 秒；短稳原控制 action `[0×7,+1]`，最大位移 1.97273 mm、旋转 0.005667 rad，保留原阈值。证据 `native-verification/bf70f576a6ced1501a161eb38e4c2fdeac940f3575c295301492dc9d1b3077ca/result.json`（SHA `013a035d2a66fb9335ecea3649b1f458f1b0ba61f636e2e703f96d9ad7d8867c`）。最近读取 25 global / 32 seed pass，其余待返回。

U06 外层闭环实现已完成待实际运行：真实两配置公共校准消费者、候选硬域内初态变体、完成证据重新组装提升、当前 catalog/policy 版本读取、任务唤醒后的重新编译；可恢复 pending 延迟续跑且释放场景，终止生成失败保留证据并 skip，不标永久不支持。API/CLI 恢复从哈希验证的请求读取候选模式，付费调用前校验。全软件回归 **1009 项 OK，89 项原生环境明确跳过，72.766 秒**；正在独立复审外层接口。此进展不表示真实 API、FrozenTask 交付或训练已完成。

f7c 全 26 配置 global 已通过；已读 105 个实际 seed pass、6 个 unknown，剩余仍待结果。F02 的倾倒及 F09 组合源接触碰撞是实际未证实结果，保持 unknown 并续采。Mix 检出公共短稳控制缺陷：仅按当前放置条件打开夹爪，释放了同一完整阶段要求持有的另一物体。已改为按实际同阶段条件决定原夹爪控制，未来阶段不混入；不变更物理阈值、资产或任务域。

新统一代码 `5a238dd6400e8f13e9858e08f6af202a953696fdf33b34f1b955459a78d1c995` 已上传并绑定 v11；原生回归 69 项通过、零跳过（44.279 秒）。当前全矩阵 32 槽进程 PID **3638066**，目录 `unified-calibration-5a238dd6-v11-32slots`，配置 `0704ec1d8d4668c6a5341770c1b4a0a2efaa33b727e49f1612e51087026d1f6c`。旧 f7c 自有 29 进程已停止、证据保留（最后 26 global、113 seed pass、7 seed unknown、43 个预期负例检出）。新版本目前 26 compile 已返回 pass，global/seed 待结果；旧版本成功不转记新版本。保护的原 AC/Player/V 48 文件全部未变。本地当前回归 992 项、89 环境跳过、72.806 秒 OK；此为软件回归，不能算真实训练成功。

U06 审计发现待校准队列缺少消费/唤醒。公共修复在并行实施：显式候选解析模式保留原语义/硬域，持久化校准依赖及租约，等待任务不忙轮询，真实提升后重新编译；业务校准与正常生成共享最多 3 个场景。真实两配置校准消费者仍在实现，后续正式 API→环境→原训练仍未完成。

### 最新运行：f7cbb119（覆盖下方旧版本运行信息）

公共搜索顺序修复保留全部候选：机制访问按类别及几何部件公平轮转；完整目标与源抓取采用渐进组合，每个已测组合只检一次，耗尽前不缩小搜索域。973 项本地回归 OK（88 项明确跳过、72.955 秒）；冻结版本 `f7cbb1192038d348a36bdeeb69c989692fc0306395faf55f98b253690aad6906` 的服务器原生回归 **68 项通过、零跳过**（46.012 秒）。

当前全矩阵 32 槽进程 **3584683**，输出 `unified-calibration-f7cbb119-v11-32slots`，运行配置 `3e16c9df2026aa5b7a2d6913c84a197dededeb67a3d5830d0f48fdcd64196853`。上一 abe 图停止时全 26 global/32 seed 通过，其余 seed 未完成；旧图自有 33 进程停止、证据保留。当前 U05 持续验收；U06 自由提案、15-seed 正式交付及原训练尚未开始，不把启动或局部通过当完成。

### 最新运行切换：abe03147

公共几何引导附着路径已补充：依据实际被持物体碰撞包络与本体轴，从目标构造经同一附着扫掠验证的局部通道，再用原有单向路径搜索连接源状态；不添加 family 分支、不改阈值或目标。真实保存场景与负例回归 4 项通过（11.499 秒），独立代码审查无阻断。最终冻结 `abe03147149f35ee5d120b9c68e3b9f1e3264b6b57382c07b270dba91aeff628` 的正式原生回归 67 项通过、零跳过（45.235 秒），包含原候选目标的位置/旋转误差断言。

新全矩阵进程 PID **3546282**，输出 `unified-calibration-abe03147-v11-32slots`；仍为同一 v11/13-family/26-case/32-slot 矩阵。旧 0f68 自有 33 进程停止、全部证据保留；最后已读结果为全 26 global 通过、28 seed 通过，仅涵盖 11/26 配置，其余未返回仍 pending，不能计为通过。当前 U05/U06 未完成，训练和 AC 入库仍未启动。

U05 进行中，U06 尚未启动；没有新的生产合格 FrozenTask、正式训练或 AC 入库。全 13 family 使用同一公共实现，离线容量为 8 GPU × 4 = 32 槽。b4be 旧快照已实际持续收集超过 900 项检查；job 完成不等于环境通过，未知 seed 保留未知。旧图主要暴露公共抓取候选、目标回溯、附着路径和机制接触搜索不足，未据此收窄任务域。

公共修复已冻结为 `0f68ffe568ffcbc74d5248a79ef8cb2c4902c1893fb56b3d99b2fe69589fcfd1`，将绑定完整 v11 矩阵统一复验：保留所有源资产/背景/候选，补充碰撞包络内抓取位置、源坐标系机制接触倾角与实际夹爪开度、无向功能轴候选、完整共享目标回溯及源抓取缓存、实际附着姿态碰撞与残差精化、原碰撞标准下的绕障路径和原控制器推移。没有 family 专用生成代码，没有降低检查阈值。

本地回归 968 项、86 项环境相关跳过，72.539 秒 OK；随后双向轴相关 26 项定向测试通过。原生新回归和真实保存场景重放已分别证明多项局部改进，但不能替代正式全矩阵资格化。新统一运行环境已建立，66 项正式原生回归通过、零跳过（24.344 秒）；部署型 goal-bindings 测试单列未执行。v11 runtime 绑定完成，新全矩阵 32 槽进程 PID 3512828 已启动，输出目录 `unified-calibration-0f68-v11-32slots`。旧 b4be 进程及其 5 个子进程已停止，结果完整保留。校准、验收及 U06 结果仍须继续跟进。

原 AC/Player/V 48 个受保护文件本地及服务器哈希全部一致。下方含此前检查点与暂停记录，其中“当前/未开始”只描述当时状态，不覆盖本节。

---

## 2026-11-11：按用户最新授权恢复公共模块实现

2026-11-12 持续验收：72c1共同快照实际26/26 compile、26/26 prepare、13/13 scope准备通过；日志实测job重叠峰32。全矩阵物理/Oracle校准仍未通过，U05未完成、U06真实提案与训练尚未启动。当前公共修复包括完整批次续采与全部已观测seed隔离、夹爪内部张开保持、关节真实moving body、同一抓持的后续可达性回溯、实际支撑面轴向候选、来源采样四元数/fixture区域yaw导入，以及保留全部实体的组合布局搜索。所有新数据须重新编译/复验，旧结果不转算新版本成功。原48个AC/Player/V文件服务器hash均未变。

2026-11-12 并行容量更新：用户明确将离线校准/验收容量提高为32槽，按8张GPU各4槽配置；已经实际启动全13类/26配置的共同校准进程。槽位是并发上限，不等同任意时刻32个活跃场景；依赖就绪后调度。后续统一修复快照继续使用32槽及交错GPU分配。业务propose每批3个、原AC/Player/V并发及算法均保持原约定。当前仍未取得全矩阵合格或训练验收结论。

用户明确授权按v1.2恢复，两个gpt-6-astra low agent并行承担公共生成/编译与环境验证，root承担公共队列、验收调度与集成。此状态覆盖下文历史暂停记录。D68禁止擅自收窄自由度，AC/Player/V保持不变。先完成U01–U04全family公共实现，再启动U05统一并行验收。

当前：公共合同/编译/Oracle/报告已有局部修改及测试；真实全量资产、背景与几何数据、公共native集成及统一验收入口仍在补齐。lq已重新连通。离线测试通过不能计为全family适配或仿真通过；U01–U04未勾完成，U05/U06未开始。验收调度已有同family并发、依赖隔离和版本化续跑基础测试；worker已支持seed检查发现全局缺校准时释放资源，不将其伪装成普通seed未知。生产API调用使用既有私有配置，不输出密钥。


公共模块集成更新：用户批准的19份统一资产/config JSON已上传既定测试目录并核验全部文件哈希；后续源场景投影由已批准代码从服务器现有benchmark生成，未把旧F01校准扩大解释。26个source/composition测试配置覆盖13类、32种真实来源资产，属于配置矩阵，不是26个已合格环境。

统一CLI已包含calibrate、prepare-acceptance、acceptance；共享资源调度、20候选seed、15保留seed、30次初始/重开采集、原注册器及冻结接口已连接。校准到生产的桥接重新核验scope证据、保留profile哈希并排除校准/留出评测seed；桥接仍待完整集成审查，不表示已产生生产任务。

公共实际MuJoCo集成：原Panda入口、RGB、无副作用状态观察、原控制器短探针已有通过记录。最新5760公共三物体测试中两个support和短时稳定性通过，部分IK/局部路径及附着运输仍unknown。通用前驱stage状态、附着物碰撞、precision采样和push输入已实现并有局部测试；完整原入口覆盖及负例控制仍在补齐。未知不记为通过，也不改成产品自由度限制。

当前没有新全family资格化通过、训练启动或AC入库；U01–U04仍在进行，U05/U06未开始。两个agent继续按公共验证模块并行实现，原AC/Player/V受保护路径diff仍为空。


最新稳定本地回归：894项、54项显式跳过，70.018秒，整体OK（不代表跳过的native测试通过）。实际服务器CPU来源装配得到32资产/26配置，投影全部仅pending_calibration。磁盘检查发现根分区已满；新验收artifact root设为`/mnt/local_data/agentic-rsi/yingjixuan/task-generator-common-acceptance-v1`（当时602GB余量），只复制已批准代码与19JSON，旧目录/结果未删除或搬迁，原runtime绝对锁不迁移而在新root重建。

已去掉校准的全局屏障：真实校准通过的scope可先验收，其余在完整13-family矩阵中保持pending。反例与重开种子隔离、跨新SQLite的两批seed日志恢复均已修复；无新的任务自由度限制。

---

## 2026-11-11：当前暂停，仅修订计划

用户已停止开发和实验。本轮只读审查代码、修订implement plan/execution plan和文档规格；两位agent仅并行只读审查文档，未恢复代码开发，未新增上传、仿真或生产模型调用。新版U01–U04先完成全family公共实现，再由U05用同一程序并行验收全部family，U06再验业务/原loop/先验。审查和family限制详见unified-implementation-audit.md、family-boundary-audit.md。

用户新增明确决定D67：Mix可以有来源依据地合理组合/增减步骤。运行代码/schema/prompt尚未同步此变更；文档更新不表示实现完成。背景/干扰物和同类多目标的额外限制也尚未修复。

计划v1.2补入D68：禁止未经用户批准收窄任何实现层的任务自由度，数量/变化参考benchmark给可配置范围；实现缺口不能变产品边界。execution-plan §0.3–0.4已明确公共模块、校准、seed、注册重开、模型链、先验/A-B的并行单位与依赖，并取消隐性的全类别首轮等待。以上仅是文档修订，尚未运行相应实现或验收。

---

## 2026-11-11：全部 family 适配审计与执行偏差更正

**全部 F 完整适配尚未完成。所有 family 的生产资格化、实际训练、AC 最终入库均尚未完成；不能把目录中有 family、离线测试通过或历史单项实验通过称为完成适配。** 以下记录优先于文末历史检查点。

| Family | 已有实际证据的范围 | 尚缺 |
|---|---|---|
| F01 抓取抬升 | 仅同源立方体范围完成 verifier 校准；生产 20/20 候选 seed 必要检查通过，均匀选定 15，最终注册/初始采集/独立重开已完成 | 最后证据绑定封装失败，尚无 FrozenTask/正式交付/训练；不代表任意 F01 资产可用 |
| F02 支撑放置、F03 开放容器收纳 | 来源配置的历史真实抓取/搬运/放下局部动态 witness 与物理检查通过 | 新统一入口实际回归、对应范围校准、生产 seed 筛选与交付 |
| F04 堆叠 | 历史独立实验有真实动作和两个不同初态候选通过；保留早期关节越限失败 | 新统一入口实际回归、校准与生产交付 |
| F05 推移 | 实际动作、原 Player 入口与物理检查已有；最新候选未到目标区域，仍为 unknown | 有依据的可见任务目标、必要 Oracle 证据、校准与生产交付 |
| F06/F07/F08 插接／穿环／悬挂 | 来源资产、几何与目标检测正反例已有实际检查 | 必要操作姿态/局部空间 Oracle、统一流水线及校准/交付 |
| F09/F10/F11a/F11b 滑动／铰链／旋钮／拨杆 | 来源绑定、目标状态与正反例/重开检查已有 | 必要操作姿态/局部空间 Oracle、统一流水线及校准/交付 |
| Mix | 原来源部分组合的目标/历史状态检测已检查 | 组成阶段相容性、统一流水线及校准/交付 |

**统一架构状态：** common config、目标历史内核、编译子进程协议、seed sampler、冻结/队列/原 loop 连接已有代码。新的通用 serial compiler 尚未进行服务器实测回归；统一 Oracle registry 仅完成协议与 unknown 边界的离线检查，共用动作 primitives 和统一 verifier 编排尚未完成。F02/F03 独立旧源码包未上传，不作为最终架构交付；新 namespace 数据避免覆盖/继承 F01 的 profile。registry 登记不等于已经支持某 family。

**与 implement plan 的偏差：** 目标和已确认约束仍沿用原计划，执行却过度集中 F01 的深度校准/证据恢复，并形成了若干独立实验脚本；尚未先完成各 family 在统一流程下的必要适配。E05/G2、E06、E09/G3、先验与留出 A/B 均不得标为整体完成。完整成功演示不是计划规定的每 seed Oracle 门槛，不得以额外专家解算替代必要条件/局部 witness 检查。

纠正顺序：先收敛单一 compiler/verifier/worker 入口，family 差异只保留数据、语义检查和必要 Oracle strategy；逐项列出全部 family 的实际支持/缺失项并在同一入口并行回归；随后按原 E/G 门完成生产 seed/交付与原 AC–Player–V 验收。F01 已完成的实际证据保持不变，证据封装修复不冒充其他 family 的进展。此次追问后没有新上传、仿真或模型调用。

---

# 当前恢复检查点（2026-11-11）

仍为部分实现；**真实 Player 训练未启动，新增 AC 入库 0，生产资格化任务 0**。原 main 基线为 `801abf6493c862b4142816b468e323830834e504`；48 个受保护 AC/Player/V/注册器文件刚重新核对未变。

- “抓取并抬升（F01）”是 task family 编号。目前两个校准配置使用同一个实际源立方体、两个不同布局，各 20 seeds，不是完整三提案生产批次。
- 最终锁源正式报告 v2c 共 42/42 pass：40 个 seed 各 14 个必要检查通过，两个配置各 4 个全局检查通过；945 个证据引用、0 diagnostics。实际原 Player 入口的 8 维关节控制、10 步静置和独立重开均已纳入；旧 wrapper/v1 记录保持原作用域，未冒充正式入口。
- 34 个已实际执行的独立反例完成来源与结论复核：每配置 17 类。物理故障/错误配置/目标/RGB/重开漂移被检出；有限 IK、路径和抓持搜索未命中保持 unknown，不能据此判任务无解。
- 独立审查发现的 NumPy 运行环境授权缺少 prefix 绑定已修复；先用不同环境但相同解释器字节的反例复现，再通过 13 项相关检查。完整最近回归为修复前 623 项、35 项显式跳过；不把局部新检查称作新全库回归。
- 锁源 CPU 校准汇总已在服务器通过（40 seed＋2 global＋34 反例）。同源立方体、固定 Panda、实际 41 字段模型 `3155bc55…` 范围内的 verifier profile 已显式放行；针对新启用 profile 哈希重跑证据汇总也通过。当前生产资格化任务仍为 0。
- 两路后续实现继续并行：生产仿真三项 callbacks 和独立测量入口已实现并完成定向检查，正在准备实际运行；原训练宿主已找到并完成 CPU 锁定（实际配置 gpt-6-astra/high），正在核对冻结代码与原 main 的导入边界。原 BranchStore.start 只准备交接，不等于模型 Player 已运行。
- 实测桌面/立方体几何、对应编译源记录、全部目标/运行 profile 绑定的资产目录 v3 已实际通过；仅当前单立方体 F01 为 ready，其他 family 为 candidate。生成器输入绑定 probe 通过，未声称是一个新提案。
- SSH 已通过只绑定 Wi-Fi 网卡的连接恢复，系统 VPN/路由设置未改。
- 仍需：新生产构建与最终 15 个合格 seeds/注册重开/冻结、原 loop 真实训练验收；完整三 family API 批次、其余 family、130 条先验和 26 条留出 A/B 尚未完成。

详细版本和可恢复证据见工作区 `.superpowers/sdd/execution-plan/progress.md`、`lift-bad-control-report-progress.md`。私有 Oracle 轨迹、native XML/资产清单及校准记录不加入 proposer/Player 输入；原 loop 本轮任务指令和其自身工具观察按已有协议处理。

---

以下为较早检查点，数字与待办以以上当前记录为准。

# 实施进度（2026-11-10）

基线：新 clone 的 GitHub Wzz-D/RoboL2L main `801abf6493c862b4142816b468e323830834e504`。本地与服务器均使用独立 `task-proposer-generator-v1` 分支，原服务器工作区未改。当前仍是**部分实现**，不是完整外层系统或训练验收通过。

## 已实现并测试

- 四段完整 prompt、版本化合同、按输出依赖裁剪 schema、生产/example-only 隔离、重复 JSON key/非有限数拒绝。
- coverage → propose → review → resolve 的持久请求链及 CLI；请求绑定、重复响应幂等、确定性拒绝不能被模型审核覆盖；已解析配置只到 `awaiting_compile`。
- 资产/结构/具名部件/角色/目标图引用及配置参数域校验；源别名、实体/条件重命名和精确数值规范化的两阶段身份；未解析布局不硬判完全重复。
- 原 loop 的只读结果映射和持久证据序号；最终 admission 才覆盖，Mix 独立覆盖；未入库 AC 摘要保留，canonical guided 缺失不冒充零分或最后一轮。
- 确定性 3 个不同 family 调度；成功率优先；同条件同视角后续响应达到 14/15 才关闭成功率缺口，更晚失败重开。
- SQLite 原子三项预留、未交付≤6、外部 worker≤3、租约恢复与迟到结果拒绝、独立 skip 和工作块让出。
- 可恢复 seed 工作块：排除评测 ID、整块完成后均匀随机保留15、不足续采、unknown换样，绑定配置和检查报告。最终状态/注册重开冻结仍待接入。
- 13 类与130个 LIBERO 参考任务的机器目录、来源去重；MJCF 依赖打包/命名空间适配和原生编译字段对照。目录仍按实际能力标 candidate_only。
- 目标历史内核：同时终态、累计完成、来源顺序事件、reset/query 语义；推移过程监测需要实际非抓取接触并拒绝抬起/抓起绕过。原生逐类 leaf/部件绑定仍待实现。
- 环境 verifier 三值聚合、原生物理必要条件、独立 MjData 的 IK 与离散局部扫掠。它们还不能组成完整分 family Oracle，也不自动启用 profile。

## 已实际运行的仿真与回归

- G1 更新后复测：3/3，GPU3，91.279秒。原入口新进程发现、真实 RGB、原注册器15个seed初始化与独立重开成功。
- 更新后的 Milk MJCF 导入：MuJoCo3.3.0 的35个编译字段全部一致，仅证明所列资产字段。
- 4项真实 MuJoCo 物理故障测试通过：深穿透、状态非有限、缺碰撞体、越限、非法惯量与缺绑定均覆盖。
- 实际生成的 Panda 场景20个seed物理测量通过采集测试（58.932秒）：均有限、质量/惯量合法、碰撞体存在、无旋转关节越限；最大穿透约0.025毫米，短时静置目标位移约0.11毫米。**只是测量，不是G2校准通过，profile仍禁用。**
- 4项真实 MuJoCo IK/局部路径测试通过：搜索未命中、终点碰撞和中途碰撞均不伪判有解。
- 真实 Panda 的位姿 IK 与短路径测试通过（7.601秒），原场景状态/时间不变；不含携物扫掠或完整任务解算。
- 整库回归345项通过，16项依赖/原生环境检查显式跳过（71.059秒）；此后新增原生检查分别执行，不能用本机skip代替服务器仿真。Mac使用真实临时目录避免原Player对`/var`符号链接的合法拒绝，未修改其规则。
- 原 `BranchStore.start` 在真实注册的15-seed环境上准备baseline交接成功，重试幂等（1.489秒）；未调用模型或执行Player。
- 48个受保护文件哈希检查未变，AC、Player、V和原注册工具保持基线内容。

证据摘要见[implementation-checkpoint.json](acceptance/implementation-checkpoint.json)。原始私有场景状态和测试日志保存在实施工作区的`.superpowers/sdd/execution-plan/evidence`及服务器`.test-temp/acceptance-g1-v9`，不进入Player或proposer输入。

后续外层回归108项通过；已补充可再现代码快照与哈希检查，避免后续开发改变已冻结任务的执行代码。真实冻结运行目录14项原生测试通过（158.083秒），另有1项导入来源/无字节码写入检查通过；仍不是完整family Oracle资格。

## 尚未完成

E01–E12整体未完成。主要剩余：完整确定性配置编译与逐类原生目标绑定；全部来源的资产/affordance资料与兼容组合；13类Oracle及26任务校准/坏例；最终15-seed bundle冻结和原loop正式交付；五块输入的原子投影与完整外部coordinator；真实模型调用冒烟；版本化先验、holdout与A/B；G2–G5完整验收。

**训练尚未启动，新增AC入库为0。** 原入口交接兼容测试只准备handoff，不构成合格任务正式交付或Player已运行。必须先有真实verifier合格的15个冻结seed和交付包，再启动现有AC–Player–V loop。没有切换训练协议。

## 2026-11-11 多 agent 恢复检查点

- 外部 API 已完成真实连接、两个公开信息的 F01 校准提案及两个对应 resolved config；不把模型结果当环境资格。内部资产哈希/路径/测量仅在服务器绑定。
- 原生 F01–F11b 的各类绑定实现正在补齐；F04/F05 堆叠/推移和 F06/F07/F08 几何区分已有离线测试，实际校准尚未完成。Mix 仍待整合。不把 candidate_only 标为 enabled。
- 统一 qualification、冻结/交付、外部 coordinator、版本化先验和 A/B 记账已有代码及离线测试；新增可恢复 worker 串起真实编译/检查/20-seed 工作块/冻结回调，全部3个全局租约，迟到写入被拒绝。生产 native 回调与实际合格交付仍待完成。
- 最近实现方全库回归：458项通过、30项原生/依赖检查显式跳过，82.026秒。独立审查发现终态保存/释放租约间 crash 缺口，已修复并跑36项定向测试，正在复审；不能用本机 skip 代替服务器仿真。
- 携物扫掠9项初测后经独立审查补强：夹爪必须绑定同一原生运动链，正间隙 margin 接触不能当实际触碰。两个误接受负例 RED 后修复，真实 MuJoCo 的7项携物+4项IK共11项通过，0.206秒；仍明确只是离散携物碰撞 witness，不证明动态抓取。
- 两个 API 配置的真实 MuJoCo 环境已编译并 reset、渲染 RGB、检查目标查询不改变状态、导出模型。立方体重试只增加精确生成依赖目录白名单，未放宽碰撞/物理阈值。
- 两个场景均已观察到真实动作下抓取/抬升/保持目标；抓取轨迹仅是私有校准 witness。新一轮加入实际双侧表面接触/力、全部物理检查和动作/控制器证据的复测进行中。20-seed校准、已知坏例、生产 profile、15-seed正式交付与训练均未完成。

训练仍未启动，新增 AC 入库仍为0；AC/Player/V原48个受保护文件哈希未变。

2026-11-11 实测更新：冻结代码三路并行完成首批40个F01校准seed，cube20pass，cream10pass/10unknown；同配置续采cream30个，18pass/12unknown，全部结果保留。这里pass是校准cap下的动态目标/接触/物理观测，尚非资格。额外独立路径复查seed1001：cube160个接近/下降局部段和携物抬升均pass；cream携物段pass，但65个下降段因原生关节限位返回unknown，仍不能放行。没有放宽限位，cream资产/配置继续候选。受保护AC/Player/V仍未修改，训练未启动。

2026-11-11 最新callback实测：真实冻结新进程编译通过，包含导入来源与全模型字段证据；重试返回相同工件且无新增scene/attempt。此测试明确qualified=false、service_acceptance=false，不能替代完整三任务服务与训练验收。最新全库484通过、30显式跳过。新增API立方体空间变化任务已真实编译与单seed动态/物理联合检查通过，路径/20seed校准尚待完成。

2026-11-11 继续实施更新：F01横向变化候选已通过严格v2 build/config/profile/runtime绑定的实际动态检查与连续160段接近/下降、携物局部路径；同seed的1个抬升夹持正例和3个错误目标状态通过query/reset原生检查（1test9.929s）。F09/F10/F11a/F11b共16状态fresh replay通过（34.740s）；原stove+moka Mix另4状态fresh replay通过（11.655s，保留原frypan背景）。它们证明目标绑定/历史行为，不是全family Oracle或训练资格。

通用native字段比较已由35增至41，旧35字段工件保留历史作用域，未自动升级。动态weld group全零质量/惯量的真实falsePASS已修复，并保护合法空root/焊接子体/静态0质量；真实CPU physics5/5通过(.108s)。最近完整绿检查点509测试/32跳过；随后515测试快照出现3个正在实现的Stack新接口缺失错误，不能宣称当前最终整库全绿。待并行实现定型后重新全库验收。正式校准必须新冻结代码/运行环境，旧证据不冒充新检查器结果。

## 2026-11-12 用户授权的资产目录正式接入

去重并暂缓两种炉具后165项已接入主线程实际业务目录、proposer快照与generator绑定入口。139项新增资产用da3c公共代码重测全通过。详见 docs/results/2026-11-12-asset-catalog-integration.md。AC/Player/V不变，完整训练验收仍未完成。
