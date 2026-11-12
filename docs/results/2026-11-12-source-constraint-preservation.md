# 源约束在实际生成环境中的保留

这份记录限定于源约束装配、命名和资产导出，不代表六例资产修复、布局、可达性或全family校准完成。

## 实际根因和公共修复

实际 Kitchen 源对象含五条 joint equality；SDK 源对象 `obj.equality` 已有五条，重复的第二个空 equality 容器不是本资产根因。原生成 task 插入源对象的路径只合并了 body 和 asset，最终实际模型 `neq=0`。因此仅比较 live/export 模型、或只检查 `obj.equality` 都不足以发现缺失。

公共 `source_constraints.py` 在 task 装配时保留每个源对象的全部 equality，包括未被任务目标引用的约束；显式解析实际 MuJoCo 有效参数，再在最终模型核对类型、命名端点、系数、求解器参数、active 和 qpos0 reference。重复安装幂等，匿名重复约束保留原多重计数，等名语义冲突拒绝。节点复制，不移动或改写源文件。

真实回归另暴露 SDK 对源未命名全局 equality default 的展开缺口：原 `.037` solref 已在 source object 解析时丢失。现从不可变源 XML 用实际 MuJoCo 解析有效 default，补入私有副本，不调整 reset 或阈值规避检查。MJCF name 与 body/joint 等标量引用按完整字符串命名空间化，保留名字中的空格；只有明确的列表属性按多值处理。

资产导出原先也只带 body/asset。现保留 compiler/default 上下文和物化的源 equality，并在导出文件实际重编译后再次核对源约束。导出操作不得修改源实例的 XML 或源文件字节。

## 已执行的真实验证

- 冻结 `54e7fc2773439d959d8de1c704cfa5885e484d0c0c079c7c66ebdaa240e98698`：三项原生测试，5.222s，零 failure/error/skip。服务器收据 `B/common-repair-review/54e7fc27-constraints-v1/result.json`。
- 冻结 `99a9276252bb5a763e704617c6594dfdefa5ede0c2d7601f6fea83a4e33a82b4`：四项原生测试，6.910s，零 failure/error/skip。第四项增加 source object→procedural export→reload→完整生成环境往返。
- 主测试进入真实 LIBERO 生成环境，保留五条源关节约束和一条 weld（`neq=6`）、源 `.037` 全局默认、非零 qpos0 references；100 个真实物理步观察被动坐标变化；原严格二维 goal 正/负例保持；修改未参与 goal 的源约束仍被全局校验拒绝；重复安装不增加约束。
- 另两实例真实原生编译验证带空格的 body/joint/equality 名称不会冲突，且不修改源文件。
- 软件测试先观察缺失 source/default 上下文与未验证 tendon 依赖静默导出的 RED，再验证明确拒绝的 GREEN；source/backend 相关 17 项通过。

最终统一冻结 `931219dc` 再验：constraints 四项 7.169s、frame 三项 0.192s、workspace 一项和 joint 一项，真实原生合计九项通过、零 skip。整库 1191 项通过（136 项原生依赖 skip），原 48 保护文件字节不变。

此前失败目录保持原样。`1eb5...` 主测试实际已进入最终环境并保留六约束，但未保留 `.037` default；双实例编译因重复 `burner plate` 命名失败。这些失败没有改写为成功。

## 当前明确边界

- 当前 active Kitchen 是 radian 源，五条 joint equality 属于已验证机制；下一步仍须在合理源布局里验证实际 Kitchen，不以 toy fixture 代替该资产验收。
- degree 源片段并入 radian task 的通用单位转换尚未支持；真实最终环境回归验证它会因 qpos0 reference 不相容明确拒绝，不能宣称已适配全部源单位形式。
- procedural export 尚未建立源 tendon 有效机械参数及依赖合同，非空 tendon 依赖明确拒绝，不能静默丢失或声称保持。没有恢复暂停炉具，亦没有把静态旋钮零件标成可动关节。
- 以上收据不是新任务 qualification；source coupled goal 的严格二维阈值、全部资产几何与原检查门槛不变。保护的原 AC/Player/V 文件不改。

## 源固定安装参考帧

实际 D4RL 全场景 XML 在当前 MuJoCo 上有旧 default 语法兼容问题，不能为测一个固定安装参考帧而假称整场景可运行。独立 `native_source_frame.py` 在逐文件 hash 锁定的 XML/include 闭包内展开引用，提取目标 body 的完整固定祖先链，保留全部位置和旋转表示，再构造最小参考模型交实际 MuJoCo 求世界 pose。任何 joint/freejoint、mocap、未支持的祖先 frame/global 坐标或变更文件都拒绝。这个最小参考模型只用于参考帧测量；实际任务厨房、机器人、背景仍完整装配，不能凭此免除资产/碰撞/可达性验收。

实际旧源展开包含九条 compiler 声明，均为 radian；仅因重复 compiler 拒绝是最初 helper 的兼容缺口。MuJoCo 3.3.0 的三组小模型已实测：后声明仅覆盖显式属性，未再次声明的 angle/eulerseq 保留，逐属性合并的 quaternion 与原多 compiler 模型完全相等。helper 据此按展开文档顺序合并有效 angle/eulerseq/coordinate，忽略不影响固定参考帧的 meshdir/inertia 差异，仍拒绝未知最终坐标约定。四项纯软件测试通过；最终统一 `931219dc` 的三项 frame 原生测试已通过，包括真实 D4RL `panda0_link0` 世界位姿 `[0,0,1.8]`、yaw 1.57。
