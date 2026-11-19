# 2026-11-16 部署接入验收

以下表格记录最初的只读接入验收：共享 ASPIRE CaP 核心、自动感知 provider 和 panda_py FR3 adapter。该阶段没有派发任何机械臂或夹爪动作；后续获得授权的首次真机尝试另见文末，物理抓放仍未验收。

| 检查 | 结果与范围 |
|---|---|
| 软件回归 | 111 项通过；含 Web、观测绑定、失效路径、真实 panda_py 时间曲线采样与 Runtime 派发边界 |
| 真实模型 mock | gpt-6-astra / Codex：自主生成 1 个程序版本完成；注入错误的测试用例经真实模型修复后完成，注入版本明确标记为测试输入 |
| 真实 RGB-D 回放 | SAM3 自动定位方块/盘子，Contact-GraspNet 生成候选，模型规划成功，36 个时间采样点；无人工区域或历史坐标 |
| 当前双相机采集 | 经现有工作台冻结一次新观测；模型修复 v02 的执行错误，在 v03 生成 34 点、约 0.642 s 的初始接近预览 |
| 当前会话终结 | 最后一次模型请求失败，原会话保留 error；单独重试原样上下文返回 finish，没有重放程序或覆盖原记录 |
| 标定追溯 | 两次真实观测均与归档 raw RGB-D 逐像素匹配，校验内参、相机变换、机器人状态及两台相机原始标定 SHA-256 |
| 真机控制 | panda_py 已编译并完成离线检查；既有硬件 owner 未被替换，panda_py 实机连接和运动尚未验收 |

轨迹预览只覆盖初始小范围接近段。完整下降、接触抓取、持物转移、释放和任务成功证据仍未验证；抓取与放置位姿为观测生成的候选，不能当成物理执行结果。

## 本地证据

- 汇总：`.franka-player/deployment-acceptance/acceptance.json`
- 软件日志：`.franka-player/deployment-acceptance/software-tests.log`
- 真实模型 mock：`.franka-player/cap-aspire-validation/671601555fc64c7388ed2f09383340b6/validation.json`
- 完成的真实图像回放：`.franka-player/cap-visual/afa8cdc08f7a4868bd82ea17deb38c15/validation.json`
- 当前观测与原始会话：`.franka-player/cap-current-visual/63a0b71bbb3a4c0c88997a353812603e/validation.json`
- 模型实际修复源码：上述目录的 `session/v03/source.py`
- 独立终结重试：上述目录的 `final-model-review.json`
- 图像/点云/预览：上述目录的 `preview.png`、`runtime/perception/*`、`runtime/plan-8fb3bc157e9841b2aeee187f1136dff5/plan.json`

此前失败也保留：`cap-visual/81fc2f4533414f2791bcdc2d599a8d86` 记录体素扩张造成的起点碰撞；`cap-visual/f310184645ed48dc84999a67f3e82515` 记录能力声明遗漏导致模型请求帮助。修复后重新验收，未篡改原失败结果。

安装、启动和边界见 [自动感知说明](automatic-perception.md)。当前两个模型服务已使用本地训练权重运行；后续重启可用 `scripts/perception-service.py`。新 Web 只读规划入口在下次部署新服务器进程后生效，现有物理 owner 不做热切换。

## 获得授权后的首次真机尝试

用户明确授权只读连接通过后启动绿色方块抓放。panda_py 实机只读验证通过：FR3 server version 10，idle、无错误、空夹爪，实际 TCP 与模型位置残差约 3.76e-8 m。旧 owner 在空闲状态下关闭，显式实验入口成为唯一设备 owner。

真实模型通过 SAM3 查询修订取得支撑面，生成 4 mm 离台试运动。Runtime 记录一次 `execute_trajectory` 派发，但没有终态收据，结果为 `unknown`，故障锁定并撤销运动权限；没有抓取、持物转移或释放派发。随后只读状态仍为 idle、无错误，TCP 与派发前几乎一致，不能将它作为执行成功证据。

离线检查复现了 Python 默认 holder 与 native `shared_ptr<JointTrajectory>` 不匹配的异常；修复 holder、重编译后，同类型的 C++ 参数接收检查通过。原派发没有保存底层异常内容，因此这个确定存在的绑定缺陷是原因诊断，原始 unknown 记录保持不变。另补充本地驱动错误详情，以及 CaP 直接派发在进程重启后的故障锁定。修复后未再次进行物理派发。

- 真实任务会话：`.franka-player/physical-cap/ef815b0e94f044faad63a4285b4b68a0/hardware`
- 只读验证与故障后观测：`.franka-player/panda-live-validation/`
- native 绑定回归：`tests/check_panda_binding.py --pybind-include .franka-player/build-tools/pybind11/include`
- 当前任务结果：抓放未完成；工作台保持暂停、只读、故障锁定。

## 用户确认现场后重新授权的试运动

用户确认现场正常，授权新的 4 mm 离台验证，通过后自主抓放，出现控制异常停止且不自动恢复。先前程序没有恢复或重放。

零派发的感知会话 `cd2de778fb894ceeb7568cd7225e8ec2` 识别到夹爪边缘的 2 像素孤立片混入桌面 mask。通用投影过滤现在排除不足 30 像素的连通域，保留原始与过滤后 mask；完整深度碰撞场景保持独立。回放同时修正了固定基座与静态观测物体的配对，持物、移动连杆及相机碰撞检查保留。123 项软件测试通过，真实 RGB-D 的 4 mm 离线规划通过。

新会话 `d4309faf033b44fd8dfba39ccb22011e` 中，真实模型生成程序，完成自动支撑面识别和规划，实际派发一次试运动。native 返回有效的负收据 `controller_failed`：TCP 上升 2.767 mm，同时横向偏移约 1.22 mm；距目标约 1.735 mm，最大关节终点误差 0.003679 rad，超过 0.003 rad 的验收阈值。机器人返回 idle、无设备错误。这里是已知终点验收失败，不是前一轮缺少收据的 unknown，也不能因为失败结果中的 `steps_executed=0` 就称没有物理运动。

任务已按用户要求停止，运动权限撤销，工作台暂停并锁住后续派发；没有抓取、夹爪动作、恢复、Home 或再次试运动。抓放未完成。证据汇总为 `.franka-player/panda-live-validation/retry-motion-result.json`，最终双相机观测编号 `a306de6e234e466fa21181bcd1e74a33`。

## 终点跟踪诊断与单次 2 cm 试运动

用户授权继续排查 panda_py 轨迹和控制参数、保持验收阈值，并将下一次诊断幅度改为 2 cm。只读状态显示末端质量为 0.730 kg、额外负载为零；用户确认腕部 RealSense 和支架尚未测量质量/重心。本轮没有修改负载、TCP、手眼标定或碰撞阈值。

原 4 mm 计划在 FR3 模型中的终点 FK 位置残差为 5.34e-12 m，不支持“IK 数值求解不准”的解释；这不是独立物理测量。panda_py PD 没有积分项，静态模型误差或外力可能留下稳态偏差。保留既有增益及 0.003 rad 验收，参照官方示例加入 Coriolis 前馈，将有界末端保持从 1 秒延长至 3 秒，增加逐周期状态与参考轨迹记录。修正失败收据，明确未知执行步数不代表没有运动。125 项软件测试、实际 native controller 离线检查和 shared_ptr 绑定回归通过。

新会话 `56676c6839134503818fc1496c39523f` 中，真实模型生成两个程序版本，使用自动感知和当前状态，仅派发一次 2 cm 向上运动。结果为已知终点验收失败：

| 项目 | 实测 / 回算结果 |
|---|---|
| TCP 位移（机器人编码器派生） | x +0.027 mm、y −2.303 mm、z +18.588 mm |
| 距目标位置 | 2.699 mm |
| 姿态偏差 | 0.00638 rad |
| Runtime 末端关节最大误差 | 0.004535 rad；阈值仍为 0.003 rad |
| native 结束读取误差 | 0.004475 rad；与随后 Runtime 读取时刻不同 |
| 参考曲线 / 控制总时长 | 1.6613 s / 4.662 s；保持到 3 秒上限，未达到收敛条件 |
| 第 5 / 6 关节末段平均误差 | 约 0.00448 / 0.00410 rad，保持期间几乎不再下降 |
| 控制通信指标 | 首 100 ms 之后记录值均为 1.0；idle 下的零值不能解释为丢包 |
| 该计划模型 IK 残差 | 3.28e-11 m / 2.33e-10 rad；只证明模型内数值吻合 |
| 结束状态 | idle、无设备错误、无接触标志、夹爪未动作 |

记录支持“近静态跟踪偏差”，不支持单纯增加运动幅度或等待时间就能解决。未建模腕部负载、摩擦和线缆牵拉是候选原因；单次、单姿态日志不足以辨识附件质量或证明全部误差来自相机。下一步应补齐并核对工具动力学配置，再重新授权验证；本轮不继续调增益或反复试运动。

Runtime 已撤销运动权限、暂停并锁定故障，没有自动恢复、Home、重试或抓放。最终只读双相机观测为 `ecb77359de0e4022a97282a55ff26c69`。工作台保留在端口 8765。

- 汇总与可复算脚本：`.franka-player/tracking-diagnostics/probe-20mm-analysis.json`、`analyze-probe.py`
- 跟踪曲线：`.franka-player/tracking-diagnostics/probe-20mm-tracking.png`
- 原始控制样本：`runs/cap/20261116T134937Z-session-bdca6a66/control-traces/2d8d0240aa4f4429ad2a82f1a54af22c.npz`
- 只读负载遥测：`.franka-player/tracking-diagnostics/readonly-load.json`
- 软件通过不等于跟踪验收通过；本轮未完成绿色方块抓放。

## 2026-11-17 排查方向调整

用户咨询工程师后明确要求不测定负载、不进行参数微调。因此取消此前质量/重心辨识方案，前文所述“下一步补齐工具动力学配置”不再是当前执行计划。此前日志只支持存在稳态跟踪偏差，没有证明负载是原因。本轮仅核对源码和已保存日志，未修改控制参数、未执行物理动作。

当前桥接入口与 panda_py 的 `moveToJointPosition` 都使用关节 PD 力矩控制循环；它们与 libfranka 的关节位置运动生成接口属于不同调用路径。已保存的 2 cm 日志中，末段参考关节位置固定、参考速度近零；实际关节位置均在 FR3 虚拟限位作用区之外，记录的命令力矩远未到幅值上限。这些检查未发现足以解释残差的时间曲线截断、错误限位或力矩幅值饱和，不能替代后续控制路径核查或物理验收。
