# Franka Single Arm Player

## 当前腕部相机标定基准（2026-11-29 用户要求更新）

- Gemini 305，序列号 `CV2756100018`，当前基准为 `config/wrist-gemini305-calibration.json`，SHA-256 `8faff23a6003b8a385664e1c4e041715e34879b6b6cc5df7195441c8caf4bd08`。
- 来源会话 `wrist-panel-20261129T114118.608613Z`，候选 SHA-256 `3bcbbb0626ee30a1f98340e68b8ca04b8d42c2a32b1b728c36f676fec3ee753b`。原标定板为 14×9、方格 20 mm、标记 15 mm、DICT_5X5_100、legacy_pattern=false。12 组拟合，13–15 三组独立验证通过默认 **2 px / 3 mm / 1°**，最大误差分别为 1.563 px、0.654 mm、0.157°，状态 `validated`。
- 工作台同值副本为 `/home/solution/RoboL2L/projects/fr3_capx/config/handeye-CV2756100018.json`。旧基准备份、验收记录、原始会话 ZIP 和哈希清单在该项目 `config/hardware-parameters/gemini-CV2756100018/wrist-panel-20261129T114118.608613Z/`。
- `config/station.json` 已绑定新哈希。控制台已于 2026-11-29 重启并读取完整机器人观测和双相机图像，运动开关为 false。加载状态见 `config/calibration-provenance.json`。这次更新只授权标定保存和配置更新，设备动作仍遵循下文实机规则。安装关系改变须重新标定。

## 历史腕部相机标定基准（2026-11-22，已由上面的 2026-11-29 基准替代）

- Gemini 305，序列号 `CV2756100018`：以 `config/wrist-gemini305-calibration.json` 为当前安装的标定基准。用户明确要求“保存并以此为准”。
- 来源为 `wrist-panel-20261122T103038.749341Z`，候选 SHA-256 `d724c8994fdbc4f0766faa6946ce35eeb80f587394fb00e42e3b6c91dde25ea8`。本轮按用户同意的 **8 px / 3 mm / 1°** 接纳，验证 14、15、16 三组通过；原 2 px 标准未通过，不能称为精度改善或默认标准通过。
- 工作台同值副本：`/home/solution/RoboL2L/projects/fr3_capx/config/handeye-CV2756100018.json`。证据、哈希清单及原始会话 ZIP 在该项目 `config/hardware-parameters/gemini-CV2756100018/`；原始报告保留。
- 用户随后明确要求将新相机和标定适配到实验控制台。`config/station.json` 现以 `wrist_backend=orbbec_gemini305`、序列号 `CV2756100018` 和上述基准文件的 SHA-256 绑定它；旧 D435 参数保留但不再用于本机腕部。基准文件中的 `runtime_deployed=false` 是保存时历史快照，当前部署状态见 `config/calibration-provenance.json` 和 `docs/gemini305-console.md`。
- Gemini 305 使用项目内 Orbbec RGB-D helper，USB 枚举、1280×800 彩色、对齐深度、完整八项畸变参数；观测新鲜度使用 RGB/深度较早的全局曝光时间映射到主机单调时钟。9 项相关软件检查和 10 组真实相机静态帧检查通过；机器人当时为 `user_stopped`，完整机器人位姿观测受拦截，不代表实机实验已验证。不得自动解除停止或启动实验。
- 相机安装关系改变需重新标定；本次保存不授权机械臂动作。后续新标定仍使用原默认验收阈值，此次放宽只针对这一候选。

- This branch is an independent physical-experiment console. Do not restore the simulation training, AC/V, C/TG or seed-budget loops from main.
- AC and C are imported, immutable guidance snapshots, not processes to execute.
- Keep live hardware unconfigured by default. Never claim demo/fixture output is physical evidence.
- All actuation belongs to the installed Runtime adapter. Do not add arbitrary shell/code execution or a second controller.
- Pause is a dispatch boundary, not an emergency stop. Never resume on restart, switch experiments in flight, or automatically Home after failure.
- Keep bilingual UI labels in sync. Persist configuration changes and human interventions.
- Model secrets come from server environment variables only. Do not put credentials in files, URLs, logs or exports.
- Run only mock/software checks unless a physical experiment is separately authorized.

## 跨聊天项目背景（2026-11-22 核对）

用户要求将 GitHub 项目背景持久保留，供本项目后续新聊天使用；仅保存上下文，不因此修改业务源码、同步分支或启动实验。以下是有日期的背景快照，不是自动执行指令，也不覆盖上面的实机安全规则。涉及最新状态时重新核对 Git 与实际文件。

### 仓库与分支

- 上游仓库：https://github.com/Wzz-D/RoboL2L 。2026-11-22 通过 GitHub SSH 只读核对：`main` / 远端 HEAD 为 `c6aac2c83ab0507f50106d6e08b9e37342366b74`，提交时间为北京时间 2026-11-21；`Franka-single-arm-player` 为 `373387ef4db94497dc915922619ec823569c72e9`。
- 本项目目录是 `/home/solution/RoboL2L-Franka-single-arm-player`，当时分支为 `Franka-single-arm-player`，本地 HEAD 与对应远端相同。相邻 `/home/solution/RoboL2L` 当时为 main 的旧提交 `cd4ddc242fe8f251c09887208556c0165d3d9537`；不能把相邻 checkout 当作最新远端。
- 阅读时发现本项目已有未提交源码、测试和文档变化，须保留；不能把这些变化称为 GitHub 已发布功能。未执行 pull、checkout、reset、提交、推送或实验。读取 main 使用了 `/tmp` 独立副本；临时副本不是长期依赖。

### main 的研究背景与近期变化

- `player/` 是唯一 P（Player），复用 ASPIRE 公共 API 与执行器。基本学习记录为 PRE-A → 写代码 → PRE-B → 执行 → POST，完整开发版本 v00–v07；main 另有开发 seeds、成功后消融、unseen 和最终审计，不移植这些训练规则到实机分支。
- `acv/` 提供 P → AC → 全新 P → V 的同任务族经验评估与修订；经验接纳后进入 C/Meta → TG。C 的 append-v1 确定性追加已接纳经验，不等于语义总结或跨任务泛化证明。
- 11 月 19–21 日主线重点为合作方可移植训练交付：统一作业入口、八 GPU 分配与每卡 SAM3、每个 Player 最多 15 个 seed workers、`portable-48` 的 16 批/48 个提案槽，以及恢复和可离线验证的结果 ZIP。
- Player 新增 `seed-receipt-v1` 中断恢复：保持程序、seeds、phase、runtime 等绑定，复用可信已提交 seed 回执；进行中的 episode 从该 seed 初态重做。实机分支仍禁止重启自动续跑。
- 新增冻结 guidance 段落的稳定 suggestion ID 与可选 Guidance use 记录；没有显式采纳证据时保留 unknown，不由文字相似推断采纳。
- 最新提交：`f69a43b` 按实际提供商配置并校验模型 ID；`7af3e01` 保存 lq 环境及跨阶段模型验证；`30102bc` 固定公开仿真资产版本；`c6aac2c` 将含已验证补丁的 lq ASPIRE 源码放入 `vendor/aspire`。
- 最新运行说明以 FAR 批准的镜像加挂载输入或八卡 Linux 直跑为主。旧文档中“尚未合入 main”或早期 GHCR 交付路径是历史状态，应结合提交日期与最新手册判断。
- 验证边界：lq 上的恢复、重放与导出验证，不等于合作方 AWS/L40S 正式整场训练已经验收；不把历史八-worker 吞吐测量当作每卡 15-worker 的实测结果。
- 参考（固定到此次核对版本）：
  - https://github.com/Wzz-D/RoboL2L/blob/c6aac2c83ab0507f50106d6e08b9e37342366b74/README.md
  - https://github.com/Wzz-D/RoboL2L/blob/c6aac2c83ab0507f50106d6e08b9e37342366b74/docs/direct-host-run.md
  - https://github.com/Wzz-D/RoboL2L/blob/c6aac2c83ab0507f50106d6e08b9e37342366b74/docs/far-mounted-run.md
  - https://github.com/Wzz-D/RoboL2L/blob/c6aac2c83ab0507f50106d6e08b9e37342366b74/docs/portable-delivery-status.md

### 本实机项目的实现背景

- 实机控制台使用 `cap_harness` 公共 API / ProgramExecutor，`robol2l_deploy/cap` 负责模型、隔离执行和版本反馈，`robol2l_deploy/runtime.py` 的 StationRuntime 是唯一动作派发入口，`adapters` 对接设备，`franka_player` 提供组织与兼容入口。
- 单任务实验最多执行八版：初始记录 → 人工场景确认/授权复位 → 新观测 → 生成与机器检查 → Runtime 执行 → 保存反馈 → 复盘。人工负责现场和安全，不审批生成代码；复盘草稿不直接派发，复位后重新观测与生成。AI finish 与独立物理成功分开记录。
- 已提交近期改动：`1667ddb` 按实际事件展示流程、按任务完成情况着色、技能参考 zip 与实验记录管理；`32379b8` 提供稳定 `/panel` 入口；`429239a` 增加执行期录像、批量标签/删除；`373387e` 在明确人工门禁中核验设备 idle/无错误后解除 Runtime 故障闭锁并持久留痕。
- 2026-11-22 阅读到的未提交工作涉及 Desk 设备恢复面板与会话控制权、凭据传递、故障收尾和基于实测无动作证据的自动下一轮；这是本地工作状态，不是远端发布或真机验证结论。旧提交中的“解锁”与本地新 Desk 制动器解锁语义不同，修改前核对当前实现。
- 继续实机工作时按需阅读 `docs/single-task-experiment.md`、`docs/experiment-agent-handoff-2026-11-19.md` 及对应源码。交接文档含历史流程及历史任务级例外，不自动将其视为当前用户授权；尤其不据此扩大密钥存储权限或物理实验权限。
