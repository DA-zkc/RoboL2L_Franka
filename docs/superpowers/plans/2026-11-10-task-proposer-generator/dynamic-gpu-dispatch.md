# 公共矩阵动态 GPU 派发（2026-11-12）

本文件记录公共调度实现与迁移约束，不代表 U05 资格化通过，也不授权改变当前正式运行。

## 实现边界

- `acceptance.run_job_graph` 接收显式 `execution_devices` 后，共享一个资源队列；任意 ready job 可在任意声明 GPU 的空闲槽派发。按 task_case 轮转机会，保留依赖、扩展及恢复规则。
- 独立 calibration/qualification 文件入口默认 `resource_policy=dynamic`。总场景并发为资源容量总和与32的较小值；显式并发不能超过此界。每卡容量仍由 `resources` 声明，重复物理 GPU 别名会被拒绝，不能靠改名字绕过容量。直接业务 `run_calibration_matrix` 仍只有显式传 inventory 才启用动态池，不增加原业务worker容量。
- 队列中的原 `job.resource` 是来源声明，保留在指纹及展开图。实际执行副本使用本次 resource；结果同时记录 `declared_resource`、`resource` 和 `resource_allocation`。最后一项是派发分配事实，不宣称发生了新的仿真。
- 分配通过线程局部 `ContextVar` 进入实际 compile/verifier callback。父进程不修改 `os.environ`、callback runtime_lock 或冻结文件；每个子进程单独构造 CUDA/EGL 环境。
- compile、prepare_inputs、global、seed、capture、assemble_registration、register 均写实际分配到新请求；子进程在仿真依赖导入/场景打开前核对真实环境，并在执行回执记录 `execution_device`。原 registration 工具文件字节不改；其 GPU 参数接实际分配，独立 child 恢复显式 EGL ID 后才开场景。

## 真实证据与缓存

编译来源的 runtime lock/code/config/policy 不因派发硬件变化而替换。GPU 分配不是任务语义或 checker 算法版本；原生 verification 的语义缓存键只排除请求顶层 `execution_device`，其余输入全部保留。

因此同一完整输入与冻结代码的有效旧缓存可原样复用：其 `request`、native receipt 和原 GPU 均不改写。新排队槽只是核验/消费这份缓存。显式 device 请求必须具有一致的实际 execution receipt；不允许给旧结果补写一个新 GPU 冒充重执行。legacy 无显式 device 的请求仍依据原 runtime 默认硬件解释。

compile 恢复完整 receipt，不重复仿真。旧未完成 attempt 保留原 request 和部分证据；重试是新编号 attempt、新 device request 与同一 device environment，不复用旧 request 搭配新环境。

代码、runtime、配置或 policy 变化仍会改变语义输入并拒绝直接复用。新算法与旧算法结果不能只因相同 task/seed 就合并成功。现有 b26 正式图及冻结代码未由本次实施修改或停止。

## 显存准入（可选）

`gpu_memory_policy` 可显式配置 `reserve_mib`、`per_scene_mib` 和可选 `poll_seconds`（默认0.5s）。数值属于部署准入参数，须按真实场景测量决定，代码不猜预算，不改变任务生成范围。

准入从 `nvidia-smi --query-gpu=index,memory.free` 获取真实空闲显存，保留运行储备及上次读数之后的新 dispatch 预留。下一次真实读数替代这些预留，避免把已运行场景的显存重复扣算。某卡余量不足可使用其他卡；全部不足则每0.25s等待并维持 heartbeat，而不是失败任务、删减对象或降低检查标准。硬件读数失败明确抛出错误。这是尽力避免显存压力的准入守卫，不承诺预测所有初始化阶段的峰值。

准入检查与派发之间若读数改变，调度重新等候，不占槽、不丢 job。已有主图、补槽、diagnostic、其他用户进程不会被此实现终止。

## 部署与迁移检查点

1. root 协调现有主图/补槽/diagnostic占用，列清继续、结束或等待的PID及容量；不能让新32槽叠加旧场景后仍声称总32。
2. 冻结包含新的父/子执行代码与公共算法的统一版本，保留原48保护文件hash。默认动态入口不能假定旧冻结child已经支持新device receipt。
3. 只在同一完整语义输入下恢复现有 checkpoint/native cache；恢复时检查内容hash与执行来源，保留真实旧设备。跨算法版本另行重验受影响检查，不写成功标记迁移。
4. 使用单独新输出目录、真实资源清单及实测显存预算部署；原证据目录保持可审计。单次32并发合同或CPU子进程环境测试不是完整native seed资格。

## 已执行测试

新增行为覆盖：同原GPU绑定的40个ready job实际首批32并发跨8卡、每卡不超过4槽；旧checkpoint不重标GPU；真实两个CPU子进程线程环境隔离；同一冻结runtime的两个真实compile child分别得到0/0与4/1 CUDA/EGL；所有6类verifier操作的实际设备传递与缓存原来源保留；registration实际GPU/EGL；旧不完整compile attempt迁移；显存阻塞换卡/等待/heartbeat、二次准入竞态、预留不双扣，以及矩阵32槽上界。

完整软件回归结果由实施agent及root记录；上述CPU-only/协议测试不声明真实原生物理或U05通过。
