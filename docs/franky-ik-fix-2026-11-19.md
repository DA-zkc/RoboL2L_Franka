# franky 收尾与 FR3 IK 修复 · 2026-11-19

## 修改

- `native/franky_station.cpp`：冻结曲线主体继续用于一致的预览与执行。曲线结束后，以其零速度终点初始化上游 `franky::JointMotion`，由原版 `WaypointMotion` 完成终点保持和 `MotionFinished`。生产代码不复制上游的 10 ms 常量，不添加实测误差验收或等待超时。参考状态只用于衔接命令曲线；真实 q、q_d、dq、力矩仍原样保存到 trace。
- `robol2l_deploy/adapters/franky.py`：控制配置记录实际完成方式 `franky.JointMotion`。原生完成报告区分曲线时长与控制时长。
- `franka_cap/planning.py`：使用 SLSQP，将六维目标位姿作为等式约束；用相对 seed 的关节限位对数屏障距离选择七轴冗余解。物理上下限直接来自现有 URDF，没有固定安全边距。相同位姿保留原 seed；确实处于边界的 seed 使用该轴范围中点作为优化偏好。备用 least-squares 仅提供初值，不把近似解直接当成成功。
- `robol2l_deploy/adapters/fr3.py`：公开 IK 返回每个关节距上下限的较小距离，单位 rad，以及原有的位姿残差。

franky 的 `JointMotion` 接收关节目标，不代替公开 API 所需的离线 `solve_ik`。因此复用其收尾实现，保留基于本项目 FR3 URDF 的离线求解。底层设备错误、暂停和单 Runtime 调度语义保持不变。

## 软件证据

使用 CaP `546951662acb4600bc4b2e563feb1139` 的 v05 起点与目标回归；没有构造真实 Robot/Gripper。

| 项目 | 结果 |
| --- | --- |
| 原第5关节目标 | 2.8762999999992642 rad，几乎等于 URDF 上限 2.8763 rad |
| 新第5关节目标 | 2.8590000478846496 rad |
| 新第5关节距上限 | 0.017299952115350514 rad，优化结果，不是配置门槛 |
| 目标位置 / 旋转残差 | 9.82e-16 m / 1.96e-15 rad，仅表示数值 FK 一致 |
| 关节目标曲线 / 控制时长 | 2.66027 s / 2.672 s |
| 笛卡尔路径曲线 / 控制时长 | 16.74828 s / 16.760 s；既有逐路径节点停稳行为 |
| 关节目标滤波模型最大速度：曲线末端 → 控制末端 | 5.72e-4 → 2.68e-6 rad/s |
| 轨迹位置相关速度范围 | 两条路径均通过 libfranka `JointVelocityLimitsConfig` 按本地 URDF 计算的范围检查 |

原生回放还覆盖持续 0.004 rad 跟踪偏差，确认它仍作为反馈而非项目阻断条件；调用方提供的采样轨迹也使用同一原版收尾。Python/native 采样曲线最大差异 8.88e-16。

通过 41 个不同的软件单测（两批运行有重叠）以及 3 个原生离线检查脚本。覆盖此次失败路径、上下限与边界 seed、不可达目标、接口兼容、真实错误传播及不自动恢复。测试中有关误差、间隙、保持时间的断言只用于回归验证，不进入 Runtime 执行策略。

```bash
.venv/bin/python -m unittest tests.test_ik_joint_limits tests.test_franky_adapter tests.test_execution_only_harness tests.test_aspire_api_parity
.venv/bin/python -m unittest tests.test_cap.GeometryTests tests.test_numeric_policy_removal
.venv/bin/python -m tests.check_franky_binding
.venv/bin/python -m tests.check_native_samples franky
.venv/bin/python -m tests.check_fr3_motion_regression
```

本次没有读取现场硬件、执行运动、恢复故障或重启工作台。原生库已按 `scripts/build-franky.sh` 编译并原子安装；**当前运行中的工作台仍持有旧库，需要在下一次实验前重启服务才能加载修复**。本次未改变连接/动作使能状态。软件结果不代表真机已验证。

## 参考

- [固定版本 franky WaypointMotion 原版收尾](https://github.com/TimSchneider42/franky/blob/f88f0e9b8f598d7c537b4e727e4411e67c95e017/include/franky/motion/waypoint_motion.hpp)
- [Franka 轨迹终点条件与位置相关速度范围](https://frankarobotics.github.io/docs/robot_specifications.html)
- 本次构建文件及二进制 SHA256：`.franka-player/native/python/franky-build.json`。
