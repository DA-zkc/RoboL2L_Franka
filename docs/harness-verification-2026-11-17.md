# Harness 实机验证：2026-11-17

本轮在用户授权下连接实际 FR3、RealSense 和 Gemini，通过唯一 StationRuntime 派发。17 个已声明支持的公开接口中，16 个获得实际成功返回；`close_gripper` 已执行并接触物体，但未取得成功夹持收据。持物运动、持物释放及完整绿色方块入盘任务尚未通过。**这不是整套任务验收通过的报告。**

## 当前状态

20:01:58 的 franky 下降动作触发 libfranka `ControlException / cartesian_reflex`。控制通信成功率为 1.0。此后没有派发任何机械臂或夹爪动作，没有调用错误恢复或 Home；只重载软件以显示错误并读取状态。Runtime 保留停止状态。最后一次公共状态读取 TCP 约为 `[0.55410, -0.12829, 0.06108] m`，夹爪开口约 80 mm。

错误前目标 TCP 为 `[0.55592, -0.12648, 0.05184] m`；原生控制轨迹末尾实测 TCP 约为 `[0.55379, -0.12820, 0.06058] m`。这些是未完成动作的中途位置，不能当作终点跟踪误差。反射说明控制器检测到了接触/外力异常；具体接触部位尚不能仅凭这份记录确定。图像和目标点云提示需要继续处理遮挡下的抓取几何，不能用调高碰撞阈值代替定位。

## 实际成功的通路

| 类别 | 接口/功能 | 证据 |
|---|---|---|
| 状态和任务 | `get_task_context`、`get_robot_state`、`get_observation` | panda_py、franky 均连接真实设备 |
| 视觉 | `segment_text`、`segment_points`、`mask_to_point_cloud`、`crop_point_cloud`、`estimate_geometry`、`localize_object` | SAM3 + 当前标定 RGB-D；绿色方块、白盘的真实图像 |
| 抓取候选 | `generate_grasps`、`select_grasp` | Contact-GraspNet 正式权重；最高得分选择成功；top_down 无匹配时如实返回空 |
| 规划运动 | `solve_ik`、`plan_motion`、`execute_trajectory` | 两后端均有真实 20 mm 运动及实际收据 |
| 夹爪位置 | `set_gripper`、`open_gripper` | 两后端实际半开和全开，不是仅返回完成文案 |
| 工作台 | 两相机 RGB/深度实时流、冻结像素定位、区域测量、证据图片读取 | 实际图像及 HTTP 返回 |
| 派发管理 | 相同请求去重、暂停/继续边界 | 重复请求未增加派发次数；暂停/继续不恢复已停止的控制器 |
| 模型执行 | gpt-6-astra，medium，生成程序并调用公开 API | 实际向上 20 mm；没有注入预制程序；只是运动诊断，不是自主抓放成功 |

| 后端及动作 | 位置偏差 | 姿态偏差 |
|---|---:|---:|
| panda_py：20 mm 运动 | 1.493 mm | 0.5604° |
| franky：20 mm 运动 | 0.081 mm | 0.00514° |
| franky：60 mm 抬升 | 0.040 mm | 0.00484° |
| franky：真实模型生成的 20 mm 探测 | 0.047 mm | 0.00535° |

这些是各次测量，不是重复精度或两后端性能排名。没有放宽终点精度阈值；正常结束的动作以偏差提示形式反馈。

## 本轮修复

- 移除 franky C++ 桥残留的人工轨迹规模/动态上限，与已取消限制的 Python 层对齐，重新构建原生桥。真实机器人关节行程、原生动态约束及碰撞判断仍使用真实模型。
- 自动排除图像中的机器人本体及 RGB-D 无效深度边界，避免把自身手指误当成环境障碍。使用当前机器人投影生成 SAM3 点提示，保留查询、覆盖图和点云记录。
- 完全打开时，测量行程略超过名义 80 mm 不再破坏公共 `[0,1]` 夹爪类型；原始毫米数保留。
- 同一运行中已选目标的基座系几何在手遮挡后保留来源；环境深度继续刷新，释放/更换标定时清除目标。没有将旧 mask 配到新深度上。
- 明确失败的抓取不再被误当作未知控制器异常。
- `close_gripper()` 原先把视觉估计宽度当作精确夹持宽度：本次估计 39.04 mm，实际接触 49.36 mm，原生返回失败。已改为原生力控接触闭合（速度 0.02 m/s、力 5 N 不变，目标宽度 0，接触范围来自标定最大行程），仍要求设备报告抓住。**此修复尚未完成实机成功验证：在再次闭合前，下降动作触发了反射保护。**
- 控制异常原因传递到 API 和中文面板。真实 ControlException 归为已中止的控制失败；网络失联等无法确认的终态仍保留 unknown。历史收据原样保留。
- 轨迹预览在整条实际时间曲线上抽样并包含末端，修正回复压缩只显示前 60 个采样点的问题。

用本次真实 ControlException 的诊断数据做了软件回放，确认中文原因保留、控制失败分类正确、后续派发停止；这属于软件验证，不是新的实机运动。没有修改负载、控制增益或机器人碰撞阈值。

## 尚未通过及下一步

1. 从当前双相机观测定位具体接触原因，验证抓取位姿与手指实体几何；本轮诊断用的几何中心抓取不属于自主 CaP 成功证据。
2. 在现场解除接触并明确继续后，验证修正后的力控抓取、实际持物抬升和释放；必要时回到另一观察位姿补充可见几何。此次没有自动尝试恢复。
3. 再跑完整的真实模型自主绿色方块入盘闭环。

`step`、`go_home`、`move_to_pose`、`move_to_joints`、`move_synchronized`、`set_grippers`、`plan_synchronized_motion` 当前仍明确为 unsupported，没有计入上述 17 项支持列表，也没有伪称已执行。

## 原始记录

- [调用结果、参数与收据](../runs/harness-verification/current.json)
- [停止后的只读状态](../runs/harness-verification/stopped-state.json)
- [停止后的全局相机图像](../runs/harness-verification/stopped-global.jpg)
- [控制轨迹](../runs/cap/20261117T120130Z-session-65420f5b/control-traces/ddb50e345bca4247b16db916a4dcc21d.npz)
- [Runtime 事件](../.franka-player/panel/sessions/0447c622a0dc4617a29d4b709da8633d/hardware/events.jsonl)
- [真实模型程序和反馈](../.franka-player/panel/sessions/0447c622a0dc4617a29d4b709da8633d/hardware/cap/9d1a52039a7e470ebeaf3fb5c4c8adbb)

夹爪接口语义参考：[libfranka Gripper 官方接口](https://frankarobotics.github.io/libfranka/0.16.1/classfranka_1_1Gripper.html)。
