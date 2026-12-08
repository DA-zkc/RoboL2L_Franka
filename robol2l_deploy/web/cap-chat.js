/* Read-only conversation view. Expanding a card never executes a program. */
(() => {
  let session = null, signature = '', cards = new Map(), details = new Map();
  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const pretty = value => typeof value === 'string' ? value : JSON.stringify(value, null, 2);
  const fold = (parent, title, content, open = false) => {
    const box = el('details', 'chat-detail'); box.open = open;
    box.append(el('summary', '', title), el('pre', '', pretty(content))); parent.append(box);
  };
  const errorText = value => {
    const labels = {
      desk_action_confirmation_required:"Explicit confirmation is required.",
      desk_operation_requires_revoked_motion:"Revoke motion authorization before device recovery.",
      desk_recovery_view_expired:"Recovery view expired or used; read device status again.",
      desk_recovery_changed_refresh:"Recovery changed; nothing acknowledged. Refresh status.",
      desk_recovery_requires_special_procedure:"A dedicated recovery procedure is required.",
      desk_recovery_still_required:"Recovery is still required; completion not confirmed.",
      desk_execution_not_ready:"Resolve recovery, unlock joints and switch to Execution before enabling FCI.",
      desk_fci_not_confirmed:"FCI activation not confirmed; refresh status.",
      desk_action_rejected:"Device rejected the operation; resolve the reported cause.",
      desk_action_outcome_unknown:"Outcome unknown; no automatic retry. Refresh device status.",
      desk_execution_not_confirmed:"Execution mode not confirmed.",
      desk_execution_rejected:"Device rejected switching to Execution.",
      desk_execution_outcome_unknown:"Execution switch outcome unknown; refresh status.",
      controller_recovery_requires_stopped_device:"Controller recovery refused in the current stop/motion state.",
      controller_recovery_not_confirmed:"Controller is not idle or still reports errors.",
      controller_recovery_outcome_unknown:"Controller recovery outcome is unknown.",
      controller_status_unavailable:"Controller status unavailable.",
      EmergencyStopPressed:"Emergency stop still pressed",
      ExternalEnablingDevicePressed:"External enabling device pressed",
      BrakesClosed:"Brakes locked",
      RecoverableSafetyErrorActive:"Safety recovery required",
      RecoverableErrorActive:"Higher-priority recovery required",
      SafetySettingsUnvalidated:"Safety settings unvalidated",
      WrongOperatingMode:"Wrong operating mode",
      JointErrorRemaining:"Joint error remains",
      AckPending:"Acknowledgement pending",
      EmergencyStopError:"Emergency-stop safety error",
      SafeInputUnacknowledged:"Safe input awaiting acknowledgement",
      SafetyError:"Safety error",
      JointPositionError:"Joint-position error: dedicated recovery required",
      JointLimitViolation:"Joint-limit violation: dedicated recovery required",

      no_motion_reset_skipped:"No action dispatched and measured state unchanged; proceeding to the next version.",
      state_changed_before_automatic_retry:"Measured state changed before retry; reset authorization required.",

      desk_programming_not_confirmed:"Programming mode was not confirmed; inspect Desk.",
      desk_programming_outcome_unknown:"Mode-switch outcome unknown; no automatic retry. Inspect Desk.",
      desk_programming_rejected:"Desk rejected mode change; resolve the fault or safety interlock in Desk.",
      controller_fault_manual_reset_required:"Controller fault this attempt; awaiting intervention and reset authorization.",
      user_safety_stop_manual_confirmation_required:"User/safety stop; inspect and acknowledge in Desk, release the stop, then confirm safety before unlocking.",
      execution_failed_inspecting_stop:"Attempt failed; checking the stop cause.",

      explicit_return_confirmation_required:"Explicit authorization for safe arm and gripper reset is required.",
      initial_gripper_position_invalid:"Initial gripper opening is missing or invalid; no reset performed. Start a new experiment to capture it.",
      gripper_return_position_not_reached:"Measured gripper opening has not reached its initial value; next version stopped.",
      gripper_return_failed:"Gripper reset was not confirmed; next version stopped. Inspect the reset result.",
      robot_reset_failed:"Arm or gripper reset failed; next version stopped. Inspect the reset result.",
      robot_reset_verified_confirm_scene:"Arm and gripper reset verified; confirm the scene before authorizing the next version.",
      robot_reset_verified:"Measured joints and gripper opening verified against this experiment’s initial record.",
      arm_return_failed:"Arm return failed; next version stopped. Inspect the return result.",
      arm_return_position_not_reached:"Measured joints have not reached the initial position; next version stopped.",
      arm_return_paused:"Return paused; next version will not start.",
      arm_return_verified:"Measured joints verified at the original recorded position.",
      reset_authorized:"Human return authorization received.",

      desk_credentials_missing:"Open Manual control and select Desk sign-in for this session.",
      desk_authentication_failed:"Desk authentication or permission denied; check the server credentials.",
      desk_control_unavailable:"Control was not granted. Check the owner and any pending request in Desk.",
      desk_unlock_not_confirmed:"Desk did not confirm all joints unlocked within the wait period.",
      desk_unlock_outcome_unknown:"Unlock was attempted but its outcome is unknown. Check Desk; no automatic retry.",
      desk_connection_or_status_failed:"Cannot connect to Desk or read brake state; check network, firmware and Desk.",
      desk_control_release_failed:"Temporary Desk control release was not confirmed; check control ownership in Desk.",
      joint_unlock_safety_confirmation_required:"Explicit confirmation of safe joint-brake release is required.",

      model_assistance_protocol_error:"Invalid assistance decision: missing external-problem type or evidence. This is not a motion authorization failure.",
      model_configuration_error_key_format:"Model configuration error: the API key contains non-ASCII, whitespace or control characters. Re-enter the credential; program validation was not reached.",
      model_configuration_error_key_missing:"Model configuration error: API key is missing.",
      model_configuration_error_model_missing:"Model configuration error: model name is missing.",
      model_configuration_error_request_header:"Model configuration error: invalid request header format or encoding.",
      model_configuration_error_http_401:"Model configuration error: authentication rejected (HTTP 401). Check the key and endpoint.",
      model_configuration_error_http_403:"Model configuration error: access denied (HTTP 403). Check account permissions and endpoint.",

      runtime_fault_latched:"The runtime stopped this program; see the failed API call below.",
      paused_before_dispatch:"Paused before the next dispatch.",
      process_restarted_no_replay:"The process restarted; previous actions were not replayed.",
      codex_request_timeout:"Codex timed out; no program was generated and no attempt was spent. Confirm a reset to retry.",
      codex_request_failed:"Codex request failed. Check network, ChatGPT login and quota; it never falls back to a paid API.",
      codex_usage_limit_reached:"Codex quota or rate limit reached.",
      codex_chatgpt_login_required:"Codex needs a ChatGPT login; run codex login on this machine.",
      three_invalid_model_responses:"Three responses failed the machine check; stopped for you.",
      runtime_fault_or_unknown_outcome:"Controller fault or unknown outcome; dispatch stopped. Confirming does not clear a fault.",
      confirm_initial_scene_before_first_attempt:"Initial state frozen; confirm the scene and the first version gets written.",
      reset_confirmed:"Reset confirmed."
    };
    return labels[value?.message] || value?.message || pretty(value);
  };
  /* Execution receipts: one card per public API call, with the failing line. */
  function feedbackBody(body, value) {
    const feedback = value || {};
    if (feedback.error) body.append(el('p', 'chat-error', errorText(feedback.error)));
    const calls = feedback.calls || [];
    if (calls.length) {
      const list = el('div', 'chat-calls');
      for (const call of calls) {
        const box = el('details', `chat-call ${call.ok ? 'passed' : 'failed'}`);
        const timing=call.tool==='plan_motion'?call.output?.diagnostics:null;
        const speed=timing?.speed_factor!=null?` · Speed ${timing.speed_factor} · ${Number(timing.duration_s).toFixed(2)} s`:'';
        const label = `${call.ok?"✓":"!"} ${call.tool} · ${call.line?"line "+call.line+" · ":""}${call.ok?"OK":"Failed"}${speed}`;
        box.append(el('summary', '', label));
        const error = call.output?.error || call.error;
        if (error) box.append(el('p', 'chat-error', errorText(error)));
        fold(box, "Arguments", call.inputs || {});
        fold(box, "Returned value", call.output ?? call.error);
        list.append(box);
      }
      body.append(list);
    }
    if (feedback.stdout) fold(body, "Printed output", feedback.stdout);
    fold(body, "Program result", feedback.result ?? null);
    fold(body, "Full execution record", feedback);
    return body;
  }
  /* Shared with the experiment panel so both views read receipts identically. */
  window.capRender = {el, fold, pretty, errorText, feedbackBody};
  function fill(body, role, data) {
    body.replaceChildren();
    if (role === 'input') {
      let context = data.context?.context || {};
      try { if (typeof context === 'string') context = JSON.parse(context); } catch (_) {}
      if (context.task?.language) body.append(el('p', 'chat-prose', context.task.language));
      const observed = context.observation || {};
      body.append(el('p', 'chat-meta', `Observation: ${context.observation_id || '—'} · Cameras: ${Object.keys(observed.cameras || {}).join(', ') || '—'}`));
      fold(body, "Task & robot state", {task:context.task, robot_state:observed.robot_state});
      fold(body, "Camera observations", observed.cameras || {});
      fold(body, "System instructions", data.context?.system || '');
      fold(body, "Full model input", context);
    } else if (role === 'ai') {
      body.append(el('p', 'chat-prose', data.decision?.reason || "Awaiting a decision"));
      if (data.decision?.source) fold(body, "Generated Python", data.decision.source, true);
    } else {
      feedbackBody(body, data.feedback);
    }
  }
  function card(row, role, cap, request) {
    const key = `${row.turn}:${role}`, old = cards.get(key);
    if (old?.revision === row.revision) return old.node;
    const node = old?.node || el('details', `chat-card chat-${role}`);
    const open = node.open;
    const heading = el('summary', 'chat-summary');
    const labels = {input:"Context", ai:row.kind === 'assist' ? "Assistance" : row.kind === 'finish' ? "Completion claim" : "AI program", feedback:"Execution feedback"};
    const icons = {input:'IN', ai:'AI', feedback:'API'};
    heading.append(el('span', 'chat-avatar', icons[role]));
    const words = el('span', 'chat-words');
    words.append(el('strong', '', labels[role]), el('small', '', `Turn ${row.turn+1}${row.version?" · "+row.version:""}`));
    let synopsis = role === 'input' ? "Task, API, observations & feedback" :
      role === 'ai' ? row.reason || "Waiting for AI…" :
      row.failure?.message || `${row.call_count} API calls · ${row.program_ok?"Program returned. See task status above.":"Program did not finish normally."}`;
    words.append(el('span', 'chat-synopsis', synopsis)); heading.append(words);
    if (role === 'feedback') heading.append(el('span', `chat-tag ${row.failure || row.program_ok === false ? 'error' : 'success'}`, row.failure || row.program_ok === false ? "Failed" : "Returned"));
    const body = el('div', 'chat-body'); node.replaceChildren(heading, body); node.open = open;
    let loaded = false, loading = false;
    async function load() {
      if (loaded || loading || !node.open) return;
      loading = true; body.replaceChildren(el('p', '', "Loading record…"));
      const token = `${cap.session_id}:${row.turn}:${row.revision}`;
      try {
        if (!details.has(token)) details.set(token, request(`cap/turn?session=${encodeURIComponent(cap.session_id)}&turn=${row.turn}`));
        const data = await details.get(token); fill(body, role, data); loaded = true;
      } catch (error) {
        details.delete(token); body.replaceChildren(el('p', 'chat-error', error.message));
        const retry = el('button', '', "Reload record"); retry.onclick = () => load(); body.append(retry);
      } finally { loading = false; }
    }
    node.ontoggle = load;
    if (open) load();
    cards.set(key, {node, revision:row.revision}); return node;
  }
  window.renderCapConversation = (cap, request) => {
    const get = id => document.getElementById(id), view = cap.presentation;
    const title = view ? `${view.title} / ${view.title_en}` : cap.status === 'idle' ? "Idle" : cap.status;
    get('cap-state-label').textContent = title;
    get('cap-outcome-title').textContent = title;
    get('cap-outcome').dataset.tone = view?.tone || 'neutral';
    get('cap-feedback').textContent = view?.reason || "Choose a task to start.";
    get('cap-next-step').textContent = view?.next_step || "No restart needed.";
    get('cap-next-en').textContent = view?.next_step_en || '';
    get('cap-status').textContent = JSON.stringify({...cap, recent_feedback:undefined, conversation:undefined}, null, 2);
    get('cap-start').textContent = cap.status === 'running' ? "Running" : cap.session_id ? "Start new task" : "Start";
    get('cap-pause').disabled = cap.status !== 'running';
    const rows = cap.conversation || [], interventions=cap.continuations||[], nextSignature = JSON.stringify([cap.session_id, rows, interventions]);
    if (signature === nextSignature) return;
    signature = nextSignature;
    const chat = get('cap-chat'), atBottom = chat.scrollHeight - chat.scrollTop - chat.clientHeight < 50;
    if (session !== cap.session_id) {
      session = cap.session_id; cards.clear(); details.clear();
      const task = {physical_task:'pick-place',physical_probe:'probe',physical_readonly:'visual',visual_preparation:'visual'}[cap.task?.metadata?.mode] ||
        {'green-cube-to-plate':'pick-place','arm-tracking-probe':'probe','visual-preparation':'visual'}[cap.task?.task_name];
      if (task) { get('cap-task').value = task; get('cap-task').dataset.restored = '1'; }
    }
    const nodes = [];
    let nextIntervention=0;
    function appendInterventions(turn){
      while(nextIntervention<interventions.length && interventions[nextIntervention].before_turn<=turn){
        const entry=interventions[nextIntervention++], node=el('details','chat-card chat-input');
        node.append(el('summary','chat-summary',"You · Continue current task"));
        const body=el('div','chat-body');body.append(el('p','chat-prose',entry.message));
        body.append(el('small','chat-meta',new Date(entry.time*1000).toLocaleString()));node.append(body);nodes.push(node);
      }
    }
    for (const row of rows) {
      appendInterventions(row.turn);
      nodes.push(card(row, 'input', cap, request), card(row, 'ai', cap, request));
      if (row.has_feedback) nodes.push(card(row, 'feedback', cap, request));
    }
    appendInterventions(Infinity);
    chat.replaceChildren(...(nodes.length ? nodes : [el('p', 'cap-empty', "No conversation yet.")]));
    if (atBottom) chat.scrollTop = chat.scrollHeight;
    get('cap-collapse').onclick = () => chat.querySelectorAll('details').forEach(node => node.open = false);
  };
})();
