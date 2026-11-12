# 轻量 Oracle 实施与对照测量计划

**Goal:** 按用户认可的局部必要条件方案实现公共 Oracle，在相同 F04/F08 输入上实测整 seed 耗时及判定，之后恢复全 family 验收。

**Architecture:** native collector独立产源抓取/关键姿态、功能完整操作区间的robot与payload扫掠、共同目标构型与短稳证据；取消同源全程运输/释放作为这些检查共同前置。证据和profile显式版本化，不回写旧结果。

**Spec:** oracle-scope-audit.md及用户本轮确认；原implement plan D59/U03；新方案的pass只表示必要条件/局部witness。

## 约束

原48文件、所有实体/目标/自由度、物理与IK阈值、原局部采样精度不变。局部操作段覆盖完整来源功能几何区间，不任意缩成epsilon。源关键姿态可达不要求home全程RRT。目标短稳从实际候选构型初始化；released目标不允许夹爪提供支撑，held目标不强制释放。未知仍unknown，确定矛盾才fail；不能以快速unknown冒称有效加速。报告不保证完整解存在。

## 并行责任与验收

- [ ] native_speed_sol: native_auto/target_continuation/native_candidates及公共局部witness；先测合法局部条件不再依赖全运输成功、缺局部段仍unknown、共同目标冲突/短稳掉落检出，再实现。
- [ ] dynamic_gpu_sol: 私有scope合同/coverage校验/profile版本隔离及negative controls。保留Report既有schema，禁止旧profile证据直接认证新scope。
- [ ] 双方互审，root核保护48文件及整合回归；原生验证须实际运行，软件skip不算native通过。
- [ ] 保留旧F04composition1002与F08source1002诊断及正式b26同seed结果，先核实际状态/输出。新诊断分别用相同config/build/seed/物理参数，在GPU4/GPU0各一槽运行，改变仅新collector及明确scope/profile版本，独立qualified=false，不写正式cache。
- [ ] 测量完整collect_seed墙钟耗时、结果/每个required check及证据范围，记录可复核输入SHA/源码/设备/开始结束时间。旧版本未完成仅比较已耗时下界；同GPU上的负载差异和算法范围变化明确说明，不声称纯代码性能倍率。
- [ ] 真正通过的局部结果与真实碰撞/不稳negative均有证据后，准备新统一快照及动态32总槽全family验收；原训练门槛仍须完整qualification，不能拿两例诊断代替。

## 运行资源

启动新诊断前鲜核：旧主未来最多24（GPU0/4原native任务已完成）＋补槽3＋旧诊断2＋新诊断2≤31；如果实际状态有变则重算。禁止新32主图叠加这些任务。旧运行不擅自停止；切换另用已准备的owned-tree身份核验流程。

## 2026-11-12 两例重测恢复记录

用户取消迁移lq18，回原lq15；原目录和runtime可用。用户再次明确批准上传统一d315快照并启动F04composition1002/F08source1002。4034560字节包已成功上传；启动前仍须远端SHA、源码来源及容量核对。此记录不代表两例已启动或通过，最终以独立运行回执为准。
