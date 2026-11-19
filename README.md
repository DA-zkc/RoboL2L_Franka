# RoboL2L · FR3 Deployment

部署 Player 使用与 RoboL2L 一致的 ASPIRE `CapApi`、公共类型和 `ProgramExecutor`。设备与执行记录由唯一 `StationRuntime` 管理；FR3 在实验启动时选择 `panda_py` 或 `franky`，现有驱动负责双相机。默认不连接硬件、不启用运动；真机任务使用单独授权的实验入口。

CaP 每轮直接接收相机 RGB 图像、机器人状态和执行反馈，自行选择是否调用 **SAM3、RGB-D 点云/定位、Contact-GraspNet、IK/轨迹规划**。这些工具没有强制先后顺序；运动与夹爪入口不隐式建模、不做模型碰撞拦截、不要求抓取目标登记或软件持物一致性。任务输入只有语言、公开接口、观测、状态和执行反馈；人工 ROI、历史坐标、脚本 fixture 与评分真值不进入自主验收。

## 入口

- [基础 CaP、真实模型与版本记录](docs/basic-cap.md)
- [感知环境、权重、只读回放和当前观测](docs/automatic-perception.md)
- [硬件工作台与 Runtime 边界](docs/hardware-workbench.md)
- [人工可视化面板与操作说明](docs/operator-panel.md) — `scripts/start-studio.sh`，打开 http://127.0.0.1:8770/
- [实验前选择 panda_py / franky](docs/robot-backends.md)
- [旧实验面板与兼容入口](docs/legacy-console.md)：保留既有数据和 `franka_cap` 调试工具。

```bash
.venv/bin/python -m robol2l_deploy.cap.cli mock
.venv/bin/python -m franka_player.server --hardware-mock --hardware-motion --port 8767
.venv/bin/python -m unittest discover -s tests
```

首个命令默认使用明确标注的测试模型，不能作为真实模型或物理成功的证据。真实模型 mock 验证使用 `mock --codex-model MODEL --validate`；真实图像使用 `visual`，不接受 fixture。

## 模块

| 模块 | 职责 |
|---|---|
| `cap_harness` | 固定 ASPIRE 版本的公共 API、类型、执行器与模型 provider 客户端/服务 |
| `robol2l_deploy/cap` | Runtime adapter、隔离执行网关、模型调用、程序版本和反馈 |
| `robol2l_deploy/providers` | CaP 按需调用的感知工具、同帧绑定与证据；场景建模仅保留为离线工具 |
| `robol2l_deploy/adapters` | FR3/panda_py、相机、mock 与只读回放 |
| `robol2l_deploy/runtime.py` | 唯一派发、计划登记、暂停边界、结果收据和状态 |
| `franka_player` | 工作台、实验组织和兼容入口 |

AC/C 为显式导入的不可变快照；这里不运行 AC/V、C/TG 或仿真训练环路。软件通过、真实图像推理通过、物理任务成功分别记录。当前交付不声称完成真机抓放。
