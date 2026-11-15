# RoboL2L · Franka Single Arm Player

独立真机实验分支 `Franka-single-arm-player`。以 ASPIRE 的 **observe → reason → act → verify → recover** 为核心，只导入 AC / C 经验，不运行训练、AC/V、TG 或仿真 seeds 环路。原训练仓库保留在 main 与 Git 历史。

## 立即查看面板

Python 3.10+，仅标准库，无需安装依赖：

```bash
cd /root/codebases/pengbo/RoboL2L
python3 -m franka_player --port 8765
```

服务仅绑定服务器的 `127.0.0.1`。在自己的电脑建立 SSH 隧道后打开 http://127.0.0.1:8765 ：

```bash
ssh -N -L 8765:127.0.0.1:8765 -p 2222 zizhuo_wang:litchi_data_015@114.67.229.27
```

这只是网页访问；本机不运行模型、仿真或机器人程序。

1. 点击“加载实验”，输入任务与物理成功条件，或载入 `examples/*.json`。
2. 导入 AC、C 的 Markdown/TXT 经验；原文与 SHA-256 冻结到实验。
3. 首次选择 **演示**，点击开始，查看流程高亮、工具证据与事件。
4. 演示结局选择“请求人工帮助”可检查：等待处理 → 输入回复 → 重新观察 → 继续。
5. 暂停在当前调用结束后生效。此时可以改 API / 模型 / 推理深度，再继续。
6. 先结束当前暂停/等待中的尝试，才能切换下一个或载入其他实验。
7. 导出包含全部实验、各次尝试、经验与配置历史的 JSON。导出包是记录归档，不是实验定义；单任务定义格式见 examples。

## 当前实际能力与留空部分

- 已实现：中英切换、实验创建/载入/选择、经验导入、持久化、流程图、暂停/继续、人工消息、动作预算、记录导出。
- 演示 fixture 只验证软件流程，不调用模型、不连接硬件、不运行仿真；演示 completed 不代表物理成功。
- 已实现 OpenAI-compatible Chat Completions 模型传输；API/model/station 默认空。仅在真实运行且适配器通过校验后使用。不同服务的 reasoning_effort/JSON/image 支持需自行核实；未做真实 API 调用验收。
- **Franka 硬件适配器尚未实现，真实模式默认阻止启动。** 本仓库没有控制真实机器人或完成真机验证。
- 全局相机、腕部相机、标定、IK/规划、碰撞检查、限位与急停均由后续站点适配器负责。
- 当前工具白名单只有单臂 `cap_move_to_pose` 与 `cap_set_gripper`。不自动 Home、不自动物理复位、不执行 Agent 生成的任意源码。
- 会话内上下文随工具证据保留；人工回复后重新观察。进程重启将未完成尝试标为 interrupted，绝不自动续发运动。

## 与 ASPIRE 的对应与区别

ASPIRE 当前 System 2 使用持久 CAP/MCP 会话、模型选择工具、工具返回证据、模型诊断恢复。本仓库复刻这一控制结构，保留 Runtime 边界；**尚未直接连接 ASPIRE MCP**。
本面板的暂停、人工帮助确认、实验队列和配置历史是本项目增加的操作层，不冒充 ASPIRE 的既有摆场状态机。
当前采用 OpenAI-compatible JSON 决策循环，未复刻 Codex CLI 的全部工具、上下文压缩和技能自动写入能力。
AC/C 仅作为显式导入的上下文，不启动 Coach 或任何训练。

来源：
- https://github.com/NVlabs/ASPIRE/blob/main/docs/system2.md
- https://github.com/NVlabs/ASPIRE/blob/main/AGENTS.md
- https://github.com/NVlabs/ASPIRE/blob/main/src/cap_harness/agent/mcp.py
- https://github.com/NVlabs/ASPIRE/blob/main/src/cap_harness/agent/session.py

## 后续接口

见 [接口契约](docs/runtime-contract.md)。服务器安装自有适配器后，传入：

```bash
python3 -m franka_player --runtime-factory your_station.runtime:create_runtime
```

模型密钥只读取服务器环境变量（默认 `ROBOT_MODEL_API_KEY`），不允许在面板上传密钥。
设置支持视觉输入/JSON 输出的模型；observation.images 中的内联图像会传给模型。
经验与证据可能含研究数据，导出前按自己的共享范围检查。

## 验证

```bash
python3 -m unittest discover -s tests -v
```

仅软件测试：fixture、状态机、并发暂停、经验快照、HTTP 访问限制。不会连接机器人、模型或仿真。

## 文件

- `franka_player/core.py`：持久实验状态与顺序闭环。
- `franka_player/runtime.py`：工具契约、模型传输、未配置/演示后端。
- `franka_player/server.py`：仅 loopback 的 HTTP API。
- `franka_player/web/`：无需构建的中英面板。
- `.franka-player/`：运行时记录，默认忽略，不提交。
