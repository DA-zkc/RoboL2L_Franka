"""Human-readable Chinese errors alongside stable API codes and diagnostics."""
import re


def collision_prediction_message(message, details=None):
    """Describe only known model checks; a substring is not collision evidence."""
    text = str(message)
    details = details or {}
    known = ('planning_collision_predicted', 'Collision/clearance violation at path fraction ',
             'library_curve_collision', 'gripper_sweep_collision')
    if details.get('source') != 'geometric_prediction' and not any(key in text for key in known):
        return None
    hits = details.get('collisions', [])
    fraction = details.get('path_fraction')
    # Old receipts remain intact. Translate their recorded values for display.
    if not hits:
        pattern = r"'links':\s*\['([^']+)',\s*'([^']+)'\],\s*'distance_m':\s*([-+\d.eE]+)"
        hits = [dict(links=[a,b], distance_m=float(d)) for a,b,d in re.findall(pattern, text)]
    if fraction is None:
        match = re.search(r'path fraction ([\d.]+)', text)
        if match:fraction = float(match[1])
    phase = '夹爪开合检查' if 'gripper_sweep_collision' in text else '路径规划'
    parts = [phase+'未通过：几何模型预测相交']
    if fraction is not None:parts.append(f'路径 {fraction*100:.1f}% 处')
    if hits:
        hit = min(hits, key=lambda h: h['distance_m'])
        names = {'wrist_camera':'腕部相机包络', 'support':'桌面模型', 'held_object':'持物模型'}
        parts.append(' ↔ '.join(names.get(n, '深度障碍盒 '+n if n.startswith('observed_') else n) for n in hit['links']))
        distance = hit['distance_m']*1000
        parts.append(f'模型重叠 {abs(distance):.3f} mm' if distance<0 else f'模型间距 {distance:.3f} mm')
    else:parts.append('该记录未保存相交部件或距离')
    return '；'.join(parts)+'。本次未发送动作；这是规划预测，不是实机碰撞报警。'


RULES = (
    ('desk_recovery_pending','Desk 有待处理的设备恢复提示。 / Resolve the displayed recovery before starting.'),
    ('desk_execution_required','开始实验需要 Execution 模式。 / Execution mode is required to start.'),
    ('desk_fci_inactive','FCI 未开启。 / FCI is inactive.'),
    ('desk_brakes_locked','关节制动器未全部解锁。 / Joint brakes are not all unlocked.'),
    ('manual_hand_blocked_robot_mode_', '当前机械臂模式不允许手动开合夹爪。 / The current arm mode blocks manual hand movement.'),
    ('manual_hand_requires_stationary_arm', '未确认七个关节均静止，夹爪指令未发送。 / Arm standstill unverified. No hand command sent.'),
    ('live_control_page_required', '等待当前控制台页面连接。 / Waiting for a live control page.'),
    ('station_paused', '控制台已暂停，未派发动作。 / Console paused. No command sent.'),
    ('model_wait_cancelled', '已取消模型等待，迟到响应将丢弃。 / Model waiting cancelled; late response will be discarded.'),
    ('model_requests_still_finishing', '之前的两个模型请求仍未结束，请稍后再试；未发起新请求。 / Two model requests are still finishing; no new request was sent.'),
    ('fixed_initial_gripper_missing_save_position_again', '固定起点缺少有效夹爪开度；请摆好机械臂与夹爪后重新保存固定起点（仅记录）。 / Save the fixed arm and gripper reference again; gripper opening is missing.'),
    ('scene_changed_or_motion_evidence_unavailable', '场景状态变化或运动证据不完整，已停止同版改码；请检查现场后明确复位。 / State changed or motion evidence is incomplete; same-version repair stopped.'),
    ('motion_evidence_unknown_or_execution_fault', '运动证据未知，已停止自动改码；请检查记录与设备状态。 / Motion evidence is unknown; automatic repair stopped.'),
    ('reset_speed_factor_must_be_above_0_and_at_most_1', '复位速率必须大于 0 且不超过 1。 / Reset speed factor must be greater than 0 and at most 1.'),
    ('camera_stream_unavailable', '相机暂时无法提供合格的新帧，观测已停止；这不是回位授权失败。请查看相机错误详情。 / Camera cannot provide a valid fresh frame; observation stopped. Return authorization is not the cause.'),
    ('stale_capture_timestamp', '相机帧已过期并丢弃，正在等待新帧。 / Stale camera frame discarded; waiting for a fresh frame.'),
    ('future_capture_timestamp', '相机曝光时间晚于当前时间，帧已丢弃。 / Camera exposure timestamp is in the future; frame discarded.'),
    ('capture_timestamp_skew_or_latency', '相机 RGB-D 时间差或传输延迟异常，帧已丢弃。 / Invalid RGB-D timestamp skew or delivery latency; frame discarded.'),
    ('capture_timestamp_unavailable', '相机曝光时间戳尚不可用，正在等待有效时间戳。 / Camera exposure timestamp unavailable; waiting for valid timing.'),
    ('invalid_capture_timestamp', '相机时间戳数据无效，帧已丢弃。 / Invalid camera timestamps; frame discarded.'),
    ('desk_action_confirmation_required', '请先明确确认本次设备操作。 / Explicit confirmation is required.'),
    ('desk_operation_requires_revoked_motion', '运动授权未撤销，不能执行设备恢复操作。 / Revoke motion authorization before device recovery.'),
    ('desk_recovery_view_expired', '故障记录已过期或用过，请重新读取设备状态再确认。 / Recovery view expired or used; read device status again.'),
    ('desk_recovery_changed_refresh', '设备故障已变化，本次未发送确认，请重新读取。 / Recovery changed; nothing acknowledged. Refresh status.'),
    ('desk_recovery_requires_special_procedure', '该故障需要专门的现场恢复流程，不能使用普通 Confirm。 / A dedicated recovery procedure is required.'),
    ('agent_request_timeout', '编码代理超时 / Coding agent deadline exceeded'),
    ('agent_submission_missing', '代理结束但未提交有效决策 / Agent finished without a valid submission'),
    ('agent_endpoint_incompatible', '端点不支持所选官方代理协议 / Endpoint incompatible with the selected official agent'),
    ('agent_auth_failed', '官方代理认证失败 / Official agent authentication failed'),
    ('agent_rate_limited', '模型服务配额或速率受限 / Provider quota or rate limit'),
    ('model_keys_require_server_environment', '密钥仅从服务端环境读取 / Keys must come from the server environment'),
    ('model_retry_unavailable_scene_or_state_changed', '原场景重试不可用，请检查现场 / Original-scene retry unavailable; inspect the scene'),
    ('stale_initialization_retry_refresh_panel', '初始化请求已过期，请刷新 / Stale initialization retry; refresh the panel'),
    ('desk_recovery_still_required', '设备仍报告待恢复故障，未确认恢复完成。 / Recovery is still required; completion not confirmed.'),
    ('desk_execution_not_ready', '请先处理故障、解锁关节并切到 Execution，再启用 FCI。 / Resolve recovery, unlock joints and switch to Execution before enabling FCI.'),
    ('desk_fci_not_confirmed', '设备尚未确认 FCI 已启用，请读取状态核对。 / FCI activation not confirmed; refresh status.'),
    ('desk_action_rejected', '设备拒绝此操作，请处理下列原因后再操作。 / Device rejected the operation; resolve the reported cause.'),
    ('desk_action_outcome_unknown', '请求结果未知，不自动重发，请读取设备状态。 / Outcome unknown; no automatic retry. Refresh device status.'),
    ('desk_execution_not_confirmed', '未核验到 Execution 模式。 / Execution mode not confirmed.'),
    ('desk_execution_rejected', '设备拒绝切到 Execution。 / Device rejected switching to Execution.'),
    ('desk_execution_outcome_unknown', 'Execution 切换结果未知，请读取状态。 / Execution switch outcome unknown; refresh status.'),
    ('controller_recovery_requires_stopped_device', '设备处于急停或非静止可恢复状态，不能执行控制器恢复。 / Controller recovery refused in the current stop/motion state.'),
    ('controller_recovery_not_confirmed', '控制器仍非空闲或仍有错误。 / Controller is not idle or still reports errors.'),
    ('controller_recovery_outcome_unknown', '控制器恢复结果未知，请读取状态，勿当作成功。 / Controller recovery outcome is unknown.'),
    ('controller_status_unavailable', '无法读取控制器状态。 / Controller status unavailable.'),
    ('EmergencyStopPressed', '急停仍按下，请在现场解除 / Emergency stop still pressed'),
    ('ExternalEnablingDevicePressed', '外部使能装置仍按下 / External enabling device pressed'),
    ('BrakesClosed', '关节制动器仍锁住 / Brakes locked'),
    ('RecoverableSafetyErrorActive', '仍有安全错误待处理 / Safety recovery required'),
    ('RecoverableErrorActive', '仍有更高优先级错误待处理 / Higher-priority recovery required'),
    ('SafetySettingsUnvalidated', '安全配置未验证 / Safety settings unvalidated'),
    ('WrongOperatingMode', '操作模式不正确 / Wrong operating mode'),
    ('JointErrorRemaining', '关节错误尚未解除 / Joint error remains'),
    ('AckPending', '已有确认请求等待处理 / Acknowledgement pending'),
    ('EmergencyStopError', '急停安全输入错误 / Emergency-stop safety error'),
    ('SafeInputUnacknowledged', '安全输入待确认 / Safe input awaiting acknowledgement'),
    ('SafetyError', '安全错误 / Safety error'),
    ('JointPositionError', '关节位置错误：需专门恢复 / Joint-position error: dedicated recovery required'),
    ('JointLimitViolation', '关节限位违规：需专门恢复 / Joint-limit violation: dedicated recovery required'),

    ('no_motion_reset_skipped', '本轮未下发动作且实测未变化，自动进入下一轮。 / No action dispatched and measured state unchanged; proceeding to the next version.'),
    ('state_changed_before_automatic_retry', '自动重试前实测状态发生变化，改为等待人工复位授权。 / Measured state changed before retry; reset authorization required.'),

    ('desk_programming_not_confirmed', 'Desk 未确认 Programming 模式，请人工检查。 / Programming mode was not confirmed; inspect Desk.'),
    ('desk_programming_outcome_unknown', '模式切换结果未知，不会自动重试，请检查 Desk。 / Mode-switch outcome unknown; no automatic retry. Inspect Desk.'),
    ('desk_programming_rejected', 'Desk 拒绝切换模式，请解除现场故障或安全门禁后在 Desk 操作。 / Desk rejected mode change; resolve the fault or safety interlock in Desk.'),
    ('controller_fault_manual_reset_required', '本轮控制器故障，等待人工处理和复位授权。 / Controller fault this attempt; awaiting intervention and reset authorization.'),
    ('user_safety_stop_manual_confirmation_required', '检测到用户/安全停止，需人工检查并按 Desk 提示确认，解除急停后确认安全再解锁。 / User/safety stop; inspect and acknowledge in Desk, release the stop, then confirm safety before unlocking.'),
    ('execution_failed_inspecting_stop', '本轮已失败，正在核对停止原因。 / Attempt failed; checking the stop cause.'),

    ('explicit_return_confirmation_required', '请确认回位路径和夹爪开合安全并明确授权复位。 / Explicit authorization for safe arm and gripper reset is required.'),
    ('initial_gripper_position_invalid', '初始化记录缺少有效夹爪开度，未执行复位；请重新建立实验初始记录。 / Initial gripper opening is missing or invalid; no reset performed. Start a new experiment to capture it.'),
    ('gripper_return_position_not_reached', '夹爪实测未恢复初始开度，已停止下一版。 / Measured gripper opening has not reached its initial value; next version stopped.'),
    ('gripper_return_failed', '夹爪复位未确认成功，已停止下一版，请查看复位结果。 / Gripper reset was not confirmed; next version stopped. Inspect the reset result.'),
    ('robot_reset_failed', '机械臂或夹爪复位失败，已停止下一版，请查看复位结果。 / Arm or gripper reset failed; next version stopped. Inspect the reset result.'),
    ('robot_reset_verified_confirm_scene', '机械臂和夹爪已复位并核验，请确认场景后授权下一版。 / Arm and gripper reset verified; confirm the scene before authorizing the next version.'),
    ('robot_reset_verified', '实测关节和夹爪开度已恢复本实验初始化记录值。 / Measured joints and gripper opening verified against this experiment’s initial record.'),
    ('arm_return_failed', '机械臂回位失败，已停止下一版，请查看回位结果。 / Arm return failed; next version stopped. Inspect the return result.'),
    ('arm_return_position_not_reached', '实测关节未到初始位置，已停止下一版。 / Measured joints have not reached the initial position; next version stopped.'),
    ('arm_return_paused', '回位已暂停，不继续下一版。 / Return paused; next version will not start.'),
    ('arm_return_verified', '实测关节已回到首次标定位置。 / Measured joints verified at the original recorded position.'),
    ('reset_authorized', '已收到人工回位授权。 / Human return authorization received.'),

    ('initial_position_changed_outside_capture', '固定起点在外部被修改；停止使用并核对配置，不能自动改换目标。 / The fixed reference was changed externally; verify it before using a new target.'),
    ('initial_position_not_configured', '尚未保存固定初始位置；请在实验结束后摆好机械臂并明确保存。 / Fixed initial position is not recorded; position and save the arm after ending the experiment.'),
    ('initial_position_invalid_or_station_changed', '固定初始位置文件无效或机器人身份已变化，请重新核对并保存。 / Fixed initial position is invalid or the station identity changed.'),
    ('initial_position_requires_idle_read_only_station', '保存初始位置需要设备空闲、无故障且运动关闭。 / Saving the initial position requires an idle, fault-free station with motion disabled.'),
    ('experiment_initial_position_changed_start_new', '本实验的固定起点缺失或已变化，请结束旧实验并新建。 / The fixed reference changed or is absent in this experiment; end it and start a new one.'),
    ('end_experiment_before_setting_initial_position', '请先结束当前实验，再保存固定初始位置。 / End the current experiment before saving the fixed initial position.'),
    ('desk_credentials_missing', '未配置 Desk 账号密码：请在服务端设置 FRANKA_DESK_USERNAME 和 FRANKA_DESK_PASSWORD，再重启服务。 / Set FRANKA_DESK_USERNAME and FRANKA_DESK_PASSWORD in the server environment, then restart.'),
    ('desk_authentication_failed', 'Desk 认证或权限不足，请核对服务端账号。 / Desk authentication or permission denied; check the server credentials.'),
    ('desk_control_unavailable', '未取得操作所需的控制权。请在 Desk 查看持有者和交接请求。 / Control was not granted. Check the owner and any pending request in Desk.'),
    ('desk_unlock_not_confirmed', 'Desk 未在等待时间内报告全部关节已解锁；请检查 Desk，不要当作成功。 / Desk did not confirm all joints unlocked within the wait period.'),
    ('desk_unlock_outcome_unknown', '解锁请求已尝试发送，但无法确认结果。请查看 Desk；不会自动重发。 / Unlock was attempted but its outcome is unknown. Check Desk; no automatic retry.'),
    ('desk_connection_or_status_failed', '无法连接 Desk 或读取制动器状态，请检查网络、系统版本与 Desk 状态。 / Cannot connect to Desk or read brake state; check network, firmware and Desk.'),
    ('desk_control_release_failed', 'Desk 控制权释放未确认，已保留原会话且不会切换设备连接；请检查连接后重试释放。 / Desk release was not confirmed. The original session is retained; reconnecting is blocked until release succeeds.'),
    ('joint_unlock_safety_confirmation_required', '必须先确认现场可安全释放关节制动器。 / Explicit confirmation of safe joint-brake release is required.'),

    ('model_configuration_error_key_format', '模型配置错误 / Model configuration error：API key 含非 ASCII、空白或控制字符，请重新填写。未保存此项修改 / Invalid key characters; changes were not saved'),
    ('model_configuration_error_key_missing', '模型配置错误 / Model configuration error：API key 未配置 / Missing API key'),
    ('model_configuration_error_model_missing', '模型配置错误 / Model configuration error：模型名称未配置 / Missing model name'),
    ('model_configuration_error_', '模型配置错误 / Model configuration error：请核对凭据、服务地址及访问权限 / Check credentials, endpoint and permissions'),
    ('model_endpoint_missing', '当前选择 API 模型，但 API 地址未配置；请打开“模型 API 配置”填写，或在模型入口选择“使用 Codex 额度”。任务尚未启动'),
    ('model_name_missing', 'API 模型名称未配置；请打开“模型 API 配置”填写模型名。任务尚未启动'),
    ('invalid_model_endpoint', 'API 地址格式无效，需要完整的 http(s) 服务地址，例如 https://urtoken.ai/v1；请检查模型 API 配置。任务尚未启动'),

    ("speed_factor must be at least", "所选速度系数低于当前 panda_py 轨迹生成器的原生下限；原始错误包含具体数值"),
    ("Motion activation belongs to Runtime", "运动启用由工作台 Runtime 管理；站点配置保持只读启动"),
    ('step_observation_failed_after_motion', '机械臂动作已有成功回执，但随后读取相机失败；请检查相机，动作不会重放'),
    ('action_must_name_primary', '单臂动作必须使用 primary，并传入 RobotAction 与 ArmCommand'),
    ('positions_must_name_primary', '夹爪字典必须使用 primary，例如 {"primary": 0.5}'),
    ('arm_unavailable', '该机械臂不存在；本站单臂名称为 primary'),
    ('home_robot_identity_changed', 'Home 记录属于其他机器人或关节定义，请更新本站 Home 配置'),
    ('joint_target_outside_native_range', '目标关节角超出 FR3 原生关节行程，请调整目标'),
    ('library_curve_joint_margin', '原生时间曲线超出 FR3 关节行程，请调整目标或路径'),
    ('robot_identity_changed', '轨迹的机器人型号或关节名称与当前设备不一致'),

    ('grasp_target_missing_or_ambiguous', '尚未登记唯一抓取目标，请重新感知并生成目标的抓取候选；夹爪指令未发送，可修订后继续'),
    ('cap_not_continuable', '当前任务无法继续：请等待正在运行的任务结束；已完成的任务可另开新任务'),
    ('cap_session_changed', '当前 CaP 会话已改变，请刷新后继续当前会话'),
    ('cap_task_mismatch', '继续操作必须使用原任务与原设备模式'),
    ('runtime_fault_latched', '控制器故障或动作结果未知，已停止；继续按钮不会清除该故障'),
    ('codex_usage_limit_reached', 'Codex 额度或请求速率已达限制，请在 Codex 查看额度后重试；没有自动切换到付费 API'),
    ('codex_chatgpt_login_required', 'Codex 的 ChatGPT 登录不可用，请在本机执行 codex login 登录后重试；无需重启机器人'),
    ('codex_upgrade_required_for_model', 'Codex CLI 版本不支持当前模型，需要更新 CLI 后重试'),
    ('codex_model_unavailable', '当前 Codex 账号无法使用所选模型，请检查模型与订阅权限'),
    ('codex_cli_not_installed', '未找到官方 Codex CLI，请安装后使用 ChatGPT 登录'),
    ('codex_cli_unavailable', '无法启动 Codex CLI，请检查服务器上的安装与权限'),
    ('invalid_codex_model_configuration', 'Codex 模型或思考深度配置无效'),
    ('codex_request_timeout', 'Codex 请求超时，本次未生成新程序；可重新运行 CaP，无需重启机器人'),
    ('codex_request_failed', 'Codex 请求失败，请检查网络、ChatGPT 登录及额度后重新运行 CaP；没有切换到 API'),
    ('codex_unexpected_tool_activity', 'Codex 返回了程序生成之外的工具活动，本次结果未交给机器人执行'),
    ('codex_turn_not_completed', 'Codex 没有返回完整结果，可重新运行 CaP；无需重启机器人'),
    ('speed_factor_out_of_range', '速度系数超出允许范围，本次未规划或执行；默认值、上限和请求值见详情'),
    ('franky_trajectory_start_state_changed', '轨迹启动前的状态校验未通过，本次轨迹未开始；请重新读取状态并规划'),
    ('configured_turn_budget_exhausted', '本轮达到配置的运行轮数，任务尚未确认完成'),
    ('process_restarted_no_replay', '工作台进程曾重启，任务记录已保留；点击“继续当前任务”后重新观察，不会自动重放动作'),
    ('observation_verification_or_model_transport_failed', '读取观测、核验任务或调用模型时发生错误，请查看错误类型和接口反馈'),
    ('cartesian_reflex', 'FR3 触发接触反射保护（cartesian_reflex），运动已中止；未自动恢复，请检查现场接触情况'),
    ('motion aborted by reflex', 'FR3 触发反射保护，运动已中止；具体控制器错误见详情'),
    ('Net Exception', '设备网络连接中断，请重新连接；不会重发动作'),
    ('NetworkException', '设备网络连接中断，请重新连接；不会重发动作'),
    ('gripper_target_not_reached', '夹爪未到达要求宽度，详情包含目标、实测值与偏差'),
    ('grasp_not_confirmed', '夹爪未确认抓住物体，请根据实测开度和图像调整抓取'),
    ('Connection to FCI refused', 'FR3 拒绝 FCI 连接。请核对 Execution 和 FCI，控制台会自动重读。 / FCI refused. Check Execution and FCI. Status refreshes automatically.'),
    ('IK did not reach', '逆运动学未找到满足目标的关节姿态，请修改目标位姿'),
    ('IK solver did not converge', '逆运动学求解器未收敛，请根据求解反馈调整目标或初始姿态'),
    ('empty_start_required', '新任务启动时夹爪报告正在持物；若是在继续原任务，请使用“继续当前任务”'),
    ('Spline violates joint margin', '轨迹超出机器人关节行程，未发送动作，请调整目标位姿'),
    ('Provider unavailable', '感知服务无法连接，请查看 SAM3 / Contact-GraspNet 服务状态'),
    ('provider_unavailable', '感知服务无法连接，请查看服务状态'),
    ('No segmentation', '图像中未识别到该目标，请调整文本描述或观察视角'),
    ('no_segmentation', '图像中未识别到该目标，请调整文本描述或观察视角'),
    ('no segmentation', '目标识别置信度不足，请调整文本描述或观察视角'),
    ('no grasp candidates', '当前视角没有生成可用抓取，请换相机或重新观察'),
    ('insufficient', '有效观测数据不足，请重新采集或换相机'),
    ('grasp_target', '缺少当前观测的抓取目标，请先识别目标并生成抓取候选'),
    ('reference_from_previous_observation', '该结果来自上一帧，请用当前观测重新计算'),
    ('api_key_missing', 'API 密钥未加载到服务器环境；可在模型入口选择已登录的“使用 Codex 额度”，或为服务器提供 API 密钥。任务尚未启动或本次模型请求未发送'),
    ('model_request_failed', '模型服务请求失败，请查看 HTTP 状态码并检查接口配置'),
    ('station_busy', '上一项操作仍在进行，请等待完成'),
    ('session_changed', '设备会话已切换，请从连接页重新进入'),
    ('station_faulted_or_paused', '当前已暂停或存在未处理的执行异常，请查看设备状态'),
    ('paused', '当前已暂停，点击继续后可派发下一项操作'),
    ('expired', '观测或计划已过期，请重新观察并规划'),
    ('stale', '观测或计划与当前状态不一致，请重新观察并规划'),
    ('start_state_changed', '机器人位置已改变，请从实测位置重新规划'),
    ('robot_not_idle', '机器人未处于空闲状态或控制器存在错误，请在 Franka Desk 解除错误或退出引导模式后重试'),
    ('invalid_reference_path', '结果引用无效，请先完成前一步并选择有效候选'),
    ('tuple index out of range', '没有该编号的候选，请先查看识别结果'),
    ('unsupported', '当前设备尚不支持此操作'),
    ('outcome_unknown', '动作结果无法确认，已停止后续派发'),
)


def chinese_error(message, details=None):
    text = str(message)
    prediction = collision_prediction_message(text, details)
    if prediction:return prediction
    if any('\u4e00' <= c <= '\u9fff' for c in text):return text
    for key, label in RULES:
        if key in text:return label
    return '操作未完成，请查看错误详情：' + text
