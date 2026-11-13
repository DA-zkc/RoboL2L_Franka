# Active165：20兼容配置静态准备

最终接入结果：统一代码01ed073a在服务器完成20/20任务投影、完整165资产及能力证据闭包、递归引用校验。结果`B/runtime-preparation/active165-compatible20-01ed073a-v1/result.json` SHA`113d2337a65540c1b163075d87e15db55e59ff88b7ebd6d6dd399d17f86f55e8`，fragment SHA`b472426d1e1643b16321d487e292161767a3482ad602cb23ab4a94cfadea96d2`。未改活动指针，未运行本20案例原生qualification，6替换案例明确pending。以下保留早期静态检查及失败诊断，不把静态通过当环境资格。

后续服务器实证：v1因原项目`.test-temp`来源根遗漏拒绝，v2使用显式扩展runtime锁`4560afaf549015d31eaf56f7cf432008802baa025a18af27f7634ca6d3ab12aa`后，完整165来源闭包已生成，位于`B/runtime-preparation/active165-compatible20-931219dc-v2`。root逐20执行`project_generator_inputs`，18个通过，F04 source/composition分别因`unsupported role affordance`/`composition missing required affordance`拒绝；去重后实体a的活动语义只声明`source:rigid_pushable`，原结构要求`source:stackable`，正在核原资产来源证据，不放宽角色要求。尚未生成成功fragment/result，未启动仿真或资格化。下述20/20仅指早期`resolve_bindings`，不能解读为完整投影检查通过。

本报告只记录已经执行的静态准备，不代表原生编译、校准或qualification通过。

- 输入：原v12矩阵34b3a178d544ea2a61a77087d97527bbdb6ba6b6687db8a90ad1e83bcbd090e1，以及正式active165 catalog e0c9ef8a420a6aa35416cef10e91a6dab85f6206d9b334185ef08c468395e04a、annotations a25020baf33539edfcbd042176ddd3638eb93291f075382ec7b89fb3b5134ccd，均在服务器只读核SHA后取回。
- 20/20配置完成canonical asset重绑；20/20通过公共resolve_bindings(mode=calibration)。配置中的实体、几何/目标数值、初始化范围与阈值保留，只改明确资产别名及版本化profile/structure引用。
- 165/165活动资产保留不变；公共proposer catalog投影得到165资产、0diagnostic。没有复活暂停资产，也没有改active-catalog/latest-draft指针。
- 实际3个entity资产别名变更，7个引用重绑；保留原矩阵所需28个profile和24个structure overlay。与active同ID但封存证据不同的记录使用独立matrix-overlay ID，不覆盖活动定义。

| 配置族 | source | composition |
|---|---|---|
| F01 | 静态重绑通过 | 静态重绑通过 |
| F03 | 静态重绑通过 | 静态重绑通过 |
| F04 | 静态重绑通过 | 静态重绑通过 |
| F05 | 静态重绑通过 | 静态重绑通过 |
| F06 | 静态重绑通过 | 静态重绑通过 |
| F07 | 静态重绑通过 | 静态重绑通过 |
| F08 | 静态重绑通过 | 静态重绑通过 |
| F09 | 静态重绑通过 | 静态重绑通过 |
| F10 | 静态重绑通过 | 静态重绑通过 |
| F11b | 静态重绑通过 | 静态重绑通过 |

产物：`.test-temp/active165-compatible20-local-rebind.json`包含catalog、annotations、20configs和完整recipe；`.test-temp/active165-compatible20-local-validation.json`包含逐case静态结果。公共实现为task_generator/catalog_rebind.py，不能使用旧binding脚本覆盖165目录。

尚未完成：这20个新配置的服务器typed-reference闭包、实际原生compile、20-seed校准、15-seed qualification与注册均未计通过。最终应与另外6配置修复合并，只封存一份共享catalog闭包并产生相应新runtime目录锁；后续business也应复用同一合法闭包，不能退回小目录或启动API/训练绕过验收。

另6配置为F02、F11a、Mix各source/composition，原有暂停flat_stove/yellow_stove整机必须替换成已审核的真实来源方案；其源关节耦合、workspace/机器人底座安装与物理布局仍须验证。未删除这些case，未将本20配置报告成全13family/26case完成。

## 后续实测发现的语义合并缺口

此前20/20是 `resolve_bindings(mode=calibration)`，不是20个任务逐一的 proposer 输入投影验收。后续实际逐任务投影为18/20；F04 source/composition 的 a 由显式别名从 manifest `68531166...` 绑定到 active `4d24ff93...`，去重保留了 `source:rigid_pushable`，却丢失原 `source:stackable` 声明，导致原角色要求被正确拒绝。角色要求没有放宽。

源与active两记录的实际XML及依赖字节已分别重新计算，`procedural_content_digest` 均为 `843cd9771d67361b1937316d848a1a855e5a40d0b14754e5cd3d1045673c0559`。原XML cb4cdc...与重定位XML b14a49...只因封存依赖路径不同，绑定、源 BoxObject、realized body/asset hash adf147...、source-definition SHA、完整物理内容相同。原matrix annotation明确具有 stackable，历史真实 stack-checker-3-v3 同一源cubeA也具有一致来源；不是从名称或外形猜能力。字节证据收据 `.test-temp/f04-alias-physical-digest-evidence.json`。

公共rebind的新修复只在正确绑定源annotation、明确alias和实际物理内容等价后合并来源能力，原 pushable 与 stackable 并存；逐能力保留来源和物理内容证据，不转移资格。依赖根使用两份catalog各自既有明确 asset_roots，支持合法共享资源目录；未声明的依赖仍拒绝。相同manifest且物理记录未变不强加另一类序列化证明。8项相关测试通过，包括物理不同、绑定变化、过期annotation拒绝以及共享资源根正反例。active原资产记录和原指针均不改。

新的统一快照、服务器上使用实际源字节重新执行20任务的投影/闭包和后续原生验收仍待执行，本段不把18/20错误自动改写成20/20通过。
