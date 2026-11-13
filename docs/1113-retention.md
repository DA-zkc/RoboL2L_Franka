# 1113：终态精简归档与按需回放

## 2026-11-13：自动 append Coach
AC 最终入库时，确定性的 append-v1 Coach 在同一 SQLite 事务内读取上一版 Meta，
保留全部旧文档、来源和冲突记录，在 append-coach.md 原文追加获选 AC 的 strategic/tactical、
任务原文（冻结 family.json 的 goal，逐字保留）、任务 ID、轮次、claim_scope 和 candidate/verdict/family 来源引用，发布新版 Meta，进入 tg_pending。
无需模型调用或手动 submit-coach；重复入库不会重复追加。发布失败则本次入库事务回滚，可重试。
这不是语义总结：不去重、不解决冲突、不推断跨任务泛化。历史版本保持不变。
Meta 版本由数据库写事务串行分配；较早 TG 作业继续使用其绑定的版本，TG 阶段仍按原队列顺序执行。
精简归档在上述事务提交后进行。拒绝分支和固定轮中途 ACCEPT 不发布 Meta。
已有 coach_pending 作业不会被批量迁移，原人工 coach-ready / submit-coach 接口保留。


[1113 交互看板](../dashboards/1113-loop.html) · [旧 1105 看板](../dashboards/1105-loop.html)

## 何时清理

新建的 A2A 分支默认采用 replay-minimal-v1。baseline、AC、guided、verifier 阶段保留完整原始证据。
ADJUST 和 INSUFFICIENT 不清理。固定轮实验的中途 ACCEPT 也不清理。
只有整组实验最终提交为 accepted 或 discarded，候选、V 指标、判定、最佳轮选择及 admission 已封存后，
才准备精简计划。最终决定与计划在同一数据库事务提交，提交成功后才发布精简读取视图并删除计划中的文件。
这是整组实验结束后的维护，不是 Player 的消融过程。

V 分两部分：v_metrics.py / review.py 计算指标并检查硬约束；独立 V agent
根据原始证据评审实际收益，不能改 guidance 或入库。协调代码执行轮次策略及入库。
V 输出 ACCEPT / ADJUST / INSUFFICIENT；轮数耗尽无胜者时由协调代码形成 REFUSED / discarded。

## 保留与删除

| 类别 | 策略 | 恢复能力 |
| --- | --- | --- |
| 各轮 metrics、AC 完整候选、V 请求/响应/判定、最终选择和 admission | 原样保留 | 原判定不重算、不覆盖 |
| 冻结 prompts、协议、配置、任务族和注册收据、源码指纹 | 保留 | 绑定原实验身份；共享运行库和资产必须继续可用 |
| 各版本及 probe 程序、code/inputs/assets/config/scene/replay/player-inputs 目录 | 保留 | 在新目录执行保存的程序，不重新调用 AC/Player 生成代码 |
| Player 事件账本、attempts、学习记录、每 seed outcome、batch/results 和小型说明 | 保留 | 定位版本/seed，保留原结果与必要的小日志 |
| 动态回放输入 | 在索引前用 replay-inputs.json 声明 | 被声明文件即使是 JPG/NPY 也不会删除 |
| JPG/PNG/WebP、视频、深度/点云/数组，以及 trace/payload、program-result 大返回 | 非回放输入时删除 | 可重跑生成新观测，不能恢复原始字节 |
| 独立宿主会话的 events.jsonl/stdout/stderr | 只删除本分支已结束会话中的这些文件 | 原完整工具调用过程不可恢复；final/exit/launch 等收据保留 |
| AC/V 独立分析 scratch | 最终结束后删除本分支专用目录中的已列文件 | 原分析中间产物不恢复；最终响应保留 |
| 缓存与临时文件 | 属于已封存任务清单且不是输入时删除 | 可重新生成 |
| 原清单/hash、删减计划、完成凭据、大小统计 | 保留 | 说明有意删除的范围，不假称原始证据仍存在 |

**不会按任意目录或文件类型批量扫盘。** 清理范围只有当前分支拥有的 Player 归档、原任务目录的
同 hash 副本，以及本分支 original-host-sessions 中明确列出的日志。共享环境、数据集、模型、
其他任务目录、未封存文件不会删除。原文件有变化、路径经过符号链接或与另一分支共享时拒绝删除。
程序中的静态文件引用会保护对应输入；发现无法解析的程序或未声明的动态文件读取时保守保留。
无法确定用途的文件保留并列入计划的 unclassified_retained，而不是以节省空间为由猜测删除。
这意味着 10–100 MB 是规划估算，不是对未知依赖的硬限制。

动态输入示例（必须在原始任务封存前写好；complete 表示调用方已列全动态输入）：

~~~json
{"complete": true, "files": ["debug/reference_depth.npy", "inputs/object_map.json"]}
~~~

每组最多 6 次 Player、每次最多 8 个程序版本，通常保留不超过约 48 份版本程序，另含 probe。
不生成也不保留展示视频。回放需要原任务/布局、代码、执行参数以及可用的共享仿真环境和资产。
保存 seed 不能保证逐帧确定性；重新生成的录像是复现，不是历史录像。
精简后的实验只读，不能在原目录继续 run/probe；回放必须使用新目录，且不得覆盖原 metrics/V。

## 归档读取契约

- full：原始文件全部可读取，继续原来的完整性校验。
- replay-minimal-v1：保留的记录包按精简契约仍为 complete=true；
  raw_evidence_complete=false 明确表示原始证据不再齐全。
- 原 manifest、candidate、verdict 的内容和 hash 不改写；有意删除由独立、hash 绑定的计划描述。
  load_ref() / verify_manifest() 对 Player manifest 返回保留文件及 omitted_files。\n  另生成 available-manifest.json，C 请求通过 archive_views 指向这些可直接用文件工具读取的当前视图。
- status、library、C/Meta、TG feedback 和 export 继续工作；删除计划中的媒体不再被误判为损坏。
  保留文件被篡改/缺失、计划被篡改仍然报错，不能用“完整”掩盖真正损坏。
- 单轮 index / report、player check 识别终态精简记录；只验证保留合同，
  不重新计算 V，不声称重新检查了已删除的原始过程。显式请求被删除文件返回 pruned。
- export 增加 archive-view.json 和已有 path-map；保留原始引用作为来源，导出目录中的
  archive-view/path-map 用于读取当前实际可用文件，不把绝对源路径伪装成便携运行环境。

~~~bash
python -m acv loop --root /path/to/store archive --branch B1
python -m acv loop --root /path/to/store evidence --branch B1 --round 1 --role guided --name frames/frame.jpg
# {"status":"pruned", ...} 或 {"status":"available","file": ...}
~~~

## 恢复与历史兼容

清理完成后写 retention/completed.json。中断发生在计划提交后，下一次 store 命令会幂等续删，
已终结的 V 判定不会撤销，也不会再派发模型。删除每个现存文件前重新检查路径/hash。
完成后的清理不重复删除后来生成的源目录输出。保留文件始终校验。

旧冻结分支没有 retention_policy，不自动清理。管理员确认它已结束且需要采用此策略时使用：

~~~bash
python -m acv loop --root /path/to/store compact --branch B1
~~~

本次代码修改不批量迁移、不删除历史真实实验；自动行为用于此后新建分支。
该功能的验证使用临时目录、fake Player/host，不执行模型调用或机器人仿真。

## 本次验证结果（2026-11-13）

- tests 根目录显式加载的离线套件：318 项，316 通过、2 跳过；未递归执行原生仿真集成套件。
- 归档、C/Meta、TG feedback 与 V 宿主专项：62 项全部通过（与顶层套件有重叠，不累加为独立测试数）。
- 新增 18 项精简归档测试覆盖终态/固定轮/证据不足、删除恢复、原记录不变、保留输入、
  动态输入保护、共享目录隔离、符号链接、篡改、只读检查和下游读取。
- 57 个受保护源码文件的清单与 hash 校验通过；git diff --check 通过。
- 1113 看板经过浏览器检查：模块展开、三个页面、固定轮中途 ACCEPT、最终拒绝、早期胜者及
  INSUFFICIENT 的模拟分支符合代码规则。
- 未对现有真实实验执行 compact；未运行真实模型、机器人仿真或重放。容量与可复现程度仍需后续真实案例验证。
