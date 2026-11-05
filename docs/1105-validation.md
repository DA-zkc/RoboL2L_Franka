# 1105 A2A 本地验收依据

这是软件实现与接口验收，不是实际模型能力、物理任务成功率或跨任务经验增益报告。模型响应、注册收据与执行结果在测试里明确是合成数据。真实模型调用、原生 TG 构建/注册和实验仍由现有宿主完成。

## 需求与证据映射

| 需求 | 实现 | 验证 |
|---|---|---|
| 保留 A2B，当前启用 A2A | docs/archive/1105-a2b.md；loop.py 只接受 scheme=A2A | 旧流程完整 Markdown 已检查；CLI 没有 next-task / A2B 开关 |
| 同一个 T，纯 P 一次 | BranchStore.verify ADJUST 直接请求 AC；PlayerAdapter.reuse_baseline 只复用封存契约 | test_tie_revises_same_family_reusing_original_baseline；真实 Player 两轮集成 |
| 父经验 + 前轮 guided + 原始 P | AC request 的父 hash 与三个必需证据引用 | test_ac_revision_must_bind_parent_and_three_inputs |
| 最多五轮、严格改善才入库 | verifier.compare 与 MAX_ROUNDS=5 | 五轮拒绝/第五轮接受/相等/双方预算耗尽/中断测试 |
| T 为 15-seed 同类型同物品族 | task_family.py；build_family.md | test_task_family 的数量、重复、类型/目标/资产改变、位姿越界和收据绑定反例 |
| 每次入库触发 C | admission、accepted、meta_jobs 同事务 | test_acceptance_atomically_queues_one_coach_job；失败保持 admission/pending |
| C 整理旧 Meta 与新 AC | outer.submit_coach；不可变文档与版本 | 第二次入库读取父 Meta；移除来源/文档缺理由会拒绝；重复回执不重复发布 |
| 复用实际 TG prompt/输入输出 | a7e1fef 三阶段模板与原样 curriculum_contracts.py | 来源与 SHA-256 清单；上游校验器字节比较一致；引用/目标/资格校验测试 |
| Meta 到 TG，再选择停止/新族 | tg_index / tg_ready / submit_tg / deliver_family | STOP、WAITING、选择构建、原始 source 保持、新族一次 baseline、交付中断恢复 |
| 整体组合与输入隔离 | 原 PlayerAdapter + 实际状态机 + 模型/执行器测试替身 | test_real_adapter_acceptance_meta_tg_and_next_family_baseline：2 对 1 学习迭代→接受→C→Meta→TG 三阶段→新族实际 Player 账本；新纯 P 无 PRIVATE_META/PRIVATE_AUDIT/旧 guidance |
| 原 Player 保留 | player/ 与原五份 AC prompt | 对 main f98f603 archive 共 19 个文件逐字节比较一致 |
| 可核对面板 | dashboards/1105-loop.html | 浏览器检查总图、15 步播放、A2A 相等修订、TG STOP/WAITING、seed 控件、核对清单；无脚本控制台错误；65 个 DOM IDs 唯一，全部本地链接存在 |

## 运行方式与限制

最终整套结果：**129 项，127 项通过，2 项跳过**；WSL 运行 30.292 秒，`OK (skipped=2)`。包含新增的完整组合链路测试，不仅是分模块检查。

回归命令：`python3 -m unittest discover -s tests -q`，在本机 WSL Ubuntu 中运行。原 Player 依赖 Linux fcntl，因此其门控/适配器测试用 WSL；纯编排和任务族测试也已在 Windows Python 运行。

两项依赖完整相邻 ASPIRE checkout 的 runtime 对照测试显式跳过。假 cap-harness 测试真实经过 Player 的 PRE-A / PRE-B / POST、字节晋升、最终审计与源码冻结，但并不启动物理仿真。

本版本由本地源快照发布，代码、协议与 1105 看板一同纳入版本管理。初始 TG 原文、之前 A2B 设计及旧看板文件 output/agenticmeta-v2-review/index.html 均保留。
