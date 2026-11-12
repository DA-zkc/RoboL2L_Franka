# 原六任务：一秒静置与初始化微抖修订复验

本轮由用户明确批准，目标是检验公共初始化检查是否能区分可忽略的数值接触抖动与真实失稳。不是把六份配置人为修到通过，也不是新一轮人工任务设计。

## 修改范围

- `task_generator/native_protocol.py`：明确20 Hz控制、20步初始化静置（1秒）。使用原适配器的现有参数，不修改原AC/Player/V及SDK。
- `task_generator/physics.py`：初始化协议显式允许 bounded_pose_jitter。整段1秒观察的每个物体位移不超过0.5 mm、旋转不超过0.5°时，有限的瞬时速度超限不单独导致拒绝。
- 原位置/角度安全上限和逐步碰撞、关节、有限性检查继续执行。较大持续摇晃不适用微抖例外。释放与目标稳定性仍使用原速度判据。
- 0.5 mm / 0.5°是依据之前cereal约0.2 mm / 0.1°观测选取的工程初值；不表示已完成覆盖全部资产与精密操作的生产校准，也不证明任意微抖都不影响操作。

## 检验方法

同一套公共生成器与verifier；原六配置、对象、目标、布局、源资产均不变。新冻结公共代码 `30ed291fe5ca813f6f634e8216a4c4352892a8d5c2362021c1d31b141dfeb5cc`，基于旧`3712111d7236`仅修改上述两模块。输入仍是此前agent模拟提案及生成配置，不是恢复后的API调用。

服务器目录：`/mnt/local_data/agentic-rsi/yingjixuan/task-generator-common-acceptance-v1/model-six-v1/run-initial-hold-v1`。

六任务都重新走公共构建；能构建并通过全局检查的任务再检查固定seed 1002–1021。32场景动态GPU调度、重检查4子进程；该轮不盲目自动补seed。通过数≥15才可随机保留15个候选，正式校准与重放准入仍另外需要，不能直接训练。

## 已完成的证据

- 新测试首先复现旧判据拒绝有限小幅抖动，修订后通过；倒下、掉落、中途大位移、非有限速度、释放检查不放宽等反例保持拒绝。
- 本地完整1242项测试OK，148项原生依赖跳过。第一次默认macOS临时目录因`/var`符号链接产生1失败/3错误，`TMPDIR=/private/tmp`全量复跑通过；未改动Player。
- 旧物理样本重算仅作为判据诊断：F03和F11b各20个都满足新位姿判据，F02全部20个仍不满足；不是新仿真通过率。
- 新仿真seed1002实际initial_time为1.0000000000000007秒，随后500个2 ms观测，确认一秒静置真正生效。

## 实际复验结果

本轮已结束：六任务重新构建；五个成功构建的任务各检查20个相同seed，共100次。F07仍被原`fixed_to`对动态对象不支持的公共绑定检查拒绝，没有进入seed阶段。

| 任务 | 旧初始化通过 | 新初始化通过 | 新完整环境检查通过 | 未通过原因 |
|---|---:|---:|---:|---|
| F01 / b1-1 | 20/20 | 20/20 | 20/20 | 无 |
| F02 / b1-2 | 0/20 | 0/20 | 0/20 | 20个initial_hold_stability unknown：实际晃动仍超判据 |
| F03 / b1-3 | 2/20 | 20/20 | 0/20 | 20个Oracle grasp/key_poses/local_path unknown |
| F09 / b2-2 | 20/20 | 20/20 | 20/20 | 无 |
| F11b / b2-3 | 2/20 | 20/20 | 20/20 | 无 |
| F07 / b2-1 | 未进入 | 未进入 | 未进入 | 动态ring对象声明fixed_to，当前公共绑定不支持 |

F03初始化误拒已消除，但这不代表其抓取/路径可行性已证实。unknown表示检查器没有得到充分证据，不等于任务已证明无解。F11b完整检查从2/20提高到20/20。三项通过任务各随机保留15个seed；正式qualification仍为false，未启动训练，未自动追加采样。

本地摘要：`.test-temp/agent-proposer-six-v1/initial-hold-recheck-summary.json`。服务器完整result.json SHA256：`ead4d0c5f52394968c2691f61ea7016ad330d816bdd6c15857101e73bfba83ac`；seeds-1.json SHA256：`513663ab8c6f96d22ff22d2aeb2bb412594cad2df37109be1360e350dbf20c7b`。

### 本机首次测试的路径环境问题（复跑已通过）

首次失败/错误为：

- `RuntimeCatalogScopeTests.test_workspace_xml_closure_binds_includes_and_meshes_to_profile_evidence`
- `PromptStaging.test_coordinator_then_worker_freezes_new_campaign_once`
- `PromptStaging.test_worker_and_coordinator_share_terminal_rule_without_per_mode_cap`
- `SkillLibraryTests.test_explicit_source_is_copied_once_and_inherited_from_snapshot`

它们受到macOS默认`/var`→`/private/var`临时目录路径的符号链接/路径比较影响。使用真实`/private/tmp`重跑整个测试集后均通过，未为测试放宽路径安全规则。
