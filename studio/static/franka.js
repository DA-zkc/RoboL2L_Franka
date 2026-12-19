import {ownershipView} from "./ownership.mjs";
import { operator, stationRequest, endDisplayedExperiment, openLease, leaseReady, controlHeaders, controlPageHint, reconnectControlPage, readDesk } from "./native.mjs";
import { activity, diagnosis, actionIssue } from "./adapt.mjs";
// Restore this tab before optional widgets load. No hardware action is requested.
if (operator) openLease().catch(e=>console.warn("Control page connection unavailable",e.name));
// A running Runtime can serve updated JS with the previous HTML shell and asset list.
const hasWidgets = !!document.getElementById("station-widgets");
const controls = (hasWidgets || !operator)
  ? await import("./controls.mjs").catch(() => null)
  : null;
const destinations = controls?.destinations ?? {};
const toolTitle = path => controls?.toolTitle(path);
const embeddedTools = operator && hasWidgets && !!controls;
const $ = (s) => document.querySelector(s),
  E = (v) =>
    String(v ?? "").replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );
const rooms = {
  desk: ["Experiment desk", "flask-conical", "Workspace"],
  manual: ["Manual control", "sliders-horizontal", "Workspace"],
  history: ["Run history", "history", "Workspace"],
  hardware: ["Hardware", "cable", "Station"],
  calibration: ["Calibration", "calibration-board", "Station"],
  safety: ["Safety & recovery", "shield", "Station"],
  library: ["Tasks & models", "layers", "Workbench"],
  tools: ["Advanced tools", "wrench", "Workbench"],
  guide: ["Operator guide", "book-open", "Help"],
};
const icon = (k) =>
    '<svg class="ic" aria-hidden="true"><use href="/assets/icons.svg#' +
    k +
    '"></use></svg>',
  link = (p, l) => '<a class="fr-link" href="#' + p + '">' + E(l) + " →</a>",
  actionLink = (p, label) => '<a class="action" href="#' + p + '">' + E(label) + "</a>",
  line = (k, v) =>
    '<div class="fr-line"><span>' +
    E(k) +
    "</span><b>" +
    E(v ?? "Unknown") +
    "</b></div>",
  fold = (k, v) =>
    "<details><summary>" + E(k) + "</summary>" + v + "</details>",
  pre = (o) =>
    "<pre>" +
    E(
      typeof o === "string" ? o : JSON.stringify(o ?? "Not recorded", null, 2),
    ) +
    "</pre>",
  section = (k, body) => "<section><h2>" + E(k) + "</h2>" + body + "</section>",
  note = (t) => '<p class="fr-note">' + E(t) + "</p>",
  native = (id,label) => embeddedTools ? link(destinations[id], label)
    : note(operator ? label + " is unavailable in this Runtime version." : label + " is available in the operator console."),
  lock = (l) =>
    '<button disabled title="Read-only preview">' + E(l) + "</button>",
  opt = (k, l, selected) =>
    '<option value="' +
    E(k) +
    '" ' +
    (selected === k ? "selected" : "") +
    ">" +
    E(l) +
    "</option>",
  title = (x) => String(x ?? "Unknown").replaceAll("_", " "),
  obj = (x) => (typeof x === "object" ? JSON.stringify(x) : x);
const draft = {
  goal: "",
  criteria: "",
  meta: "",
  lib: "",
  speed: "0.05",
  reset: "0.3",
  model: "",
  recordGlobal: false,
  recordWrist: false,
};
let page = "",
  s = null,
  err = "loading",
  setup = null,
  act = null,
  part = "",
  camera = "global",
  channel = "rgb",
  stateTicket = 0,
  setupTicket = 0,
  historyTicket = 0,
  recordTicket = 0,
  history = null,
  record = null,
  chosen = "",
  recordBusy = false,
  lastRecord = 0,
  cal = null,
  calKey = 0,
  activityBusy = false;
const get = async (path) => {
  const r = await fetch("/api/" + path, { cache: "no-store" });
  if (!r.ok) {
    let d = {};
    try {
      d = await r.json();
    } catch {}
    throw Error(d.error || "read_unavailable");
  }
  return r.json();
};
const modal = (t, html) => {
  const el = $("#details");
  dialogSeq++;
  el.dataset.evidenceRun="";
  $("#modal-body").innerHTML =
    '<h2 id="detail-heading">' + E(t) + "</h2>" + html;
  if (!el.open) el.showModal();
};
const sub = (id, html) => {
  const el = document.getElementById(id);
  if (el && el._lastMarkup !== html) {
    el.innerHTML = html;
    el._lastMarkup = html;
  }
};
const isRun = () =>
  s?.experiment?.session_id &&
  !["idle", "completed", "stopped", "exhausted"].includes(s.experiment.status);
const mode = () =>
  setup?.mode === "fixture"
    ? "Software fixture"
    : setup?.mode === "api"
      ? setup.profiles?.[setup.profile]?.model || "API profile"
      : setup?.codex_model || setup?.mode || "Unknown";
let deskSample = null, deskIssue="", deskTicket=0;
const sameScope=(a,b)=>!!a && !!b && a.owner===b.owner && a.generation===b.generation && a.experiment?.session_id===b.experiment?.session_id;
const deskReading=(x,at,data)=>({owner:x.owner,generation:x.generation,session:x.experiment?.session_id,at,data});
const freshDesk=(x=s)=>deskSample && x && deskSample.owner===x.owner && deskSample.generation===x.generation &&
  deskSample.session===x.experiment?.session_id && Date.now()>=deskSample.at && Date.now()-deskSample.at<10000 ? deskSample.data : null;
let loginPending = false;
function showDeskLogin() {
  if (loginPending) return;
  modal("Sign in to Franka Desk",
    note("Sign in to read Desk status. To transfer control, choose Acquire control in Desk access.") +
    note("Credentials stay in Runtime memory. Changing accounts releases any control held by the previous account. Signing in does not change operating mode or move the robot.") +
    '<form id="desk-sign-in" autocomplete="off"><label>Desk username<input name="username" required autocomplete="off"></label><label>Desk password<input name="password" type="password" required autocomplete="off"></label><button class="action primary" type="submit">Sign in</button><p role="status" id="desk-login-result"></p></form>');
}
function gateDesk(snapshot=s, d=freshDesk(snapshot)) {
  if (!operator || snapshot?.capabilities.synthetic) return "";
  if(!d)return deskLoginHint(deskIssue) || "Desk state unverified. Check Manual control.";
  if(!Object.hasOwn(d,"start_blocker"))return "Waiting for verified Desk start conditions in Manual control.";
  return (
    {
      desk_execution_required: "Switch to Execution in Manual control.",
      desk_brakes_locked: "Inspect the joint brakes in Safety & recovery.",
      desk_fci_inactive: "Enable FCI in Manual control.",
      desk_recovery_pending: "Resolve the reported recovery in Desk.",
    }[d.start_blocker] ||
    (d.start_blocker ? "Inspect the Desk recovery prompt." : "")
  );
}
async function sampleDesk(x,checkingStart=false) {
  if (
    !operator ||
    loginPending || manualPending || (deskMovePending && !checkingStart) || (x?.capabilities.synthetic && page!=="desk" && !manualVisible()) ||
    ((x.hand_busy ?? x.experiment.busy) && !x.experiment.review_token)
  )
    return;
  const ticket=++deskTicket, started=Date.now();
  try {
    const v = await readDesk(x);
    if(ticket!==deskTicket || !sameScope(s,x))return false;
    deskIssue=v.ok ? "" : v.error || "";
    deskSample=v.ok && v.state ? deskReading(x,started,v.state) : null;
    return !!freshDesk(x);
  } catch (e) {
    if(ticket===deskTicket && sameScope(s,x)){deskIssue=e.message;deskSample=null;}
    return false;
  }
}
const currentModel = () =>
  setup?.mode === "api" ? setup.profile : setup?.mode;
const modelOptions = () => [
  ...(setup?.codex_model ? [["codex", setup.codex_model]] : []),
  ...Object.entries(setup?.profiles || {}).map(([k, v]) => [
    k,
    [String(v.name||k).replace("默认 / Default","Default"),v.model].filter(Boolean).join(" · "),
  ]),
];
const parameter = () =>
  '<div class="run-setup"><fieldset class="meta-choice"><legend title="Reference material">Meta guidance</legend><div class="switches">' +
  [
    ["with", "With Meta"],
    ["without", "Without Meta"],
  ]
    .map(
      ([k, l]) =>
        '<button data-meta="' +
        k +
        '" aria-pressed="' +
        (draft.meta === k) +
        '">' +
        l +
        "</button>",
    )
    .join("") +
  '</div></fieldset><label title="FR3 experiment speed factor"><span class="speed-prefix">Recommended </span><span class="speed-caption">experiment speed <span class="speed-unit">(0 &lt; s ≤ 1) · FR3 factor</span></span><input data-draft="speed" type="number" step="any" max="1" value="' +
  E(draft.speed) +
  '"></label>' +
  (draft.meta === "with"
    ? '<label>Meta reference library<select data-draft="lib">' +
      opt("", "Select a library", draft.lib) +
      (setup?.libraries || [])
        .map((x) => opt(x.name, x.name, draft.lib))
        .join("") +
      "</select></label>"
    : "") +
  "</div>";
const cam = () =>
  '<section class="camera"><div class="camtools"><h2>Workcell view</h2><button class="viewall" data-all-views aria-label="View all cameras">' + icon("grid-2x2") + ' All views</button><label>Channel <select id="channel">' +
  opt("rgb", "Color", channel) +
  opt("depth", "Depth", channel) +
  '</select></label></div><div class="screen"><img id="frame" hidden alt="Selected Franka camera"><span id="frame-note">Waiting for a camera frame</span><button class="expand" data-full title="Enlarge camera view">' +
  icon("focus") +
  '</button></div><div class="camfoot"><div id="roles">' +
  ["global", "wrist"]
    .map(
      (k) =>
        '<button data-camera="' +
        k +
        '" aria-pressed="' +
        (camera === k) +
        '">' +
        E(k.charAt(0).toUpperCase() + k.slice(1)) +
        "</button>",
    )
    .join("") +
  '</div><small id="camMeta"></small></div></section>';
const cameraRoles = ["global", "wrist"];
let calBand="rgb",calPane="results",libraryTab="tasks";
function calibrationViews(prefix="frame") {
  return '<div class="calibration-views">' + cameraRoles.map(role => {
    const label = role === "global" ? "Global camera" : "Wrist camera";
    const id = prefix+"-" + role;
    return '<section class="camera"><div class="camtools"><h2>' + label +
      '</h2><small data-view-channel>'+E((prefix==='grid'?channel:calBand)==='depth'?'Depth':'Color')+'</small></div><div class="screen"><img id="' + id +
      '" hidden alt="' + label + ' color view"><span id="' + id +
      '-note">Waiting for a camera frame</span></div></section>';
  }).join("") + '</div>';
}
const depthRecording = () => s?.experiment?.recording_channels?.includes("depth") === true;
const recordingChoices = () => ["Global","Wrist"].flatMap(x=>[
  [x,x.toLowerCase(),x+" color"], ...(depthRecording()?[[x+"Depth",x.toLowerCase()+":depth",x+" depth"]]:[])
]);
const startTarget = x => x?.experiment?.next_experiment_initial_position?.reference || x?.experiment?.initial_position_config?.reference;
const describeTarget = ref => {
  if(!ref)return "No saved target is configured.";
  const joints=ref.joint_positions?.primary, opening=ref.gripper_positions?.primary;
  return (ref.scope==="next_experiment"?"One-time experiment target":"Saved station target")+" · "+
    (Array.isArray(joints)?joints.map(v=>Number(v).toFixed(2)).join(", ")+" rad":"unavailable joints")+" · "+
    (Number.isFinite(opening)?(8*opening).toFixed(1)+" cm opening":"unverified gripper target");
};
const startBinding = x => JSON.stringify([x?.owner,x?.experiment.session_id,
  x?.experiment.next_experiment_initial_position?.reference?.sha256,
  x?.experiment.initial_position_config?.reference?.sha256,currentModel(),mode()]);
let pendingReturn=null;
const resetFactor = () => page==="calibration" ? 0.3 : Number(draft.reset);
function resetReason(){
  if(manualPending || deskMovePending)return "Wait for the current station request.";
  if(pendingReturn?.owner && pendingReturn.owner===s?.owner && pendingReturn.generation===s?.generation)return "A reset receipt is pending. Inspect the current job in Hardware before another return.";
  if(!operator||!leaseReady())return "Open the operator console to reset.";
  if(!s?.experiment?.idle_reset_supported)return "Standalone reset is unavailable in this Runtime.";
  if(isRun()||s?.experiment?.busy||s?.capabilities?.busy)return "Wait for the station to become idle.";
  if(!s?.experiment?.initial_position_config?.reference?.sha256)return "Record a fixed start in Hardware first.";
  if(!(resetFactor()>0&&resetFactor()<=1))return "Set a reset speed above zero and at most one in Review setup.";
  // The preparation shortcut checks device readiness on click. Calibration keeps its live gate.
  return page==="desk" ? "" : resetSafetyReason(s,freshDesk());
}
function resetSafetyReason(current,desk){
  if(current.capabilities.paused||current.capabilities.faulted)return "Inspect Safety & recovery before resetting.";
  if(!current.capabilities.synthetic && desk?.has_control!==true)return "Verify Studio control in Manual control.";
  return gateDesk(current,desk);
}
const openHandButton=()=>'<button type="button" class="action" data-task-open aria-describedby="task-hand-status" disabled>Open gripper</button>';
const openHandStatus=()=>'<small id="task-hand-status" role="status"></small>';
function resetButton(){return '<button type="button" class="action" data-idle-reset disabled>Reset</button>';}
function form() {
  return (
    '<div class="workform"><div class="kicker">Experiment preparation</div><h2>New experiment</h2><label title="Task goal">Task goal<textarea data-draft="goal" rows="2" placeholder="What should the robot do?">' +
    E(draft.goal) +
    '</textarea></label><label title="Success criteria">Success criteria<textarea data-draft="criteria" rows="2" placeholder="What should the final scene look like?">' +
    E(draft.criteria) +
    '</textarea></label><div id="params">' +
    parameter() +
    '</div><div class="prepstrip" id="preflight"></div><div class="draft-actions">' + command("start","Start experiment",false) + openHandButton() + resetButton() + '<button type="button" class="action" data-review>Review setup</button>' +
    actionLink("library", "Load a saved task") +
    actionLink("manual", "Correct the scene") +
    '</div><div class="draft-notes"><small id="start-hint" role="status"></small>'+openHandStatus()+'<small data-reset-hint></small><small>' +
    (operator
      ? "Draft stays in this tab until you start."
      : "Draft stays in this tab. Starting a run is locked in preview.") +
    "</small></div></div>"
  );
}
const command = (k, l, ok = true) =>
  '<button class="action" data-run-action="' +
  k +
  '" ' +
  (operator && (k==="end" || leaseReady()) && ok ? "" : "disabled") +
  ">" +
  E(l) +
  "</button>";
function reviewBlockers(checkingOwnMove=false,current=s){
  const num = (x) => Number.isFinite(+x) && +x > 0 && +x <= 1,
    missing = [
      operator && !leaseReady() && "Waiting for the control page to reconnect.",
      gateDesk(current),
      (manualPending || (deskMovePending && !checkingOwnMove)) && "Wait for the current station request.",
      current?.experiment?.session_id && !["idle","completed","stopped","exhausted"].includes(current.experiment.status) && "Finish the current experiment first.",
      draft.model && draft.model!==currentModel() && "Apply this model in Tasks & models before starting.",
      !setup && "Waiting for current model and reference settings.",
      !draft.goal.trim() && "Enter a task goal.",
      !draft.criteria.trim() && "Enter success criteria.",
      !num(draft.speed) && "Experiment speed must be above 0 and at most 1.",
      !num(draft.reset) && "Reset speed must be above 0 and at most 1.",
      !draft.meta && "Choose a Meta condition.",
      draft.meta === "with" && !draft.lib && "Select a named library.",
      !current && "Runtime status is unavailable.",
      startTarget(current) && !Number.isFinite(startTarget(current).gripper_positions?.primary) &&
        "The starting pose has no gripper opening. Record it again in Hardware → Starting poses.",
      current?.experiment?.initial_position_config?.required &&
        !current.experiment.initial_position_config.configured &&
        "Starting pose is unverified.",
      current?.capabilities?.busy && "Station busy. Wait for the current receipt.",
      current?.experiment?.busy && "An experiment operation is in progress.",
    ].filter(Boolean);
  return missing;
}
function review() {

  const missing=reviewBlockers();
  return modal(
    "Review experiment setup",
    '<div class="fr-list">' +
      note(
        "Start can return the arm and gripper to the recorded target before capturing the initial scene.",
      ) +
      line("Return target",describeTarget(startTarget(s))) +
      line("Task goal", draft.goal || "Missing") +
      line("Success criteria", draft.criteria || "Missing") +
      line(
        "Meta guidance",
        draft.meta === "with"
          ? "With Meta · " + (draft.lib || "Select a library")
          : draft.meta === "without"
            ? "Without Meta"
            : "Not selected",
      ) +
      line("Recommended experiment speed", draft.speed + " · FR3 factor") +
      '<label>Model for this draft <select data-draft="model">' +
      opt("", "Station selection · " + mode(), draft.model) +
      modelOptions()
        .map(([k, l]) => opt(k, l, draft.model))
        .join("") +
      "</select></label>" +
      fold(
        "Return settings",
        '<label>Reset speed factor <input data-draft="reset" type="number" step="any" max="1" value="' +
          E(draft.reset) +
          '"></label>' +
          note(
            "Independent FR3 return factor. Starting a run or authorizing a reset can move the arm.",
          ),
      ) +
      fold(
        "Record camera video",
        recordingChoices().map(([field,key,label])=>'<label><input type="checkbox" data-check="record'+field+'" '+(draft["record"+field]?"checked":"")+'> '+label+'</label>').join(" ") +
        note(depthRecording()?"Depth includes a preview video and metric frames in the run export.":"This Runtime supports color recording only."),
      ) +
      '<div class="fr-line"><span>Preflight</span><b id="preflight-feedback">'+E(missing.join(" ") || "Ready for the final station check.")+'</b></div>' +
      '<div class="fr-actions">' +
      '<button class="action" data-close>Done</button>' +
      actionLink("hardware", "Inspect hardware") + actionLink("manual","Manual control") +
      "</div></div>",
  );
}
function rail() {
  return (
    '<div class="rail">' +
    [
      ["Runtime", s ? "Reporting" : err === "busy" ? "Busy" : "Unavailable"],
      ["Arm", title(s?.device?.robot_mode || "Unverified")],
      [
        "Cameras",
        s?.capabilities?.cameras?.length === 2 ? "2 configured" : "Unverified",
      ],
      [
        "Motion",
        s?.capabilities?.motion_enabled === true
          ? "Enabled in Runtime"
          : s?.capabilities?.motion_enabled === false
            ? (["generating","reviewing"].includes(s?.experiment?.status)?"Held during "+(s.experiment.status==="generating"?"generation":"review"):"Disabled in Runtime")
            : "Unknown",
      ],
    ]
      .map(([k, v]) => "<div><small>" + k + "</small><b>" + E(v) + "</b></div>")
      .join("") +
    link("hardware", "Inspect hardware") +
    "</div>"
  );
}
function desk(force) {
  const key = "desk/" + (isRun() ? s.experiment.session_id : "draft");
  if (!$("#body .deskline")) {
    $("#body").innerHTML = '<div id="rail"></div><div class="deskline">'+cam()+
      '<section class="taskarea"><div id="task"></div><div id="task-scene" hidden></div></section></div><section class="logarea"><div class="sectionhead"><h2>Experiment record</h2>' +
      "" + '</div><div id="log"></div></section>';
    resetFrame();
    part = "";
  }
  const scene=$("#task-scene");
  if(scene && part!==key){scene.hidden=true;scene.replaceChildren();manualMessage="";}
  if(!s?.experiment){
    part="unverified";sub("rail",rail());
    const busy=err==="busy",loading=err==="loading";
    sub("task","<h2>"+(busy?"Station busy":loading?"Reading Runtime…":"Experiment status unavailable")+"</h2>"+
      note(busy?"Another operation is using the station. Status will refresh automatically.":"Wait for a current Runtime reading before starting or continuing.")+link("hardware","Inspect hardware"));
    sub("log",note("Waiting for the current experiment record."));return;
  }
  if(part!==key && !isRun()) sub("task",form());
  part=key;
  sub("rail", rail());
  const e = s?.experiment || {};
  if(!isRun() && $("#run-controls") && $("#details").open)$("#details").close();
  $("#task").closest(".deskline").classList.toggle("running-desk",!!isRun());
  cameraInfo();
  if (isRun()){
    sub("task", timeline(e));
    paintManual();
    if($("#run-controls") && $("#details").open){
      if($("#run-controls").dataset.session===e.session_id) sub("run-controls",runControls(e));
      else $("#details").close();
    }
  }
  else
    sub(
      "preflight",
      "<div><small>Starting pose</small><b>" +
        (e.initial_position_config?.configured
          ? "Saved"
          : s
            ? "Not configured"
            : "Unknown") +
        "</b></div><div><small>Model mode</small><b>" +
        E(mode()) +
        "</b></div>",
    );
  if (!isRun()) {
    if (chosen) {
      chosen = "";
      recordTicket++;
      recordBusy = false;
      record = null;
    }
    sub(
      "log",
      note(
        e.session_id
          ? "The previous run is archived. This draft starts a separate experiment."
          : "No active experiment.",
      ) + link("history", "View run history"),
    );
    refreshPreflight();
    paintManual();
    return;
  }
  if (!chosen || chosen !== e.session_id) {
    record = null;
    discardArchive();chosen = e.session_id || "";
    lastRecord = 0;
    recordTicket++;
    recordBusy = false;
    sub(
      "log",
      note(chosen ? "Reading recorded evidence…" : "No experiment selected."),
    );
  }
  if (
    chosen &&
    !recordBusy &&
    (!lastRecord || (isRun() && Date.now() - lastRecord > 9000))
  )
    loadRecord(chosen);
  paintActivity();
}
const waitingStates=["waiting_reset","paused","interrupted","waiting_operator","error"];
function stageActions(e) {
  const waiting=waitingStates.includes(e.status);
  const reset=((waiting && !e.busy) || (e.review_token && !s?.capabilities?.busy)) && !manualPending && !deskMovePending && !s?.capabilities?.paused && !s?.capabilities?.faulted && !gateDesk();
  const retry=e.initialization_retry_available?"retry-initialization":e.review_retry_supported?"retry-review":e.model_retry_supported?"retry-model":null;
  const extra=retry?command(retry,{"retry-initialization":"Retry initial capture","retry-review":"Retry review","retry-model":"Retry model request"}[retry],!e.busy):
    waiting?command("confirm-reset",e.attempts>=(e.maximum_attempts??8)?"Continue to final assessment":"Reset and continue",!manualPending && !deskMovePending && !e.busy && !e.model_failure_blocks_reset && !gateDesk()):"";
  return '<div class="experiment-stops">'+openHandButton()+command("return","Reset",reset)+extra+command("pause","Stop next dispatch",e.busy && !["paused","ending"].includes(e.status) && !s?.capabilities?.paused)+
    command("end",e.status==="ending"?"Ending…":"End experiment",e.status!=="ending")+'</div>'+openHandStatus();
}
function runControls(e){
  return line("Phase",phaseLabel(e))+note("Reset restores the saved pose. Reset and continue also authorizes the next experiment step.")+
    (e.review_token?note("You can adjust the hand, move the arm, or reset while the model reviews the saved observation."):e.busy?note("You can end the experiment now. Any command already sent may finish."):"")+
    (e.reason?line("Last recorded event",title(e.reason)):"")+
    (e.assistance_request?fold("Assistance request",pre(e.assistance_request)):"")+
    '<div class="fr-actions">'+(["waiting_operator","error"].includes(e.status)?command("note","Record intervention",!e.busy):"")+
    actionLink("safety","Safety & recovery")+"</div>";
}
function phaseLabel(e){
  return ({waiting_reset:"Awaiting reset",waiting_operator:"Operator attention needed",error:"Run error"})[e.status]||heading(e.status);
}
function timeline(e){
  const attention=waitingStates.includes(e.status);
  return '<div class="runhead"><span class="runlabel">Current experiment</span><span class="attempts">Attempts <b>'+E(e.attempts??"—")+' / '+E(e.maximum_attempts??8)+'</b></span></div>'+
    '<h2 class="runstate '+(attention?'attention':'')+'">'+E(phaseLabel(e))+'</h2>'+stageActions(e)+
    '<p class="note">'+(e.status==='ending'?'End requested. Waiting for outstanding receipts.':e.busy?'End experiment stops further dispatch and saves the run.':'Stopping the next dispatch lets the current action finish. Ending the experiment keeps its record.')+'</p>'+
    (e.error_category||e.status==="error"||e.status==="waiting_operator"?
      (e.reason?line("Recorded reason",title(e.reason)):"")+note(diagnosis(s,err)[1])+link(diagnosis(s,err)[2],rooms[diagnosis(s,err)[2]][0]):
      attention && gateDesk()?note(gateDesk())+link(deskSample?.data?.start_blocker==="desk_brakes_locked"||deskSample?.data?.start_blocker==="desk_recovery_pending"?"safety":"manual","Inspect Desk status"):
      e.status==="waiting_reset"?note("Review the scene before authorizing the next attempt."):
      e.status==="reviewing"?note(e.review_token?"Review uses the saved observation. Manual adjustments and reset do not start the next attempt.":"Review uses the saved observation."):"")+
    '<p id="activity" class="agent-activity" role="status"></p>'+
    '<div class="brief"><div class="brieftop"><span>Task</span>'+btn("data-brief","Full brief →")+'</div><p class="task-excerpt" dir="auto">'+E(e.goal||"No goal recorded.")+'</p></div>'+
    '<div class="runlinks">'+btn("data-inspect-versions","Inspect versions →")+btn("data-controls","Run controls →")+btn('data-scene aria-controls="task-scene"',"Correct the scene")+'</div>';
}
function paintActivity() {
  const el = $("#activity");
  if (!el) return;
  const v = activity(s, act);
  el.className = "agent-activity";
  el.hidden = !v;
  el.dataset.warn = String(v?.[1] || false);
  const html=v?"<strong>Coding agent</strong> · "+E(v[0]):"";
  if(el.innerHTML!==html)el.innerHTML=html;
}
function videoEvidence(session, videos){
  return Object.entries(videos||{}).map(([key,v])=>{
    const label=key.includes(":depth")?key.replace(":depth"," depth"):key+" color";
    if(!v.written||!v.file)return note(label+" recording unavailable. "+(v.error||"No frames were recorded.")+" Check Hardware before the next run.");
    const q=new URLSearchParams({id:session,file:v.file});
    const playback="/api/playback?"+q, original="/api/video?"+q;
    const legacy=operator && record?.view_schema!==2 && location.origin==="http://127.0.0.1:8771";
    const play=legacy?'<a class="action" href="http://127.0.0.1:8785'+E(playback)+'" target="_blank" rel="noopener">Play recording ↗</a>':
      '<button class="action" data-play-recording>Play recording</button>';
    return '<figure><figcaption>'+E(heading(label))+' · '+E(v.frames??"—")+' frames</figcaption><video hidden controls playsinline preload="none" data-play-url="'+E(playback)+'" aria-label="'+E(label)+'"></video>'+
      '<div class="fr-actions">'+play+'<a class="action" download="'+E(v.file)+'" href="'+E(original)+'">Download original MP4</a></div><span role="status"></span></figure>'+
      (v.depth_data_file?line("Metric frames in evidence ZIP",v.depth_data_file):"");
  }).join("");
}
const tabs = [["versions","Versions & code"],["events","Timeline"],["initial","Initial scene"],["inputs","Agent input"],["result","Outcome & export"]];
const segments = (key, options, active) => '<div class="switches" role="group" aria-label="'+E(key)+'">'+options.map(([k,label])=>
  '<button data-'+key+'="'+E(k)+'" aria-pressed="'+(k===active)+'">'+E(label)+'</button>').join("")+'</div>';
const btn = (attr,label) => '<button type="button" class="action" '+attr+'>'+E(label)+'</button>';
const heading = value => title(value).replace(/^./, c=>c.toUpperCase());
const archive = rid => '<a class="action" download href="/api/export?id='+encodeURIComponent(rid)+'">Export evidence ZIP ↓</a>';
let selection = {}, dialogSeq = 0, archiveCache=null,archiveRead=null;
function recordSelection(r){
  if(selection.id!==r.session_id) selection={id:r.session_id,tab:"versions"};
  const vs=r.versions||[], v=vs.find(x=>x.version===selection.version)||vs.at(-1);
  const ps=v?.programs||[], p=ps.find(x=>x.program_id===selection.revision)||ps.at(-1);
  return {vs,v,ps,p};
}
function replaySection(r,v){
  const ready=operator && leaseReady() && v.status==="finished" && !!s && !s.experiment?.busy && (!isRun()||s.experiment.session_id===r.session_id);
  return fold("Independent replay",line("Replay target",v.programs?.at(-1)?.program_id || "Original program")+
    (v.replays||[]).map((x,i)=>fold("Rerun "+(i+1)+" · "+title(x.status),line("Program",x.program_id)+line("Receipt",x.id)+note(x.reason||"")+videoEvidence(r.session_id,x.videos))).join("")+
    '<div class="fr-actions"><label><input type="checkbox" data-rerun-record '+(ready?'':'disabled')+'> Global color</label>'+
    (depthRecording()?'<label><input type="checkbox" data-rerun-depth '+(ready?'':'disabled')+'> Global depth</label>':'')+
    '<button class="action" data-rerun="'+E(v.version)+'" '+(ready?'':'disabled')+'>Reset &amp; rerun</button></div>');
}
function eventList(events) {
  return events?.length ? '<ol class="fr-events">'+events.map(x=>'<li><time>'+E(Number.isFinite(x.time)?new Date(x.time*1000).toLocaleTimeString():"")+
    '</time> <b>'+E(heading(x.status||x.node||x.kind||x.event||"Event"))+'</b> '+E(x.note||x.reason||x.detail||"")+'</li>').join("")+'</ol>' : note("No entries recorded.");
}
function renderRecord(r) {
  if(!r)return note("Reading experiment evidence…");
  const {vs,v,ps,p}=recordSelection(r), tab=selection.tab;
  let body="";
  if(tab==="versions" && !v)body=note(r.status==="generating"?"Generating v"+String(r.attempts??0).padStart(2,"0")+". Source and execution feedback appear here when the Runtime records them.":"No program versions recorded yet.");
  if(tab==="versions" && v){
    const counted=v.counted??p?.counted;
    body=segments("version",vs.map(x=>[x.version,x.version]),v.version)+
      '<div class="revision"><div>'+line("Version outcome",heading(v.outcome||v.status))+line("Counted attempt",counted===true?"Yes":counted===false?"No":"Not recorded")+
      '</div><label>Program revision <select id="revision" '+(!ps.length?'disabled':'')+'>'+ps.map((x,i)=>opt(String(i),(x.program_id||"Original program")+" · "+heading(x.status||v.status),String(ps.indexOf(p)))).join("")+'</select></label></div>'+
      '<div class="trace-entry"><div><h3>Code execution</h3><span>'+(p?.calls?.length??0)+' recorded calls</span></div>'+
      (p?.calls?.length?btn('data-trace="0"','View execution trace'):"")+'</div>'+
      fold("Program source",(p?.source_sha256?line("Source SHA-256",p.source_sha256):"")+pre(p?.source?p.source.split("\n").map((x,i)=>String(i+1).padStart(3)+"  "+x).join("\n"):"Source not recorded yet."))+
      fold("PRE-A · analysis and PRE-B · prediction",pre(p?.player_pre||{analysis:p?.pre_a??null,prediction:p?.pre_b??null}))+
      fold("Execution feedback and measured motion",pre({reason:p?.reason||v.reason, failure:v.failure, error:p?.error,feedback:p?.feedback,motion:p?.motion||v.motion,machine_checks:p?.rejected}))+
      fold("POST · review",pre(p?.player_post||p?.post||v.post||"Awaiting review"))+
      fold("Observation references",pre({before:p?.before||v.before,after:p?.after||v.after}))+videoEvidence(r.session_id,p?.videos||v.videos)+replaySection(r,v);
  }
  if(tab==="events")body=section("Stage history",eventList(r.events))+fold("Pipeline steps",pre(r.steps||[]))+section("Human interventions",eventList(r.interventions))+
    fold("Model progress and failures",pre(r.model_failures||r.model_failure))+fold("Independent replays",pre(r.replays||[]));
  if(tab==="initial"){
    const i=r.initial;
    body=(i?line("Initial observation",i.observation_id)+(Number.isFinite(i.time)?line("Captured",new Date(i.time*1000).toLocaleString()):"")+
      '<div class="thumbs">'+(i.images||[]).map(x=>{
        // The original Runtime image read is restricted to the current session.
        const current=operator && r.session_id===s?.experiment?.session_id;
        if(operator && !current && r.view_schema!==2)
          return '<figure><button class="action" data-archived-frame="'+E(x.file)+'">View '+E(x.camera)+' initial frame</button></figure>';
        const url=current?"/api/hardware/experiment/image?"+new URLSearchParams({session:r.session_id,file:x.file}):"/api/initial-image?"+new URLSearchParams({id:r.session_id,file:x.file});
        return '<figure><img data-frozen loading="lazy" alt="'+E(x.camera)+' initial frame" src="'+E(url)+'"><figcaption>'+E(heading(x.camera))+'</figcaption></figure>';
      }).join("")+'</div>'+fold("Initial observation and device binding",pre(i)):note("No frozen initial observation is available in this record."))+
      fold("Frozen reset target",pre(r.initial_position))+archive(r.session_id);
  }
  if(tab==="inputs")body=section("Archived agent input",note("Inspect the messages saved for each model request. Images are represented by recorded references and hashes.")+
    btn("data-requests","Browse recorded requests"))+archive(r.session_id);
  if(tab==="result"){
    const m=r.reference_material;
    body=line("Model outcome",heading(r.outcome||r.status))+line("Independent physical success",r.physical_task_success===true?"Verified":"Not verified")+
      line("Meta guidance",m?.status==="present"?"With Meta · "+(m.names||[]).join(", "):m?.status==="absent"?"Without Meta":"Not recorded")+
      (m?.sha256?line("Reference SHA-256",m.sha256):"")+line("Run",r.session_id)+(r.reason?line("Recorded reason",title(r.reason)):"")+
      fold("Run details and review",pre({goal:r.goal,criteria:r.criteria,model:r.model,completion:r.completion_report,summary:r.operator_summary}))+
      '<div class="fr-actions">'+(embeddedTools && r.session_id===s?.experiment?.session_id?actionLink("desk/evidence","Run evidence & summary"):"")+archive(r.session_id)+"</div>";
  }
  return (page==="history"?"<h2>Selected run</h2>":"")+segments("record-tab",tabs,tab)+'<div class="record-content">'+body+'</div>'+(page==="history"?btn('data-reuse '+(isRun()?'disabled':''),'Use task in a new draft'):'');
}
function drawRecord(){
  const el=$("#log");
  if(!el||!record||record.session_id!==chosen)return;
  const html=renderRecord(record);
  if(el._lastMarkup===html)return;
  const opened=[...el.querySelectorAll("details[open]")].map(x=>x.firstElementChild.textContent);
  const playing=[...el.querySelectorAll("video[data-play-url][src]")];
  const checks=[...el.querySelectorAll(".fr-actions input:checked")].map(x=>({...x.dataset}));
  const selected=recordSelection(record), scope=JSON.stringify([chosen,selection.tab,selected.v?.version,selected.p?.program_id]);
  const preserve=el.dataset.scope===scope;
  sub("log",html);
  el.dataset.scope=scope;
  if(preserve){
    for(const old of playing){const fresh=[...el.querySelectorAll("video[data-play-url]")].find(x=>x.dataset.playUrl===old.dataset.playUrl);if(fresh){fresh.replaceWith(old);old.parentElement.querySelector("[data-play-recording]").hidden=true;}}
    for(const d of el.querySelectorAll("details"))d.open=opened.includes(d.firstElementChild.textContent);
    for(const c of el.querySelectorAll(".fr-actions input"))if(!c.disabled)c.checked=checks.some(x=>Object.keys(x)[0] in c.dataset);
  }
}
const evidenceModal=(name,html)=>{modal(name,html);$("#details").dataset.evidenceRun=chosen;};
function showTrace(offset){
  if(!record||record.session_id!==chosen)return;
  const {v,p}=recordSelection(record),calls=p?.calls||[],start=Math.max(0,Math.min(Math.floor((calls.length-1)/25)*25,offset));
  if(!v||!p||!calls.length)return;
  selection.version=v.version;selection.revision=p.program_id;
  const pager='<div class="trace-pager"><span>Calls '+(start+1)+'–'+Math.min(start+25,calls.length)+' of '+calls.length+'</span>'+
    (start?btn('data-trace="'+(start-25)+'"',"Previous"):"")+(start+25<calls.length?btn('data-trace="'+(start+25)+'"',"Next"):"")+'</div>';
  evidenceModal("Execution trace",line("Program",v.version+" · "+(p.program_id||"Original program"))+pager+
    calls.slice(start,start+25).map((c,i)=>'<button class="receipt" data-call="'+E(c.id)+'" data-prog="'+E(p.program_id||"")+'" data-ver="'+E(v.version)+'" data-offset="'+start+'"><b>#'+(start+i+1)+' · L'+E(c.line??"—")+'</b> '+E(c.tool)+' · '+(c.ok===true?"OK":c.ok===false?"Failed":"Unknown")+' →</button>').join(""));
}
let legacyDetail=null;
async function loadRecord(id) {
  const token = ++recordTicket;
  recordBusy = true;
  lastRecord = Date.now();
  let received=null;
  try {
    const r = await get("record?id=" + encodeURIComponent(id));
    if (token !== recordTicket || id !== chosen) return;
    if(r.session_id !== id) throw Error("record_session_changed");
    received=r;
    if(operator && !r.view_schema){
      const k=JSON.stringify([s?.owner,id,r.status,r.attempts,r.versions?.map(v=>[v.version,v.status,v.programs?.map(p=>[p.program_id,p.status,p.calls?.length])])]);
      if(legacyDetail?.key!==k){
        const raw=await get("hardware/experiment/record?id="+encodeURIComponent(id));
        if(token!==recordTicket || chosen!==id || raw.session_id!==id)return;
        const fields=(o,ks)=>Object.fromEntries(ks.filter(k=>o && k in o).map(k=>[k,o[k]]));
        const detail=fields(raw,["initial","initial_position","events","model_failures","replays"]);
        const versions=(raw.versions||[]).map(v=>({...fields(v,["version","before","after","motion","counted"]),programs:(v.programs||[v]).map(p=>({
          ...fields(p,["program_id","before","after","motion","counted","player_pre","player_post"]),feedback:fields(p.feedback,["result","stdout","error"])}))}));
        legacyDetail={key:k,detail,versions};
      }
      Object.assign(r,legacyDetail.detail);
      for(const v of r.versions||[]){
        const extra=legacyDetail.versions.find(x=>x.version===v.version);if(!extra)continue;
        const {programs,...meta}=extra;Object.assign(v,meta);
        for(const p of v.programs||[])Object.assign(p,programs.find(x=>x.program_id===p.program_id));
      }
    }
    record=r;drawRecord();
  } catch {
    if (token === recordTicket) {
      if(received?.session_id===id && !received.view_schema && operator){record=received;drawRecord();return;}
      record = null;
      sub("log", note("Record unavailable. Reopen this run to retry."));
    }
  } finally {
    if (token === recordTicket) recordBusy = false;
  }
}
const guidance = [
  [
    "Manual takeover",
    "Hand over ownership explicitly in Desk. Programming is for local hand guiding. Use the installed hand controls supported on site; never force the fingers. Execution gripper commands are unavailable in Programming.",
    "recovery-panel",
  ],
  [
    "Pause dispatch",
    "Holds the next Runtime dispatch. A command already running may continue. Pause is not an emergency stop.",
    "experiment-panel",
  ],
  [
    "Physical emergency stop",
    "Inspect and release the physical stop on site according to the station procedure. A web reading cannot confirm clearance. No unlock or motion is issued here.",
    "recovery-panel",
  ],
  [
    "Recover control",
    "Desk ownership, controller fault recovery, brake unlocking and Execution / FCI are separate operations. Unlocking can move joints slightly. Only a fresh matching condition should enable each action.",
    "recovery-panel",
  ],
  [
    "Reset and continue",
    "Reset can move the arm and gripper to the recorded target at the reset speed. Continuing needs a fresh human confirmation and observation. Restoring control alone never resumes the experiment.",
    "experiment-panel",
  ],
];
// The Manual page also works with the lightweight shell of an already-running Runtime.
let manualPending = false, deskMovePending = false, manualMessage = "";
function manualVisible(){
  return page==="manual" || (page==="desk" && isRun() && $("#task-scene")?.hidden===false);
}
function manualPage() {
  return section("Gripper opening", '<form id="studio-width-form" class="fr-actions">' +
    '<label>Target opening (cm) <input id="studio-width" type="number" min="0" max="8" step="any" required placeholder="0–8"></label>' +
    '<button class="action" type="submit" disabled>Set</button>' +
    '<button type="button" class="action" data-hand-cm="8" disabled>Open</button>' +
    '<button type="button" class="action" data-hand-cm="0" disabled>Close</button></form>' +
    '<p class="fr-note" id="manual-hand-hint"></p><p role="status" id="manual-receipt"></p>');
}
function deskLoginHint(issue) {
  if (issue === "desk_credentials_missing") return "This Runtime session has no Desk credentials. Sign in to read the operating mode.";
  if (issue === "desk_authentication_failed") return "Desk rejected the sign-in. Check the username, password and account access.";
  return "";
}
function manualReasons(current=s) {
  const mode=freshDesk(current)?.operating_mode;
  const common = !operator ? "Read-only preview." :
    !current || !leaseReady() || !(Date.now()/1000 - current.sampled < 10) ? "Waiting for a current Runtime connection." :
    manualPending || deskMovePending || loginPending || window.consoleDesk?.changing?.() ? "Waiting for the current request." :
    current.capabilities.busy || ((current.hand_busy ?? current.experiment.busy) && !current.experiment.review_token) ? "Station busy." :
    !mode ? deskLoginHint(deskIssue) || "Waiting for Desk mode." : "";
  return {mode,
    hand: common || (mode === "Programming" ? "Use the wrist Pilot-Mode button to select the hand. Hold left to open or right to close." :
    mode !== "Execution" ? "Remote hand control requires Execution mode." :
    current.capabilities.paused ? "Runtime dispatch is paused. Inspect Safety & recovery." :
    current.device?.robot_mode && !["idle","reflex"].includes(current.device.robot_mode) ?
      "Remote hand control requires a stationary arm. Check the reported mode in Safety & recovery." : "")};
}
function paintManual() {
  const shortcut=$("[data-task-open]");
  if(shortcut){
    const reason=manualReasons(s).hand;
    shortcut.disabled=!!reason;
    shortcut.title=reason || "Fully open the gripper (8 cm). Support the object and keep fingers clear.";
    $("#task-hand-status").textContent=[manualMessage,reason && "Gripper: "+reason].filter(Boolean).join(" ") || "Support the object before opening the gripper.";
  }
  if (!$("#studio-width-form")) return;
  const hand = manualReasons().hand;
  $("#studio-width-form").querySelectorAll("input,button").forEach(el => el.disabled = !!hand);
  $("#manual-hand-hint").textContent = hand || "Support any held object and keep fingers clear.";
  $("#manual-receipt").textContent = manualMessage;
}
async function manualHand(cm, shortcut=null) {
  const surface=shortcut?.closest("#task");
  const visible=()=>shortcut ? page==="desk" && surface?.isConnected && !!surface.querySelector("[data-task-open]") && cm===8 : manualVisible();
  if (!visible() || manualReasons(s).hand) return;
  if (!Number.isFinite(cm) || cm < 0 || cm > 8) return;
  const snapshot = s, form=$("#studio-width-form"), readAt=Date.now();
  let submitted=false;
  const sameRun=()=>s?.owner===snapshot.owner && s?.generation===snapshot.generation && s?.experiment?.session_id===snapshot.experiment.session_id;
  manualPending = true;
  manualMessage = "Checking Desk mode…";
  refresh();paintManual();
  try {
    const checked = await stationRequest("desk-operation", {action:"status"}, snapshot);
    if (!checked.ok || !checked.state) throw Error(checked.error || "Desk mode unverified");
    const fresh=await get("status");
    if (!visible() || (!shortcut && form!==$("#studio-width-form")) ||
        fresh.owner!==snapshot.owner || fresh.generation!==snapshot.generation ||
        fresh.experiment.session_id!==snapshot.experiment.session_id || fresh.experiment.attempts!==snapshot.experiment.attempts ||
        fresh.experiment.status!==snapshot.experiment.status || s?.owner !== snapshot.owner || s?.generation !== snapshot.generation ||
        s?.experiment?.session_id !== snapshot.experiment.session_id) throw Error("Session changed. Recheck the station.");
    deskSample = deskReading(snapshot,readAt,checked.state);
    manualPending = false;
    if (fresh.experiment.review_token !== snapshot.experiment.review_token) throw Error("experiment_session_changed");
    const reason = manualReasons(fresh).hand;
    manualPending = true;
    if (reason) throw Error(reason);
    const id = crypto.randomUUID();
    submitted=true;
    const job = fresh.experiment.review_token
      ? await sendReviewAction(shortcut?"open-gripper":"gripper",id,fresh,shortcut?undefined:{position:cm/8})
      : await stationRequest("manual/action", {request_id:id, action:"gripper", arguments:{position:cm/8}}, fresh);
    manualMessage = "Gripper request accepted. Waiting for its receipt…";
    paintManual();
    const done = await handReceipt(job, id, snapshot.owner);
    if (done.status !== "completed" || !done.result?.ok)
      throw Object.assign(Error(done.error?.message || done.error || done.result?.error?.message || done.result?.error || done.status),{dispatch:done.dispatch,status:done.status});
    if(!sameRun())return;
    const actual = done.result.execution?.diagnostics?.actual_width_mm;
    manualMessage = "Gripper command completed." + (Number.isFinite(actual) ? " Measured opening " + (actual/10).toFixed(2) + " cm." : "");
  } catch (error) {
    if(sameRun()){
      const [heading,hint]=actionIssue(error.status==="outcome_unknown"?"outcome_unknown":error);
      manualMessage=(!submitted || error.dispatch==="not_sent" ? "Gripper command was not sent. " : "")+
        (!submitted && heading==="Outcome unconfirmed" ? "The preflight reading did not complete. Check the connection in Manual control." : heading+". "+hint);
    }
  } finally {
    await poll();
    manualPending = false;
    refresh();paintManual();
  }
}
async function handReceipt(job, id, owner) {
  const deadline = Date.now() + 300000;
  while (job?.id === id && ["accepted","running"].includes(job.status) && Date.now() < deadline) {
    await new Promise(resolve => setTimeout(resolve, 300));
    const r = await fetch("/api/hardware/state", {cache:"no-store", signal:AbortSignal.timeout(5000)});
    if (!r.ok || r.headers.get("X-Runtime-Id") !== owner) break;
    job = (await r.json()).jobs?.[id];
  }
  if (job?.id !== id || ["accepted","running"].includes(job.status))
    throw Error("No final receipt. Check the device before another command.");
  return job;
}
function station() {
  const d = diagnosis(s, err);
  let body = "";
  if (page === "hardware")
    body =
      section(
        "Runtime connection",
        line(
          "Runtime",
          s ? "Reachable" : err === "busy" ? "Busy" : "Unavailable",
        ) +
          line("Robot backend", s?.capabilities?.robot_backend) +
          line("Collision checking", s?.capabilities?.collision_coverage?.status || "Unverified") +
          line(
            "Last robot mode",
            title(s?.device?.robot_mode || "Unverified"),
          ) +
          line(
            "Camera roles",
            (s?.capabilities?.cameras || []).join(" · ") || "Unknown",
          ) +
          note(
            "Opening this page does not connect the hardware or acquire Desk ownership.",
          ) +
          link("manual","Manual control") +
          '<a class="fr-link" href="http://127.0.0.1:8770/">Station connection →</a>',
      ) +
      section(
        "Starting pose",
        line(
          "Saved reference",
          s?.experiment?.initial_position_config?.reference?.sha256,
        ) +
          line(
            "One-time position",
            s?.experiment?.next_experiment_initial_position?.reference
              ?.sha256 || "None reported",
          ) +
          native("setup-panel", "Manage starting poses"),
      ) +
      link("calibration", "Inspect calibration");
  if (page === "safety")
    body =
      section(
        d[0],
        note(d[1]) +
          line(
            "Runtime motion permission",
            s
              ? s.capabilities.motion_enabled
                ? "Enabled"
                : "Disabled"
              : "Unknown",
          ) +
          line(
            "Desk operating mode",
            operator
              ? deskSample?.data.operating_mode
              : "Not independently sampled by preview",
          ) +

          line("Joint brakes", deskSample?.data.brake_state) +
          line("Physical emergency stop", "Confirm on site"),
      ) +
      guidance.map(([k, v]) => fold(k, note(v))).join("") +
      (operator ? "" : note("Device controls are available in the operator console."));
  if (page==="safety" && operator) body=note("Confirm physical emergency stops on site. Recovery and control handover never resume an experiment.")+
    link("manual","Manual control");
  if (page === "manual") {
    body = (!embeddedTools ? note(operator ? "Desk controls could not load. Reopen Manual control once the Runtime is available." : "Read-only preview. Use the operator console for Desk sign-in, ownership, mode and FCI.") : "") + manualPage();
    const signIn=$("[data-desk-login]");
    if(signIn){
      const account=$("[data-desk-account]"), hint=$("[data-desk-login-hint]");
      account.hidden=s?.capabilities?.synthetic===true;
      const verified=!!freshDesk()?.operating_mode;
      const waiting=s?.capabilities?.synthetic!==false;
      const busy=manualPending || deskMovePending || !!window.consoleDesk?.changing?.() || !!(s?.hand_busy ?? s?.experiment?.busy);
      signIn.classList.toggle("primary",!verified);
      signIn.querySelector("span").textContent=verified ? "Switch Desk account" : "Sign in to Desk";
      signIn.disabled=waiting || loginPending || busy;
      hint.textContent=waiting ? "Waiting for the Runtime connection." : loginPending ? "Checking Desk sign-in…" :
        busy ? "Finish the current operation before changing Desk credentials." : !leaseReady() ? (verified?"Signed in to Desk. ":"")+controlPageHint() : verified ? "Signed in to Desk." :
        "Sign in to read Desk status. Request control separately.";
    }
  }
  if (page === "calibration")
    body = '<div class="formfoot">'+resetButton()+'<small data-reset-hint></small></div>'+segments("cal-pane",[["results","Samples & results"],["board","Board & capture"]],calPane)+(calPane==="results"?section(
        "Camera calibration",
        note(
          "The digest identifies the configured camera baseline. Verify the physical mounting after any change.",
        ),
      ) +
      (cal
        ? cal
            .map((r) =>
              section(
                r.role === "wrist" ? "Wrist · Gemini 305" : "Global camera",
                line("Serial", r.serial) +
                  line(
                    "Configuration digest",
                    r.matches
                      ? "Matches baseline"
                      : "Mismatch — inspect before motion",
                  ) +
                  fold(
                    "Calibration evidence",
                    line("File", r.file) +
                      line("SHA-256", r.sha256) +
                      line(
                        "Recorded status",
                        r.status || "No acceptance status recorded",
                      ) +
                      (r.thresholds ? pre(r.thresholds) : ""),
                  ),
              ),
            )
            .join("")
        : note("Calibration evidence unavailable."))+note("Open Board & capture to inspect a camera’s samples or start a capture batch.") :
      section(
        "Capture and validation",
        note("Reset returns the arm and gripper to the saved station pose at reset factor 0.3. Finish hand guiding first. Capture and reset cannot run together.")+
        note("Finish active work and release the cameras before using a maintenance service. Capturing or solving a candidate does not deploy a baseline.") +
        (operator && hasWidgets ? '<div class="fr-actions"><button class="action" data-calibration="global">Global camera</button><button class="action" data-calibration="wrist">Wrist camera</button></div><div id="maintenance-area"></div>' : note(operator ? "Embedded calibration tools are unavailable in this Runtime version." : "Calibration tools are unavailable in read-only preview.")),
      ));
  if (page === "library"){
    const panels=[["tasks","Task presets"],["models","Model profiles"],["refs","Reference material"]];
    const suffix=location.hash.split("/")[1], tab=({profiles:"models",references:"refs",presets:"tasks"})[suffix] || libraryTab;
    body=segments("library-tab",panels,tab);
    if(tab==="tasks") body+=section("Task presets",(setup?.tasks||[]).map((t,i)=>'<div class="preset"><div><b>'+E(t.name||t.goal)+'</b>'+note(t.goal)+'</div>'+btn('data-preset="'+i+'" '+(isRun()?'disabled':''),"Use in draft →")+'</div>').join("")||note("No saved tasks."))+(embeddedTools && !suffix?link("library/presets","Manage task presets"):"");
    if(tab==="models")body+=section("Model profiles",line("Station selection",mode())+
      '<div class="fr-actions">'+modelOptions().map(([k,l])=>btn('data-model="'+E(k)+'" '+(isRun()?'disabled':''),"Use "+l+" in draft")).join("")+"</div>"+
      note("Apply a model while the station is idle."))+(embeddedTools && !suffix?link("library/profiles","Manage model profiles"):"");
    if(tab==="refs")body+=section("Reference material",(setup?.libraries||[]).map(x=>line(x.name,x.file_count+" files")).join("")||note("No reference libraries available."))+(embeddedTools && !suffix?link("library/references","Manage reference libraries"):"");
  }
  if (page === "tools")
    body = section(
      "Station tools",
      note(
        "Inspect a tool in this workspace. Opening it does not dispatch a command.",
      ) +
        [
          ["cap-panel", "CaP tasks"],
          ["motion-panel", "Pose & planning"],
          ["perception-panel", "Perception"],
          ["api-panel", "API explorer"],
          ["evidence-panel", "Diagnostics"],
        ]
          .map(([k, v]) => "<div>" + native(k, v) + "</div>")
          .join(""),
    );
  if (page === "guide")
    body =
      section(
        "Operator workflow",
        note(
          "Prepare a task and success criteria, choose Meta guidance and experiment speed, then Review setup. Inspect execution, review and recorded tool receipts in the Experiment record. Export evidence from Run history.",
        ) +
          Object.entries(rooms)
            .filter(([k])=>k!=="guide")
            .map(([k, r]) => "<div>" + link(k, r[0]) + "</div>")
            .join(""),
      ) +
      section(
        "Safety",
        note(
          "Use local guidance in Programming. Check the emergency stop on site. Releasing ownership, unlocking brakes, recovering a fault, resetting and continuing are distinct decisions.",
        ),
      );
  if (page!=="library" && operator && location.hash.includes("/") && toolTitle(location.hash.slice(1))) body=link(page,"Back to "+rooms[page][0]);
  const el = $("#body");
  if (body && el.dataset.value !== body) {
    const opened = [...el.querySelectorAll("details[open]")].map(
      (x) => x.firstChild.textContent,
    );
    el.innerHTML = '<div class="fr-list">' + body + "</div>";
    el.dataset.value = body;
    for (const x of el.querySelectorAll("details"))
      x.open = opened.includes(x.firstChild.textContent);
  }
  if (page === "manual") paintManual();
  if (page === "calibration") refreshPreflight();
}
async function loadHistory() {
  const t = ++historyTicket;
  try {
    const rows = await get("history");
    if (page !== "history" || t !== historyTicket) return;
    history = rows;
    listHistory();
  } catch {
    if (t === historyTicket)
      sub(
        "runs",
        note("Run history unavailable. Reopen Run history to retry."),
      );
  }
}
function listHistory() {
  const query = ($("#search")?.value || "").toLowerCase();
  const items = (history || []).filter((r) =>
    [r.goal, r.status, r.session_id, obj(r.operator_summary),obj(r.record_summary), ...(r.tags || [])]
      .join(" ")
      .toLowerCase()
      .includes(query),
  );
  sub(
    "runs",
    items.length?'<div class="runs">'+items.map(r=>'<div class="runrow"><button data-run="'+E(r.session_id)+'" aria-pressed="'+(chosen===r.session_id)+'"><b>'+E(r.goal||r.session_id)+'</b><small>'+E([r.updated_s?new Date(r.updated_s*1000).toLocaleString():r.session_id,...(r.tags||[])].join(" · "))+'</small></button><span>'+E(heading(r.status))+'</span><span>'+E(r.attempts??"—")+' tries</span></div>').join("")+'</div>':note(query?"No matching runs.":"No experiments have been recorded."),
  );
}
function route() {
  discardArchive();
  let path=location.hash.slice(1)||"desk";
  const sharedRoutes={"desk-connection":"manual","library/tasks":"library/presets","library/models":"library/profiles","library/refs":"library/references"};
  if(Object.hasOwn(sharedRoutes,path)){path=sharedRoutes[path];window.history.replaceState(null,"","#"+path);}
  if(path==="calibration/board")calPane="board";
  if(path==="calibration/status")calPane="results";
  if(Object.hasOwn(destinations,path)){path=destinations[path];window.history.replaceState(null,"","#"+path);}
  const key=path.split("/")[0];
  const widgets=$("#station-widgets");
  if(widgets) {widgets.hidden=true; document.querySelector(".workspace").append(widgets);}

  page = Object.hasOwn(rooms, key) ? key : "desk";
  const r = rooms[page];
  part = "";
  chosen = "";
  record = null;
  recordTicket++;
  recordBusy = false;
  lastRecord = 0;
  resetFrame();
  $("#shell").classList.remove("show-menu");
  $('[data-cmd="menu"]').setAttribute("aria-expanded", "false");
  if ($("#details").open) $("#details").close();
  let group = "";
  $("#nav").innerHTML = Object.entries(rooms)
    .filter(([k]) => k !== "guide")
    .map(([k, [label, i, g]]) => {
      const h = g === group ? "" : '<div class="nav-group">' + g + "</div>";
      group = g;
      return (
        h +
        '<a class="navitem" title="' +
        E(label) +
        '" ' +
        (k === page ? 'aria-current="page"' : "") +
        ' href="#' +
        k +
        '">' +
        icon(i) +
        label +
        "</a>"
      );
    })
    .join("");
  $("#crumb").textContent = r[0];
  document.title = r[0] + " · Franka Studio";
  $("#main").innerHTML =
    '<div class="pageintro"><div class="eyebrow">Franka FR3 &nbsp; / &nbsp; ' +
    r[2] +
    '</div><h1 title="' +
    E(r[0]) +
    '">' +
    r[0] +
    '</h1><span id="connection" role="status"></span></div><div id="body"></div>';
  if(path==="manual"){
    $("#body").insertAdjacentHTML("beforebegin",'<div class="fr-actions manual-tools">'+
      (operator ? '<div class="desk-account" data-desk-account><button class="action primary" type="button" data-desk-login disabled aria-haspopup="dialog" aria-describedby="desk-login-hint">'+icon("plug")+'<span>Sign in to Desk</span></button><small id="desk-login-hint" data-desk-login-hint>Waiting for the Runtime connection.</small></div>' : '')+
      (embeddedTools ? actionLink("manual/position","Position & measure") : '')+'</div>');
  }
  if(widgets){
    if(path==="manual")$("#body").before(widgets);
    else $("#main").append(widgets);
    if(toolTitle(path) && path.includes("/")) {
      $("#main h1").textContent=toolTitle(path);document.title=toolTitle(path)+" · Franka Studio";
    }
    controls?.mountControls(path);
  }
  if (page === "history" && !(operator && path==="history/records")) {
    $("#body").innerHTML =
      '<div class="toolbar"><label>Find runs<input id="search" type="search" placeholder="Goal, summary, status, ID or tag"></label>' + (embeddedTools ? link("history/records","Manage saved records") : "") + '</div><section class="group"><h2>Run history</h2><div id="runs">Loading…</div></section><section class="logarea" id="log"></section>';
    loadHistory();
  }
  if (operator && path==="history/records") $("#body").innerHTML=link("history","Back to Run history");
  if (page === "calibration") {
    $("#body").insertAdjacentHTML("beforebegin", '<div class="camtools"><h2>Workcell views</h2><label>Channel <select id="cal-band">'+opt("rgb","Color",calBand)+opt("depth","Depth",calBand)+'</select></label></div>'+calibrationViews());
    calibrationFrames();
    let k = ++calKey;
    get("calibration")
      .then((v) => {
        if (k === calKey && page === "calibration") {
          cal = v;
          station();
        }
      })
      .catch(() => {
        if (k === calKey && page === "calibration") {
          cal = null;
          station();
        }
      });
  }
  refresh(true);
  window.scrollTo(0, 0);
}
function refreshPreflight(){
  const issues=reviewBlockers(), btn=$('[data-run-action="start"]');
  for(const id of ["preflight-feedback","start-hint"])if($("#"+id))$("#"+id).textContent=issues.join(" ")||"Ready for the final station check.";
  if(btn)btn.disabled=!operator||!leaseReady()||issues.length>0||btn.dataset.pending==="true";
  const reset=$('[data-idle-reset]');
  if(reset){const reason=resetReason();reset.disabled=!!reason||reset.dataset.pending==="true";reset.title=reason||"Restore the saved arm and gripper pose.";const hint=$("[data-reset-hint]");if(hint)hint.textContent=reason?"Reset · "+reason:""; }
}
function refresh(force = false) {
  refreshPreflight();
  if(operator) {
    const badge=$(".pill.physical"),[label,hint]=ownershipView(deskSample,s,leaseReady());
    badge.textContent=s?.capabilities?.synthetic?"Simulation":label;
    badge.title=s?.capabilities?.synthetic?"Software fixture":hint;
  }
  if (!$("#body")) return;
  $("#connection").textContent = s
    ? s.capabilities?.synthetic
      ? "Software fixture"
      : operator
        ? "Operator console"
        : "Read-only preview"
    : err === "busy"
      ? "Busy · retrying"
      : err === "loading"
        ? "Reading Runtime…"
        : "Runtime unavailable · retrying";
  if (operator && location.hash==="#desk/evidence") sub("body",link("desk","Back to Experiment desk"));
  else if (page === "desk") desk(force);
  else if (page !== "history") station();
}
function clearCurrent(message) {
  deskSample = null;
  resetFrame(message);
  act = null;
  setup = null;
  setupTicket++;
  if (page === "desk") {
    chosen = "";
    record = null;
    lastRecord = 0;
    recordTicket++;
    recordBusy = false;
  }
}
let lastSetup = 0, lastOwner = '';
async function settings(owner) {
  const n = ++setupTicket;
  try {
    const x = await get("setup");
    if (n !== setupTicket || s?.owner !== owner || x.owner !== owner) return;
    setup = x;
    if (!draft.meta) {
      draft.meta = x.active ? "with" : "without";
      draft.lib = x.active || "";
    }
    if (!draft.lib && draft.meta === "with" && x.active) draft.lib = x.active;
    if ($("#params") && !$("#params").contains(document.activeElement))
      sub("params", parameter());
    refresh();
  } catch {
    if (n === setupTicket) {
      setup = null;
      refresh();
    }
  }
}
let deviceCheckAt=0,deviceCheckPending=false;
function readIdleState(x){
  if(!operator||manualPending||loginPending||deskMovePending||x.capabilities.synthetic||x.capabilities.busy||x.hand_busy||x.experiment.busy||
      document.hidden||deviceCheckPending||Date.now()-deviceCheckAt<3500||($("#station-widgets")&&!$("#station-widgets").hidden))return;
  deviceCheckAt=Date.now(); deviceCheckPending=true;
  fetch("/api/hardware/device-reading",{cache:"no-store",signal:AbortSignal.timeout(5000)}).catch(()=>{}).finally(()=>{deviceCheckPending=false;});
}
async function poll() {
  if (document.hidden) return;
  const n = ++stateTicket;
  try {
    const x = await get("status");
    if (n !== stateTicket) return;
    if (lastOwner && lastOwner !== x.owner) {
      draft.meta = draft.model = draft.lib = '';
      if ($('#details').open) $('#details').close();
      if (operator) { location.reload(); return; }
    }
    lastOwner = x.owner;
    if (s?.owner !== x.owner) {
      clearCurrent();
      lastSetup = 0;
    }
    if (!sameScope(s,x)){
      ++deskTicket;deskSample=null;deskIssue="";manualMessage="";
      act=null;
      const d=$("#details");
      if(page==="desk" && d.open && d.dataset.evidenceRun && d.dataset.evidenceRun!==x.experiment?.session_id)d.close();
    }
    s = x;
    if(pendingReturn && (x.owner!==pendingReturn.owner||x.generation!==pendingReturn.generation))pendingReturn=null;
    if(pendingReturn && !x.capabilities.busy){
      const ticket=pendingReturn;
      fetch("/api/hardware/state",{cache:"no-store"}).then(async r=>{
        if(!r.ok||r.headers.get("X-Runtime-Id")!==ticket.owner)return;
        const job=(await r.json()).jobs?.[ticket.id];
        if(ticket===pendingReturn && job && !["accepted","running"].includes(job.status)){
          pendingReturn=null;refreshPreflight();
        }
      }).catch(()=>{});
    }
    err = "";
    const widgets=$("#station-widgets");
    if(widgets && !widgets.hidden && window.consoleDesk && !x.experiment.review_token){
      const sampled=window.consoleDesk.generation?.()===x.generation ? window.consoleDesk.current() : null;
      deskSample=sampled?deskReading(x,window.consoleDesk.sampledAt?.(),sampled):null;
    }else await sampleDesk(x);
    if(n!==stateTicket)return;
    readIdleState(x);
    if (!lastSetup || Date.now() - lastSetup > 45000) {
      lastSetup = Date.now();
      settings(x.owner);
    }
  } catch (e) {
    if (n !== stateTicket) return;
    s = null;
    err = e.message;
    clearCurrent("Runtime status unavailable.");
    lastSetup = 0;
  }
  refresh();
}
async function fast() {
  if (
    activityBusy ||
    document.hidden ||
    !s ||
    !["generating", "reviewing"].includes(s.experiment.status)
  )
    return;
  activityBusy = true;
  try {
    act = await get("activity");
  } catch {
    act = null;
  } finally {
    activityBusy = false;
    paintActivity();
  }
}
// Each visible image owns its pending read and last decoded frame.
const previews = new Map();
function clearPreview(img, message) {
  const view = previews.get(img);
  view?.pending?.abort();
  if (view?.url) URL.revokeObjectURL(view.url);
  previews.delete(img);
  img.hidden = true;
  img.removeAttribute("src");
  const note = img.nextElementSibling;
  note.textContent = message;
  note.hidden = false;
}
function resetFrame(message = "Waiting for a camera frame") {
  const mounted = document.querySelectorAll("#frame, .calibration-views img");
  for (const img of new Set([...previews.keys(), ...mounted]))
    clearPreview(img, message);
}
async function readFrame(id, role, band) {
  const img = document.getElementById(id);
  if (!img || document.hidden || !s) return;
  const view = previews.get(img) || {};
  if (view.pending) return;
  previews.set(img, view);
  const request = new AbortController();
  view.pending = request;
  const timeout=setTimeout(()=>{if(previews.get(img)===view && view.pending===request) clearPreview(img,"Camera timed out. Retrying…");},5000);
  let nextUrl;
  try {
    const r = await fetch("/api/frame?" + new URLSearchParams({camera: role, channel: band}), {
      cache: "no-store", signal: request.signal,
    });
    if (!r.ok) throw Error();
    nextUrl = URL.createObjectURL(await r.blob());
    const decoded = new Image();
    decoded.src = nextUrl;
    await decoded.decode();
    if (request.signal.aborted || !img.isConnected) return;
    img.src = nextUrl;
    img.hidden = false;
    img.nextElementSibling.hidden = true;
    if (view.url) URL.revokeObjectURL(view.url);
    view.url = nextUrl;
    nextUrl = null;
  } catch {
    if (!request.signal.aborted) clearPreview(img, "Camera unavailable. Retrying…");
  } finally {
    clearTimeout(timeout);
    if (nextUrl) URL.revokeObjectURL(nextUrl);
    view.pending = null;
  }
}
function frame() {
  if (page === "desk") readFrame("frame", camera, channel);
  if($("#details").open && $("#mosaic"))for(const role of cameraRoles)readFrame("grid-"+role,role,channel);
}
function calibrationFrames() {
  if (page === "calibration")
    for (const role of cameraRoles) readFrame("frame-" + role, role, calBand);
}
let cameraConfig=null;
get("calibration").then(rows=>{cameraConfig=Array.isArray(rows)?rows:null;cameraInfo();}).catch(()=>{});
function cameraInfo(){
  const el=$("#camMeta");if(el)el.textContent=s?.capabilities?.synthetic?"Software fixture":cameraConfig?.find(x=>x.role===camera)?.serial||"Serial unverified";
}
$("#details").addEventListener("close",()=>{for(const img of previews.keys())if(img.id.startsWith("grid-"))clearPreview(img,"Camera view closed");});
document.addEventListener("error",ev=>{
  if(ev.target.matches?.("img[data-frozen]")){ev.target.hidden=true;ev.target.nextElementSibling.textContent+=" · Frame unavailable. See the evidence ZIP.";}
},true);

function discardArchive(){archiveRead?.abort();archiveRead=null;archiveCache=null;}
async function readLegacyArchive(id,refresh=false){
  if(refresh || archiveCache?.id!==id){
    discardArchive();const controller=archiveRead=new AbortController();
    const {openRunArchive}=await import("./archived-input.mjs");
    const data=await openRunArchive(id,controller.signal);
    if(id!==chosen || controller!==archiveRead)throw Error("Run changed.");
    archiveCache={id,data};
  }
  return archiveCache.data;
}
async function requestBrowser(file){
  const id=chosen; if(!id)return;
  evidenceModal("Archived agent input",note("Reading saved requests…"));
  const seq=dialogSeq,live=()=>chosen===id && seq===dialogSeq && $("#details").open;
  try{
    let value;
    if(operator && record?.view_schema!==2){
      const data=await readLegacyArchive(id,!file);
      if(file)value=await data.request(file);
      else value=data.ids.map(request_id=>({request_id,phase:"Archived request"}));
    }else value=await get((file?"request":"requests")+"?"+new URLSearchParams(file?{id,file}:{id}));
    if(!live())return;
    if(file)evidenceModal("Recorded request",btn("data-requests","← All requests")+line("Phase",heading(value.phase))+line("Program revision",value.program_id||"Not recorded")+line("Messages SHA-256",value.messages_sha256)+pre(value.messages));
    else evidenceModal("Archived agent input",value.length?'<div class="fr-actions">'+value.map(x=>btn('data-request="'+E(x.request_id)+'"',(x.version||"Run")+" · "+heading(x.phase)+" · "+(x.program_id||x.request_id)+" · "+heading(x.status))).join("")+"</div>":note("No model requests have been archived for this run yet."));
  }catch{
    if(live())evidenceModal("Archived agent input",note("This Runtime could not provide the request. Download this run’s evidence ZIP and open its model-requests folder.")+archive(id));
  }
}
document.addEventListener("click", async (ev) => {
  const b = ev.target.closest("button,a");
  if (!b) return;
  const k = b.dataset;
  if("calPane" in k){calPane=k.calPane;window.history.replaceState(null,"",calPane==="board"?"#calibration/board":"#calibration");station();return;}
  if("libraryTab" in k){libraryTab=k.libraryTab;
    const suffix={tasks:"presets",models:"profiles",refs:"references"}[libraryTab];
    if(embeddedTools)location.hash="library/"+suffix;else station();return;}
  if("reuse" in k && record && record.session_id===chosen && !isRun()){
    draft.goal=record.goal||"";draft.criteria=record.criteria||"";location.hash="desk";return;}
  if ("allViews" in k){modal("All camera views",'<div id="mosaic">'+calibrationViews("grid")+'</div>');frame();return;}
  if("playRecording" in k){
    const fig=b.closest("figure"),video=fig.querySelector("video"),msg=fig.querySelector("[role=status]");
    b.disabled=true;msg.textContent="Loading recording…";video.hidden=false;video.src=video.dataset.playUrl;
    try{await video.play();b.hidden=true;msg.textContent="";}catch{b.textContent="Retry playback";msg.textContent="Preview unavailable. Download the original MP4 or reopen this run to retry.";}finally{b.disabled=false;}
    return;
  }
  if ("brief" in k && isRun()){const e=s.experiment;evidenceModal("Full brief",section("Task",note(e.goal))+section("Success criteria",note(e.criteria)));return;}
  if ("controls" in k && isRun()){evidenceModal("Run controls",'<div class="run-dialog-content" id="run-controls" data-session="'+E(s.experiment.session_id)+'">'+runControls(s.experiment)+'</div>');return;}
  if ("scene" in k && isRun()){
    const scene=$("#task-scene");scene.hidden=!scene.hidden;
    if(scene.hidden)scene.replaceChildren();
    else {scene.innerHTML='<h3>Scene controls</h3>'+note("Return to Execution and verify Desk control before resetting or continuing.")+
      '<div class="fr-list">'+manualPage()+'</div><div class="fr-actions">'+actionLink("manual","Ownership & operating mode")+(embeddedTools?actionLink("manual/position","Move robot"):"")+btn("data-scene","Close scene controls")+'</div>';paintManual();}
    return;}
  if ("inspectVersions" in k){if(record){recordSelection(record);selection.tab="versions";drawRecord();}$("#log")?.scrollIntoView({block:"start"});return;}
  if ("recordTab" in k || "version" in k){
    if(!record || record.session_id!==chosen)return;
    if("recordTab" in k)selection.tab=k.recordTab;
    else {selection.version=k.version;selection.revision=null;}
    drawRecord();return;
  }
  if("archivedFrame" in k && record?.initial?.images?.some(x=>x.file===k.archivedFrame)){
    const rid=chosen;evidenceModal("Initial frame",note("Reading frozen image…"));const seq=dialogSeq;
    try{const data=await readLegacyArchive(rid), blob=await data.image(k.archivedFrame);
      if(chosen!==rid||seq!==dialogSeq||!$("#details").open)return;
      const url=URL.createObjectURL(blob);evidenceModal("Initial frame",'<img class="frozen-frame" src="'+E(url)+'" alt="Recorded initial frame">');
      $("#details").addEventListener("close",()=>URL.revokeObjectURL(url),{once:true});
    }catch{if(chosen===rid&&seq===dialogSeq&&$("#details").open)evidenceModal("Initial frame",note("Open the recorded JPG in this run’s evidence ZIP.")+archive(rid));}
    return;}
  if("trace" in k){showTrace(Number(k.trace));return;}
  if("requests" in k||"request" in k){await requestBrowser(k.request);return;}
  if (b.hasAttribute("data-task-open")) return manualHand(8,b);
  if (b.hasAttribute("data-hand-cm")) {
    $("#studio-width").value = k.handCm;
    return manualHand( Number(k.handCm));
  }
  if (operator && k.calibration) {
    const host = $("#maintenance-area");
    try {
      const { openCalibration } = await import("./maintenance.mjs");
      if (host?.isConnected) openCalibration(k.calibration, host);
    } catch {
      if (host?.isConnected) host.textContent = "Calibration tools could not load. The camera previews remain available.";
    }
  }
  if (b.matches('[data-cmd="menu"]'))
    b.setAttribute(
      "aria-expanded",
      String($("#shell").classList.toggle("show-menu")),
    );
  if ("close" in k) $("#details").close();
  if ("deskLogin" in k && operator) showDeskLogin();
  if ("review" in k) review();
  if ("idleReset" in k && !b.disabled) await idleReset(b);
  if ("full" in k)
    try {
      await $(".camera").requestFullscreen();
    } catch {}
  if ("meta" in k) {
    draft.meta = k.meta;
    if (k.meta === "with" && !draft.lib) draft.lib = setup?.active || "";
    sub("params", parameter());refreshPreflight();
  }
  if ("camera" in k) {
    camera = k.camera;cameraInfo();
    document
      .querySelectorAll("[data-camera]")
      .forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    resetFrame();
    frame();
  }
  if ("preset" in k) {
    const t = setup?.tasks?.[+k.preset];
    if (t) {
      Object.assign(draft, {
        goal: t.goal,
        criteria: t.criteria,
        speed: t.speed ?? 0.05,
        reset: t.reset_speed_factor ?? 0.3,
        lib: t.skills || "",
        meta: t.skills ? "with" : "without",
      });
      const saved=new Set(String(t.record||"").split(",").map(x=>x.trim()));
      for(const [field,key] of recordingChoices())draft["record"+field]=saved.has(key);
      location.hash = "desk";
    }
  }
  if ("model" in k) {
    draft.model = k.model;
    if (operator) {
      if (!confirm("Apply this model to the idle station?")) return;
      try {
        await stationRequest(
          "experiment/settings",
          k.model === "codex"
            ? { mode: "codex" }
            : { mode: "api", profile_id: k.model },
          s,
        );
        await settings(s.owner);
      } catch (e) {
        showFailure(e);
        return;
      }
    }
    location.hash = "desk";
  }
  if ("rerun" in k && operator && !b.disabled) {
    const r = record,
      v = r?.versions?.find((v) => v.version === k.rerun);
    if (!v || chosen !== r.session_id) return;
    const record_global = b
      .closest(".fr-actions")
      .querySelector("[data-rerun-record]").checked;
    if (
      !confirm(
        "Collision checking is unavailable. Restore the scene and clear held objects. Return the arm and gripper to the recorded target and execute " +
          v.version +
          " once?",
      )
    )
      return;
    b.disabled = true;
    try {
      await stationRequest(
        "experiment/replay",
        {
          session_id: r.session_id,
          version: v.version,
          confirmed: true,
          expected_attempt: r.attempts,
          expected_replays: (v.replays || []).length,
          record_global,
          ...(depthRecording()?{record_global_depth:!!b.closest(".fr-actions").querySelector("[data-rerun-depth]")?.checked}:{}),
        },
        s,
      );
      await loadRecord(r.session_id);
      await poll();
    } catch (e) {
      showFailure(e);
    }
  }
  if ("runAction" in k && operator && !b.disabled)
    await runAction(k.runAction, b);
  if ("run" in k) {
    discardArchive();chosen = k.run;record=null;listHistory();
    sub("log", note("Reading selected run…"));
    loadRecord(chosen);
  }
  if ("call" in k) {
    const q = new URLSearchParams({
      id: chosen,
      call: k.call,
      program: k.prog,
      version: k.ver,
    });
    const rid = chosen;
    evidenceModal("Tool receipt", note("Loading…"));
    const seq=dialogSeq;
    try {
      const x = await get("receipt?" + q);
      if (chosen === rid && seq===dialogSeq && $("#details").open) evidenceModal("Tool receipt",btn('data-trace="'+Number(k.offset||0)+'"',"← Execution trace")+pre(x));
    } catch {
      if (chosen === rid && seq===dialogSeq && $("#details").open)
        modal(
          "Tool receipt",
          note("Receipt unavailable. See the evidence ZIP."),
        );
    }
  }
});
document.addEventListener("submit", e => {
  if (e.target.id !== "studio-width-form") return;
  e.preventDefault();
  manualHand( $("#studio-width").valueAsNumber);
});
document.addEventListener("input", (e) => {
  const k = e.target.dataset.draft;
  if (k) {draft[k] = e.target.value;refreshPreflight();}
  if (e.target.id === "search") listHistory();
});
document.addEventListener("change", (e) => {
  const t = e.target;
  if(t.id==="revision" && record){const {ps,v}=recordSelection(record);selection.version=v?.version;selection.revision=ps[Number(t.value)]?.program_id;drawRecord();}
  if(t.id==="cal-band"){calBand=t.value;for(const el of document.querySelectorAll("[data-view-channel]"))el.textContent=calBand==="rgb"?"Color":"Depth";resetFrame();calibrationFrames();}
  if (t.dataset.draft) draft[t.dataset.draft] = t.value;
  if (t.dataset.check) draft[t.dataset.check] = t.checked;
  if (t.id === "channel") {
    channel = t.value;
    resetFrame();
    frame();
  }
  if (t.dataset.draft) refreshPreflight();
});
document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    resetFrame();
  } else {
    poll();
    fast();
  }
});
if (operator) {
  window.studioReviewContext=()=>s?.experiment.review_token ? s : null;
  window.studioSendReviewAction=sendReviewAction;
  window.studioControlHeaders=controlHeaders;
  window.studioLeaseReady=leaseReady;
  window.studioManualBusy=()=>manualPending || loginPending || deskMovePending;
  window.studioOpenTool=id=>{if(Object.hasOwn(destinations,id))location.hash=destinations[id];};
  $(".pill.physical").textContent = "Operator";
}
window.addEventListener("hashchange", route);
route();
(async function loop() {
  await poll();
  setTimeout(loop, 4000);
})();
setInterval(fast, 750);
setInterval(frame, 1700);
setInterval(calibrationFrames, 400);
function showFailure(e) {
  const code = String(e?.message || e);
  const [heading, guidance, where]=actionIssue(e);
  modal(heading,note(guidance)+line("Runtime detail",code)+link(where,toolTitle(where)||rooms[where]?.[0]||"Inspect details"));
}
async function idleReset(b){
  const snapshot=s, ref=snapshot?.experiment?.initial_position_config?.reference, speed=resetFactor();
  if(resetReason()||!ref)return;
  b.dataset.pending="true";b.disabled=true;deskMovePending=true;paintManual();
  try{
    const fresh=await get("status");
    if(!sameScope(fresh,snapshot)||fresh.experiment.initial_position_config?.reference?.sha256!==ref.sha256)throw Error("station_or_target_changed");
    if(fresh.capabilities.busy||fresh.experiment.busy)throw Error("Station busy.");
    let desk=null;
    if(!fresh.capabilities.synthetic && !fresh.capabilities.paused && !fresh.capabilities.faulted){
      const reading=await readDesk(fresh);
      if(!reading.ok)throw Error(reading.error||"Desk state unverified in Manual control.");
      desk=reading.state;
    }
    if(!b.isConnected)return;
    const reason=resetSafetyReason(fresh,desk);
    if(reason){
      const target=reason.includes("Safety & recovery")?"safety":"manual";
      modal("Reset unavailable",note(reason)+link(target,rooms[target][0]));
      return;
    }
    if(!confirm("Return the arm and gripper to the saved station pose at reset factor "+speed+"? "+describeTarget(ref)+". Collision checking is unavailable. Clear the workcell. This does not start or continue an experiment."))return;
    const id=crypto.randomUUID();
    pendingReturn={id,owner:fresh.owner,generation:fresh.generation};
    const job=await stationRequest("experiment/idle-reset",{request_id:id,confirmed:true,target_sha256:ref.sha256,reset_speed_factor:speed},fresh);
    const result=await handReceipt(job,id,fresh.owner);
    pendingReturn=null;
    if(result.status!=="completed"||!result.result?.ok)throw Error(result.error||result.result?.error?.message||"Return unverified. Inspect Safety & recovery.");
    modal("Reset complete",note("The Runtime verified the saved joint positions and gripper opening. No experiment was started."));
  }catch(e){
    if(e.httpStatus>=400&&e.httpStatus<500)pendingReturn=null;
    if(pendingReturn)showFailure(Error("Reset outcome unconfirmed. Inspect the workcell and the job in Advanced tools before issuing another return."));
    else showFailure(e);
  }finally{deskMovePending=false;delete b.dataset.pending;await poll();}
}
function sendReviewAction(action,id,fresh,args){
  return stationRequest("experiment/review-action",{session_id:fresh.experiment.session_id,
    review_token:fresh.experiment.review_token,action,arguments:args,request_id:id,confirmed:true},fresh);
}
async function runAction(k, b) {
  const locksHand=["start","return","confirm-reset","retry-initialization"].includes(k);
  if(locksHand && (manualPending || deskMovePending))return;
  const snapshot = s, binding=startBinding(s);
  if (!snapshot) return;
  const e = snapshot.experiment,
    id = e.session_id;
  const noteText =
    k === "note"
      ? prompt("Record the intervention. This does not authorize motion.")
      : k === "confirm-reset"
        ? prompt(
            "Describe the restored scene. Confirming authorizes an arm and gripper return.",
          )
        : null;
  if ((k === "note" || k === "confirm-reset") && noteText === null) return;
  if (
    !["note", "pause"].includes(k) &&
    !confirm(
      k === "start"
        ? "Start this experiment? The arm and gripper may move. Collision checking is unavailable. "+describeTarget(startTarget(snapshot))
        : k==="return" ? "Return the arm and gripper to this experiment’s saved pose? Collision checking is unavailable. This does not continue the experiment." : "Confirm " + title(k) + " for the displayed run?",
    )
  )
    return;
  b.disabled = true;b.dataset.pending="true";
  if(locksHand){deskMovePending=true;paintManual();}
  try {
    if(k==="end"){
      const current=Math.abs(Date.now()/1000-snapshot.sampled)<10 ? snapshot : await get("status");
      if(!sameScope(snapshot,current) || current.experiment.active_replay_id!==e.active_replay_id ||
          current.experiment.active_replay_version!==e.active_replay_version) throw Error("experiment_session_changed");
      await endDisplayedExperiment(current);
      if ($("#details").open) $("#details").close();
      await poll();
      return;
    }
    let fresh = await get("status");
    if (
      fresh.owner !== snapshot.owner ||
      fresh.experiment.session_id !== id ||
      fresh.experiment.attempts !== e.attempts ||
      fresh.experiment.status !== e.status
    )
      throw Error("experiment_session_changed");
    let data = { session_id: id };
    if (k === "start") {
      if (
        !draft.goal.trim() ||
        !draft.criteria.trim() ||
        !draft.meta ||
        (draft.meta === "with" && !draft.lib) ||
        (draft.model && draft.model !== currentModel())
      )
        throw Error("review_setup_required");
      data = {
        goal: draft.goal.trim(),
        criteria: draft.criteria.trim(),
        reference_library: draft.meta === "with" ? draft.lib : "",
        confirmed: true,
        speed_factor: Number(draft.speed),
        reset_speed_factor: Number(draft.reset),
        ...(fresh.experiment.bound_start_supported?{expected_target_sha256:startTarget(fresh)?.sha256||""}:{}),
        record_cameras: recordingChoices().filter(([field])=>draft["record"+field]).map(([,key])=>key),
      };
    } else if(k==="return") data.confirmed=true;
    else if (k === "confirm-reset")
      Object.assign(data, {
        note: noteText,
        confirmed: true,
        expected_attempt: e.attempts,
        return_authorized: true,
      });
    else if (k === "retry-initialization")
      Object.assign(data, {
        expected_retries: e.initialization_retry_count || 0,
        confirmed: true,
      });
    else if (k === "retry-review" || k === "retry-model") {
      data.expected_attempt = e.attempts;
      if (k === "retry-model") data.request_id = e.model_failure?.request_id;
    } else if (k === "note") data.note = noteText;
    if (k === "start") {
      if (binding!==startBinding(fresh) || !sameScope(fresh,s))throw Error("setup_changed_review_again");
      if (!fresh.capabilities.synthetic && !await sampleDesk(fresh,true))throw Error(deskIssue || "Desk state unverified in Manual control.");
      fresh=await get("status");
      if(!sameScope(fresh,snapshot) || binding!==startBinding(fresh) || fresh.experiment.status!==e.status)throw Error("setup_changed_review_again");
      const blockers=reviewBlockers(true,fresh);
      if(blockers.length)throw Error(blockers.join(" "));
    }
    if(k==="return" && e.review_token){
      if(!sameScope(fresh,snapshot) || fresh.experiment.review_token!==e.review_token)throw Error("experiment_session_changed");
      const requestId=crypto.randomUUID();
      const job=await sendReviewAction("reset",requestId,fresh);
      const done=await handReceipt(job,requestId,fresh.owner);
      if(done.status!=="completed" || !done.result?.ok)throw Error(done.error||done.result?.error?.message||"Return unverified.");
      modal("Reset complete",note("The Runtime verified the arm and gripper return. No next attempt was started."));
      await poll();
      return;
    }
    await stationRequest("experiment/" + k, data, fresh);
    if ($("#details").open) $("#details").close();
    await poll();
  } catch (error) {
    showFailure(error);
  } finally {
    if(locksHand){deskMovePending=false;refresh();paintManual();}
    if (b.isConnected) {delete b.dataset.pending;b.disabled=false;refreshPreflight();}
  }
}

$("#details").addEventListener("close", () => $("#desk-sign-in")?.reset());
document.addEventListener("submit",async e=>{
  if(e.target.id!=="desk-sign-in")return;
  e.preventDefault();
  const form=e.target, btn=form.querySelector("button"), output=form.querySelector("[role=status]");
  if (loginPending) return;
  if (!operator || s?.capabilities?.synthetic!==false || manualPending || deskMovePending || window.consoleDesk?.changing?.() || (s.hand_busy ?? s.experiment?.busy)) {
    output.textContent="Wait for the Runtime and any active station operation, then select Sign in again.";return;
  }
  const start = s; let credentials;
  const active = () => form.isConnected && $("#details").open;
  const current = async () => {
    const snapshot = await get("status");
    if (snapshot.owner !== start.owner || snapshot.generation !== start.generation ||
        snapshot.experiment.session_id !== start.experiment.session_id) throw Error("current_session_required");
    return snapshot;
  };
  const verifySignIn = async () => {
    const snapshot = await current();
    const started=Date.now();
    const result = await readDesk(snapshot);
    if(!sameScope(snapshot,s))throw Error("current_session_required");
    if (!result.ok || !result.state?.operating_mode) {
      deskSample = null;
      deskIssue = result.error || "desk_connection_or_status_failed";
      throw Error(deskLoginHint(deskIssue) || "Desk status could not be verified.");
    }
    deskIssue = "";
    deskSample = deskReading(start,started,result.state);
    return result.state;
  };
  loginPending = true;
  btn.disabled = true;
  try {
    if (!leaseReady()) {
      output.textContent=controlPageHint();
      if (!await reconnectControlPage()) {
        if(active()) output.textContent=controlPageHint()+" No credentials sent. Select Sign in to retry.";
        return;
      }
    }
    const snapshot=await current();
    if(!active())return;
    credentials=Object.fromEntries(new FormData(form));
    form.elements.password.value="";
    output.textContent="Signing in to Desk…";
    await stationRequest("desk-credentials",credentials,snapshot);
    delete credentials.password;
    const checked = await verifySignIn();
    if(active())modal("Signed in to Desk",note("Current mode: "+checked.operating_mode+". "+
      (checked.has_control===true ? "Desk confirms Studio holds control." : "To request control, close this dialog and choose Acquire control.")));
  } catch(error) {
    if (active()) output.textContent = error.message+" "+actionIssue(error)[1];
  } finally {
    if(credentials)delete credentials.password;
    btn.disabled = false;
    loginPending = false;
    refresh();
  }
});
