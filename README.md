# RoboL2L Player

本项目以 zhenyi 开发的 `player/` 作为唯一的 **P（Player）**：在官方 ASPIRE worker 上增加分析记录、强制执行门控和任务反思。`acv/` 在其外层提供 **P → AC → 全新 P** 的经验交接。

Player 继续使用官方 ASPIRE 的任务学习、程序执行和验证流程；Python 包负责记录、检查与提示词准备，不自动派发模型。

## Player 的学习与记录

每版程序遵循：

**PRE-A（方案与依据）→ 编写代码 → PRE-B（风险、预测与检查点）→ run → POST（实际结果与证据）**。

- PRE 门要求记录齐全、程序 hash 匹配且静态检查通过，才允许启动官方 `cap-harness run-batch`。
- POST 门要求上一轮完成结果复核，才允许继续下一版。
- 保留官方 ASPIRE 的版本与开发/unseen 检查规则，任务结束后写任务反思。
- `player_events.jsonl` 是带 hash 链的原始账本；`learning_journal.md`、`attempts.jsonl` 是派生视图，`task_reflection.md` 保存任务反思。
- `player check --final` 审计程序、账本、结果、unseen 检查及最终材料；记录门控本身不证明经验有效。

详细流程、版本规则、适用边界及命令见 [Player 设计说明](docs/player-design.md)。

## 使用入口

需要一个已经配置好对应 benchmark 环境的官方 ASPIRE checkout；运行模型和仿真仍由现有宿主及 ASPIRE 承担。源码方式无需安装本项目：

```bash
python -m player --help
python -m acv --help
```

在已有、尚未开始该任务的 campaign 上准备 worker 提示词，例如：

```bash
python -m player --aspire-root /absolute/path/to/ASPIRE \
  --run-root /absolute/path/to/campaign --benchmark libero-pro \
  --suite libero_goal_swap --task-id 3 --gpu 0 dispatch worker
```

此命令只生成提示词和来源记录，不启动模型或仿真。调用方通过现有宿主启动新 worker 会话，遵循生成的提示词。初始化与协调器入口见 [Player 命令说明](docs/player-design.md#commands)。模型、推理深度、GPU、seed 和预算由实际实验显式指定。

打包后的命令为 `robol2l-player` 和 `robol2l-acv`，发行包名为 `robol2l-player`。

## Assistant Coach 交接

`acv/` 冻结基线设置与源码/共享技能指纹，索引 Player 已完成的记录，准备独立 AC 的输入，再把候选中的 `guidance.strategic` 和 `guidance.tactical` 交给同配置的新 Player。

五版 AC prompt 均保留，当前默认第三版。新 Player 不继承基线程序；两边仍使用相同的官方基础技能。候选重建、诊断、审计和预测不作为新 Player 的输入。

当前入口不实现外层 V、C、TG 或两级经验库，也不自动运行模型、复验或追加预算。报告区分学习结果与 unseen 结果，不把交接完成当作经验有效。完整操作见 [AC 框架说明](acv/README.md)。

## 检查

```bash
python -m unittest discover -s tests -v
```

测试覆盖 Player 门控、记录、审计、lint、提示词准备及 AC 交接，使用 fake cap-harness，不启动模型或仿真。有相邻 ASPIRE checkout 时额外检查实际 runtime 规则一致性；没有时相关测试明确跳过。软件测试不代表任务解题或迁移效果。

## 代码与历史

- `player/`：唯一 P 实现，保留 zhenyi 的原始代码与 prompt。
- `acv/`：AC 经验交接、五版 prompt 与不可变来源记录。
- `docs/player-design.md`：Player 协议及使用说明。
- `tests/`：Player 与 AC 的离线测试。

旧 `actor/` 实现、专用配置、工程脚本、报告及重复源码快照已从当前 main 移除；历史可从 [清理前提交 69a5cc2](https://github.com/Wzz-D/RoboL2L/tree/69a5cc2e2f102b6cbb6d5957ccf5e27a3ae3bb10) 查询。旧实验成绩不作为当前 Player 的验收结果。

运行日志、实验产物、部署配置与凭据保存在源码仓库之外。
