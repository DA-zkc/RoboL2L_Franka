// Status interpretation uses only the sample for this Runtime and experiment.
export function activity(s, a, now = Date.now() / 1000) {
  const e = s?.experiment;
  if (
    !e ||
    !["generating", "reviewing"].includes(e.status) ||
    s.capabilities?.paused
  )
    return null;
  const phase = e.status === "generating" ? "generate" : "review";
  const t =
    a?.owner === s.owner &&
    a.activity?.session_id === e.session_id &&
    a.activity?.phase === phase
      ? a.activity
      : null;
  const start =
    t?.started_s ??
    (e.events || []).findLast((x) => x.status === e.status)?.time;
  const tool = t?.tool,
    last = t?.time;
  if (tool && Number.isFinite(last) && last >= start)
    return now - last >= 120
      ? [
          "No new agent activity for 120 seconds. The request is still pending.",
          true,
        ]
      : [tool + " · " + Math.max(0, Math.floor(now - last)) + "s since last reported activity", false];
  if (Number.isFinite(start) && now - start >= 120)
    return [
      "No agent activity reported for 120 seconds. Check the model connection in Tasks & models. The request is still pending.",
      true,
    ];
  if (Number.isFinite(start) && now - start >= 30)
    return [
      "No agent activity reported in the first 30 seconds. The request is still pending.",
      true,
    ];
  return ["Waiting for the first agent activity…", false];
}
export function diagnosis(s, err) {
  if (!s)
    return err === "busy"
      ? [
          "Station busy",
          "Another operation owns the read. Motion state is unknown. Studio will retry automatically.",
          "hardware",
        ]
      : [
          "Status unavailable",
          "Motion state is unknown. Check the connection in Hardware.",
          "hardware",
        ];
  const c = s.capabilities || {},
    d = s.device || {},
    e = s.experiment || {},
    m = String(d.robot_mode || "").toLowerCase();
  if (m === "user_stopped")
    return [
      "User stop reported",
      "Remote motion is blocked. Inspect the physical stop on site. Desk must verify the controller state before recovery.",
      "safety",
    ];
  if (m === "automatic_error_recovery")
    return [
      "Controller recovery in progress",
      "Manual arm commands are unavailable. Wait for Desk to report the recovery result.",
      "safety",
    ];
  if (c.faulted)
    return [
      "Runtime dispatch locked",
      "Further Runtime motion is blocked. Inspect the last operation and fresh Desk readings before recovery. A software lock alone does not diagnose a controller fault.",
      "safety",
    ];
  if (c.paused)
    return [
      "Dispatch paused",
      "New commands are held. A command already dispatched may still be moving. Check the scene before continuing.",
      "safety",
    ];
  if (m === "reflex" || (m === "idle" && d.has_errors === true))
    return [
      "Controller recovery required",
      "Arm commands are blocked. Inspect the fresh fault and follow Desk recovery.",
      "safety",
    ];
  if (
    e.model_failure?.status === "failed" ||
    ["model_request", "model_configuration"].includes(e.error_category)
  )
    return [
      "Model request needs attention",
      "No new program can run from this request. Check model settings and its request evidence before retrying.",
      "library",
    ];
  if (e.status === "waiting_operator")
    return [
      "Operator assistance requested",
      "Inspect the reported reason and the scene. Recording a note does not reset or resume the experiment.",
      "manual",
    ];
  if (c.busy || s.hand_busy)
    return [
      "Station busy",
      "Another operation is in progress. Wait for its receipt before manual positioning.",
      "manual",
    ];
  if (!d.robot_mode)
    return [
      "Robot state unverified",
      "No fresh robot reading. Inspect the station in Hardware. A fresh reading is required before moving.",
      "hardware",
    ];
  return [
    "Runtime reporting",
    "This snapshot cannot establish that the physical emergency stop has been cleared. Check Desk before motion.",
    "safety",
  ];
}

// Map Runtime receipts to an operator action. A lost receipt never proves no motion occurred.
export function actionIssue(error) {
  const code=String(error?.message || error || "");
  if (/outcome_unknown|no final receipt|receipt timed out|outcome unconfirmed|failed to fetch|networkerror|network request failed/i.test(code))
    return ["Outcome unconfirmed","Check the scene and the last job receipt in Diagnostics before another command. Studio has not retried it.","tools/diagnostics"];
  if (/\bbusy\b|_busy|operation.*in progress|runtime is in use/i.test(code))
    return ["Station busy","Wait for the current operation to finish. Status updates automatically.","desk"];
  if (/desk_credentials|desk_authentication|desk sign-in/i.test(code))
    return ["Desk sign-in required","Open Manual control and select Sign in to Desk. Check the account and password if Desk rejected the sign-in.","manual"];
  if (/desk_brakes|desk_recovery|fault_latch|station_paused|user_stopped|emergency.stop|safety_recovery|controller_recover/i.test(code))
    return ["Safety check required","Inspect the current stop, brakes and recovery readings in Safety & recovery. Confirm physical conditions on site.","safety"];
  if (/manual_hand_programming|pilot.mode/i.test(code))
    return ["Programming mode","Use the wrist Pilot controls for the hand, or switch to Execution in Manual control.","manual"];
  if (/manual_hand_|gripper_position|gripper_reading|stationary arm/i.test(code))
    return ["Gripper unavailable","Check the arm mode and opening in Manual control. Wait for a stationary arm before another hand command.","manual"];
  if (/manual_motion_authorization_required/.test(code))
    return ["Manual motion not authorized","Review the selected API operation and explicitly confirm it in API explorer.","tools/api"];
  if (/desk_|\bfci\b|manual control/i.test(code))
    return ["Check Franka Desk","Inspect the control holder, mode and FCI in Manual control. Confirm Grant in Franka Desk if requested.","manual"];
  if (/experiment_session_changed/.test(code))
    return ["Review experiment setup","The experiment changed. Check the current task before confirming another operation.","desk"];
  if (/session_changed|current_session|job_generation|live_control_page|panel_lease|handoff|release_pending|session changed/i.test(code))
    return ["Control session changed","Wait for Studio to reconnect. Check the current control holder and review the operation before confirming again.","manual"];
  if (/experiment_already_active|experiment_session_changed|setup_changed|review_setup|task_and_completion|speed_factor/i.test(code))
    return ["Review experiment setup","Open the current Experiment desk and review the task and settings before starting or continuing.","desk"];
  if (/model|profile|reference_library|skill|api_key/i.test(code))
    return ["Check model settings","Inspect the selected profile, reference material and model connection in Tasks & models.","library"];
  if (/initial_position|starting pose|fixed_initial|station_or_target|reset_target|next_experiment_position/i.test(code))
    return ["Check the starting pose","Review the saved arm and gripper target in Starting poses before authorizing a return.","hardware/poses"];
  return ["Action needs attention","Inspect the Runtime detail and the most recent job in Diagnostics before deciding whether to retry.","tools/diagnostics"];
}
