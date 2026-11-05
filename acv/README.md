# Assistant Coach: P → AC → P

**1105 更新：** 本文下方说明保留的单轮接口。新的 `python -m acv loop` 在它外面增加 Naive V、最多五轮的同任务族 A2A 修订，以及持久 AC 库、C/Meta→TG 外循环，见 [1105 协议](../docs/1105-loop.md) 和 [交互看板](../dashboards/1105-loop.html)。原五版 prompt 与 Player 实现保持不变。

这是合作者 `player/` 之外的经验交接层。Player 仍使用官方 ASPIRE worker 和原有 PRE-A → code → PRE-B → run → POST 门控、版本规则、unseen 检查与任务反思。此包通过现有接口使用 `player/`，不修改 Player 的执行协议。`player/` 是 main 中唯一的 P 实现。

一个循环由以下步骤组成：

1. 冻结任务、campaign 设置、模型/推理深度声明、Player 与 ASPIRE 源码及共享技能指纹，用现有 `player.cli.stage_worker` 准备无 AC 的基线提示词。
2. 调用方通过已有宿主启动一个新 Player 会话。完成后，`index` 调用原有 `player check --final` 对应的只读审计，索引账本、PRE/POST、结果、任务反思及所引用证据。
3. 独立 Assistant Coach 读取索引和第三版 prompt，输出候选 JSON。它不执行机器人动作。
4. `stage` 封存候选，只取 `guidance.strategic` 和 `guidance.tactical`，通过原有 `dispatch worker --note` 接口准备新 Player。
5. 调用方使用相同模型和推理深度，在新的 Agent 会话执行第二个 Player；`report` 只读取结果。

上述单轮接口没有外层 V Agent、自动复验、自动重跑或预算追加；新的 loop 入口使用确定性 Naive V。上游 Player/ASPIRE 自身的检查与版本政策仍由上游负责；此包不会调用 `player run`、`probe`、`validate` 或派发模型。上游模板中的协调器验证、技能晋升等说明不构成本包自动执行这些动作的授权。

## Prompt

五份英文源 prompt 都保留在 `prompts/`；当前入口固定默认第三份 [`03-branch.md`](prompts/03-branch.md)，内容保持不变。其他四份仅保留为可审阅版本，不自动展开五组实验。第三份中的 V 是历史措辞，当前 P→AC→P 入口不实现该角色，也不据此声称经验已验证有效。

候选 JSON 必须含 `guidance`、`reconstruction`、`diagnosis`、`audit`、`predictions`。`guidance` 恰好包含两个非空字符串 `strategic` / `tactical`；`predictions` 恰好两项，每项含 `trigger` / `behavior` / `evidence`。重建、诊断、审计与原程序只供 AC/协调者使用，不复制到新 Player。JSON 结构检查不能判断自然语言是否泄露答案，调用方仍应审阅两段经验。

## 使用

部署参数与任务清单放在仓库外。先用原有 `player init` 初始化基线 campaign，显式设置适用的 seed/验证政策；不要复用已经学习过的 task 目录。下面的变量由调用方填入：

```bash
python -m acv --root /private/cycles/example freeze \
  --aspire-root "$ASPIRE" --run-root "$BASELINE_RUN" \
  --benchmark "$BENCHMARK" --suite "$SUITE" --task-id "$TASK_ID" --gpu "$GPU" \
  --model "$MODEL" --reasoning-effort "$EFFORT"
```

`freeze` 返回已生成的基线 worker prompt 路径。使用已有宿主读取该文件，明确指定模型与推理深度，启动全新 Player 会话。此处只冻结宿主应遵守的模型契约，不冒称已经审计了实际模型、token 或会话身份。

基线按上游协议结束后：

```bash
python -m acv --root /private/cycles/example index
```

独立 AC 会话读取 `coach/prompt.md`、`coach/assignment.json` 与 `history.json` 列出的文件，产出 `/private/candidate.json`。索引不递归打包整个实验，不提供宿主私有会话或凭据；记录是公开分析，不是隐藏思维链。审计失败、缺失反思、源证据被改写或存在未结束 PRE/POST 时拒绝交接。

审阅候选后：

```bash
python -m acv --root /private/cycles/example stage \
  --candidate /private/candidate.json --run-root "$NEW_GUIDED_RUN"
```

新 campaign 路径必须不存在，并与基线、AC 私有目录分离。框架仅写入相同的 campaign 设置、该任务的声明、空白代码目录和两段经验，然后调用上游 prompt staging；不复制基线程序、任务分析、调试记录或技能提案。需要变更 GPU 时可显式加 `--gpu`，其余任务/seed 设置和模型契约保持一致。

Player 会继续读取上游原本提供的共享机器人技能。因此“只新增经验”指两边使用相同的既有基础能力，第二个 Player 不继承第一个 Player 的任务程序；不宣称它完全没有上游技能。循环期间应冻结共享技能库与源码：若基线后发生技能晋升、源码修改，交接将拒绝，避免把额外变化混入 AC 效果。

`stage` 返回新的 worker prompt 路径及同一模型契约。调用方负责用**另一全新 Agent 会话**执行，不得 resume 基线会话。框架不创建模型会话，也不声称做到了 OS 级隔离。

```bash
python -m acv --root /private/cycles/example report
```

报告分别列学习 episode 的结果条数、unseen episode 的结果条数、版本数及缺失结果数；它不把一次版本 launch 当作一个 episode。结果条数不是完整物理费用账本：无回执的中断可能已经消耗预算。协调器 held-out 验证不在此账本内，不合并或冒充学习成本。

## 保存与失败处理

候选、来源索引、两段经验和交接回执均封存，重复写入不同内容会被拒绝。只读报告不修改 Player 记录。初始化或 staging 失败时保留已写文件供检查，不删除用户目录、不自动重新派发或复验。先检查失败状态，再由调用方选择一个新的目标目录处理。

原始实验数据、部署配置、模型凭据、运行日志、生成看板及循环目录均不属于应提交的框架源文件。本包只发布 Python 代码、通用 prompt、文档与人工 fixture 测试。

## 离线检查

```bash
python -m unittest tests.test_acv_campaign tests.test_player_gates tests.test_player_parts -v
```

测试复用 Player 自带的 fake cap-harness，不启动模型、真实仿真或验证实验。覆盖完整的人工 P→AC→P 交接、空白代码、提示词继承、源记录不可变、共享技能变更拒绝、结果分账以及不覆盖现有目录。
