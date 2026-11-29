# Gemini 305 腕部相机接入 / Wrist camera integration

## 当前标定更新 / Current calibration update（2026-11-29）

用户采集完成后要求更新。会话 `wrist-panel-20261129T114118.608613Z` 含 12 组拟合和 3 组独立验证，采用原 14×9 标定板、20 mm 方格、15 mm 标记。三组均通过默认 2 px / 3 mm / 1°，最大验证误差分别为 1.563 px、0.654 mm、0.157°。当前状态为 `validated`。

当前基准文件 SHA-256 为 `8faff23a6003b8a385664e1c4e041715e34879b6b6cc5df7195441c8caf4bd08`，候选 SHA-256 为 `3bcbbb0626ee30a1f98340e68b8ca04b8d42c2a32b1b728c36f676fec3ee753b`。控制台配置和工作台同值副本已更新，旧基准及本轮完整证据保存在工作台项目的 `config/hardware-parameters/gemini-CV2756100018/wrist-panel-20261129T114118.608613Z/`。配置加载时校验已配置的文件哈希，适用于默认验收和历史放宽接纳状态。

控制台已于 2026-11-29 重启并读取完整机器人观测和双相机图像，运动开关为 false。实际加载状态见 `config/calibration-provenance.json`。本轮记录的是标定一致性验收和配置更新。

## 初次接入记录 / Initial integration（2026-11-22）

2026-11-22，用户要求将新腕部相机及已接受标定接入实验控制台。

- 相机：Orbbec Gemini 305，`CV2756100018`。
- 入口：`http://127.0.0.1:8770/panel`；实际控制台 `http://127.0.0.1:8771/hardware`。
- `config/station.json` 使用 `wrist_backend=orbbec_gemini305` 和 `wrist-gemini305-calibration.json`，通过 `wrist_calibration_sha256` 精确绑定接纳文件。文件状态保持 `accepted_under_relaxed_thresholds`，没有改成原标准验证通过。
- 本轮接受阈值为 8 px / 3 mm / 1°，验证组 14、15、16 满足；原 2 px 标准未通过。只对该候选有效，不改变标定工作台的新会话默认阈值。
- 基准文件的 `runtime_deployed=false` 和相关备注是保存基准当时的历史记录，不重写；当前配置及加载记录以 `config/calibration-provenance.json` 为准。

## 图像和坐标 / Images and coordinates

`CameraOwner` 使用同一个项目内 `GeminiSource`，通过 `native/build/franka_cap_global SERIAL --stream --usb-gemini305` 唯一占用 USB 相机。不依赖标定工作台 `/tmp` 缓存，也不运行另一套机器人控制器。

彩色固定为 1280×800 MJPG、10 Hz；SDK 选择 Y16 深度并软件对齐到彩色分辨率。深度使用 SDK 的原始值缩放系数转换为米，不能假定每个原始单位是 1 mm。实测本机缩放系数约 0.0001 m，RGB/深度时间差约 2 ms。

相机源校验序列号、对齐关系、深度缩放和帧时间差。曝光全局时间映射为主机单调时钟，使用 RGB/深度中较早的曝光作为新帧边界；拒绝无全局时间戳、未来时间戳、过期帧和超过 50 ms 的 RGB-D 时间差。管道接收时间不代替曝光时间。

完整观测检查相机内参、八项 Brown-Conrady 系数、标定哈希和 `F_T_EE`。原始 RGB/对齐深度一起去畸变后用于像素定位；坐标关系为 `T_base_camera = T_base_EE @ T_EE_camera`。元数据保留标定接纳状态、阈值、哈希和主机读状态请求边界；主机边界不冒充机器人硬件采样时刻。

相机卡片显示型号、序列号、分辨率和中英文放宽接纳说明。

## 检查与边界 / Checks and limits

9 项相关软件检查通过（`tests.test_gemini305`、`tests.test_deployment.CameraStartupTests`、`tests.test_cap.DeviceTests.test_calibration_serial_and_ee_fail_closed`），包括模拟完整观测的坐标转换与接纳记录。原生 helper 编译、JS 语法检查通过。

10 组真实相机静态 RGB-D 帧检查通过；没有操作机械臂。证据目录：`.franka-player/camera-adaptation/20261122T113156Z/`，其中包含旧配置备份和 `live-check/camera-check.json`。控制台真实相机流另存 `console-verification.json`。

完整观测被机器人 `user_stopped` 状态阻止，这是正常联锁。未解除停止、恢复、Home、运行实验或调用夹爪动作；`motion_enabled` 保持 false。现场恢复 idle 后可在控制台重新连接/冻结观测验证完整链路。

广泛运行旧测试时另有 6 项未通过，涉及旧规划/新鲜度/错误码行为及页面标题断言，与本次新增相机检查分开记录；不能声称全测试套件通过。沙箱内两项 HTTP 测试最初无法绑定回环端口，授权本机 mock 测试后端口问题消失，但其中一项仍被旧页面标题断言拦截。

## 重建与占用 / Rebuild and ownership

使用项目内 `vendor/orbbec` SDK；`cmake --build native/build --target franka_cap_global -j2` 重建。控制台和标定服务不能同时占用同一个 USB 相机；切回标定前先空闲断开控制台，重连后也不会自动恢复实验。安装关系、EE 配置或分辨率改变时重新核对标定。

回滚旧配置备份并不意味着新相机可使用旧 D435 标定；旧配置只对应旧相机和旧安装。

## 异常帧恢复修复 / Recovery from rejected frames（2026-11-22）

实验 `5dc6997f65d7481da4a90aaf5cca621a` 的回位成功后，腕部源报 `stale_capture_timestamp`，旧 CameraOwner 把一次帧校验失败当成永久采集失败。实验异常处理又仅保存 `RuntimeError`，导致页面笼统显示等待人工处理。原错误没有留下年龄数值，不能据此断定当时是缓存、调度延迟还是时钟问题。

修复后，时间戳不合格的完整帧被丢弃，采集线程继续读取。连续拒绝超过 2 秒时明确返回 `camera_stream_unavailable`，记录相机名、原因和数值；采集线程仍可在新合格帧到来时恢复，实验不会因此自动续跑。新鲜度保持 0–500 ms，RGB-D 时间差保持不超过 50 ms；缓存帧在被读取时也检查年龄。缺失时间戳、未来时间、非法数值都不能作为有效帧使用。

每台相机的受限诊断日志在 `.franka-player/camera-diagnostics/`，记录帧序号、曝光时间、SDK 接收时间、主机取帧时间、到读取时的延迟、总帧年龄及累计丢弃数；每秒最多记录一次，按约 1 MB 轮换为当前/上一份。返回的有效帧也带累计拒绝数和最后一次拒绝原因。日志不含凭据或任意提供商响应。

验证：92 项相关 Mock/软件检查通过（其中 7 项 HTTP 检查需回环监听权限，单独运行通过）。实机仅测试相机：模拟 1.2 秒消费者延迟，丢弃 4 帧后正常收到 100 帧，接受帧年龄 100.9–118.2 ms，线程持续存活。最初一次测试超时未作为通过证据，后续诊断及完整重试通过。证据位于 `.franka-player/camera-recovery/live-delay-recovery.json`。

维护重载保留原实验编号、2 个版本及全部回位回执，状态为 `interrupted`，没有恢复执行。新服务两路实时流均返回 HTTP 200；完整观测被 FCI 连接拒绝阻止，须现场按正常流程启用 FCI 后再确认继续，不能把相机恢复当作完整实验验证。重载前备份及结果分别为该证据目录的 `experiment-before-reload.json`、`maintenance.json`、`after-reload.json`。
