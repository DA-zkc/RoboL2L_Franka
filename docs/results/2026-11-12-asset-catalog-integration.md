# 正式资产目录接入 — 2026-11-12

用户授权：将去重目录正式接入主线程 proposer/generator；暂缓 yellow_stove、flat_stove；此前失败的 door_lock 已移除。

## 当前生效入口

服务器 `/mnt/local_data/agentic-rsi/yingjixuan/task-generator-common-acceptance-v1/business-preparation/active-catalog.json` 为正式目录选择。`latest-draft.json` 指向同一目录与标注，新 proposer CPU 快照包含165项资产（原目录26项、净新增139项）。`bind-business-after-acceptance.py` 已改为优先读取该入口，同时为 generator 的 worker lock 绑定相同目录和必要来源路径。不会在验收后回退到旧 production 目录。

本地 `.test-temp/bind-business-after-acceptance.py` 已同步；`.test-temp/prepare-business-draft.py` 重建草案时也优先使用 active-catalog.json。不要用旧副本覆盖这两个入口。不修改运行中的冻结代码或原AC/Player/V。

## 验证

- 主线程当前公共代码 da3c7471：139项净新增资产，139/139通过 proposer投影、generator投影、实际环境编译、Panda重置、10步物理、源碰撞参数对比及渲染；峰值32场景。
- 实际绑定脚本的目录选择逻辑、latest-draft的spec与source引用、proposer快照核对一致，165项且不含两种整机炉具。
- 14项business runtime测试、13项catalog projection测试，在项目.venv下通过。
- 初次接入暴露canonical序列化将整值浮点数转换为整数，从而使record_sha256失配；修复为先规范化native再重绑所有标注哈希，落盘后重新读取验证。失败记录保留，正式版本asset-catalog-v2回归通过。

## 限制与回退

这是资产目录正式绑定，不是训练验收完成。主线程仍处于awaiting_native_acceptance，原campaign gate、按需校准和15个合格seed要求保持不变；本次没有API调用或训练启动。已通过的炉具独立零件保持可用，暂缓的是两种存在工厂错误的完整炉具。

原业务指针和原绑定脚本备份在business-preparation/asset-catalog-v1；v2另保留前一版指针。新增模型依赖 `/mnt/data/agentic-rsi/yingjixuan/asset-expansion-v1/integration-v2`，不要删除该目录。deduplicated-v2的旧ID兼容记录用于历史任务追溯，不用于把已暂缓资产重新加入新提案。

服务器证据：asset-catalog-v2/integration-receipt.json、final-verification.json；实际仿真：`/mnt/data/agentic-rsi/yingjixuan/asset-expansion-v1/main-catalog-regression-v2/`。

## 主线程独立复核

2026-11-12：通过原lq直连读取active-catalog、integration-receipt及139个逐项result.json。catalog/annotations/proposer snapshot/latest draft四个引用哈希均匹配；catalog实际165项且两条suspended ID不在目录；139/139 integration_pass。当前工作区business_runtime/catalog_projection两组27项软件测试重新通过。资产回归不宣称source goal或task qualification通过。后续公共并行联合调度已开始整合；旧26case矩阵与暂缓炉具的兼容性另行核对，禁止覆盖active-catalog或把暂缓资产重新加入新提案。
