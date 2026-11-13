# Oracle CPU worker 与 GPU 场景预算分离

状态：本地实现及软件回归完成；尚未部署，未更改正在进行的六任务复验。无真实MuJoCo对照结果，不能宣称吞吐提升或原生结果等价。

## 已实现

启用`native_parallel.cpu_only_workers=true`后：

- 一个重seed仍原子预约5个常驻场景、5个CPU额度和5份内存估计，但只占1个GPU场景。
- 主进程借用组内GPU分区，四个Oracle worker各借用一个CPU分区；分区不能互相挤占，也不重复收费。原继承文件锁的死亡/取消释放方式保留。
- `max_scenes`表示包含CPU在内的总常驻场景数，可以超过32；新增`max_gpu_scenes`始终不超过32，跨所有GPU合计检查。每卡额度仍单独生效。
- 未显式给定总场景和CPU额度时，新模式使用可见CPU数量；内存沿用现有估计预算机制。部署前仍须核对实际可用资源和容器限制，不能把可见资源等同于空闲资源。
- 调度器和显存准入按实际GPU场景权重计费，重seed在新模式下权重为1；CPU/内存仍由共享预算整组约束。
- worker进程设置`CUDA_VISIBLE_DEVICES=''`、`MUJOCO_GL=disable`，移除EGL设备选择；仅允许公共`open_worker_context`入口获得CPU计费。
- worker使用同一个原始adapter的seeded reset、静置和控制器，通过其已有env_factory扩展点创建`ControlEnv`，关闭相机观测和渲染。仅该私有worker适配器不构造RGB-D公开观测，不伪造图片；主进程原图像检查不变。
- worker初始化后检查原生环境未启用渲染、未创建渲染上下文。AC/Player/V、任务配置、资产及Oracle判定阈值未改。

## 后续运行配置

以下是运行调度配置，不是任务或generator配置。保留4个worker及32个全局GPU场景；8张卡各最多4个GPU场景。资源清单应与实际可用GPU匹配。

```json
{
  "native_parallel": {
    "cpu_only_workers": true,
    "workers": 4,
    "reserve_worker_groups": true,
    "max_gpu_scenes": 32,
    "gpu_limits": {"0":4,"1":4,"2":4,"3":4,"4":4,"5":4,"6":4,"7":4}
  }
}
```

新模式不要继续从旧启动脚本硬编码`max_scenes=32,max_cpu_tokens=32`，否则仍然只能预约6个完整组。`run_job_graph`的`resources`应与每卡GPU场景额度一致，`slots`是同时运行的主作业数。CPU与内存充足时允许超过6个seed；实际并发取GPU、CPU、内存和作业上限中的最小值。

旧预算目录不能直接变更policy；旧作业结束并释放额度后，再使用新配置。不得另开独立预算目录同时跑大量新作业以绕过全局32 GPU场景限制。

## 软件证据

- 完整测试：1247项，OK，148项原生依赖skip。日志`.test-temp/cpu-gpu-split-suite.log`。
- 此后补充测试的7项专门回归全部通过，覆盖：80总场景/16组只占16个GPU场景、CPU额度不足拒绝整组、4个CPU分区与1个GPU分区不可超借、跨GPU合计32限制、8组seed调度屏障同时进入、GPU隐藏与关闭渲染、worker入口传递及初始化器限制。
- 上述8组屏障是调度层软件测试，不是8个真实机器人仿真通过的声明。

## 原生验证仍需完成

使用同一冻结公共代码和不变配置/seed，比较原渲染入口与CPU worker的初始qpos/qvel、控制器、模型物理参数以及相同局部检查结论；检查4个worker均无渲染上下文/GPU进程占用。随后用超6组联合运行验证32 GPU上限、CPU/内存上限、取消回收，以及吞吐。此侧聊未启动上述新实验，也未重启主线程复验。

修改文件：scene_budget.py、acceptance.py、native_parallel.py、native_parallel_context.py、native_context.py、新增native_headless.py；专门测试为test_cpu_gpu_scene_budget.py与test_native_headless.py。
