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
      : ["Agent working · " + tool, false];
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
