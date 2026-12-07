import { operator, stationRequest, openLease, leaseReady } from "./native.mjs";
import { activity, diagnosis } from "./adapt.mjs";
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
  desk: ["Experiment desk", "flask-conical", "Workspace", "实验台"],
  manual: ["Manual control", "sliders-horizontal", "Workspace", "手动控制"],
  history: ["Run history", "history", "Workspace", "实验历史"],
  hardware: ["Hardware", "cable", "Station", "硬件连接"],
  calibration: ["Calibration", "calibration-board", "Station", "相机标定"],
  safety: ["Safety & recovery", "shield", "Station", "安全与恢复"],
  library: ["Tasks & models", "layers", "Workbench", "任务与模型"],
  tools: ["Advanced tools", "wrench", "Workbench", "高级工具"],
  guide: ["Operator guide", "book-open", "Help", "操作指南"],
};
const icon = (k) =>
    '<svg class="ic" aria-hidden="true"><use href="/assets/icons.svg#' +
    k +
    '"></use></svg>',
  link = (p, l) => '<a class="fr-link" href="#' + p + '">' + E(l) + " →</a>",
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
  native = (hash, label) =>
    '<a class="fr-native" target="_blank" rel="noopener noreferrer" href="' +
    (operator ? "/hardware?lang=en#" : "http://127.0.0.1:8771/hardware?lang=en#") +
    hash +
    '">' +
    E(label) +
    " ↗</a>",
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
  frameGen = 0,
  frameBusy = false,
  frameUrl = "",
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
let deskSample = null;
function gateDesk() {
  if (!operator || s?.capabilities.synthetic) return "";
  if (
    !deskSample ||
    deskSample.owner !== s?.owner ||
    Date.now() - deskSample.at >= 10000
  )
    return "Desk state unverified. Inspect Safety & recovery.";
  const d = deskSample.data;
  return (
    {
      desk_execution_required: "Switch to Execution in Safety & recovery.",
      desk_brakes_locked: "Inspect the joint brakes in Safety & recovery.",
      desk_fci_inactive: "Enable FCI in Safety & recovery.",
      desk_recovery_pending: "Resolve the reported recovery in Desk.",
    }[d.start_blocker] ||
    (d.start_blocker ? "Inspect the Desk recovery prompt." : "")
  );
}
async function sampleDesk(x) {
  if (
    !operator ||
    x?.capabilities.synthetic ||
    !leaseReady() ||
    x.experiment.busy
  )
    return;
  try {
    const v = await stationRequest("desk-operation", { action: "status" }, x);
    deskSample =
      v.ok && v.state && s?.owner === x.owner
        ? { owner: x.owner, at: Date.now(), data: v.state }
        : null;
  } catch {
    deskSample = null;
  }
}
const currentModel = () =>
  setup?.mode === "api" ? setup.profile : setup?.mode;
const modelOptions = () => [
  ...(setup?.codex_model ? [["codex", setup.codex_model]] : []),
  ...Object.entries(setup?.profiles || {}).map(([k, v]) => [
    k,
    v.name + " · " + v.model,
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
  '</div></fieldset><label title="FR3 experiment speed factor">Recommended experiment speed <span class="speed-unit">FR3 factor · (0, 1]</span><input data-draft="speed" type="number" step="any" max="1" value="' +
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
  '<section class="camera"><div class="camtools"><h2>Workcell view</h2><label>Channel <select id="channel">' +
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
  "</div><small>FR3 · RGB-D</small></div></section>";
function form() {
  return (
    '<div class="workform"><div class="kicker">Experiment preparation</div><h2>New experiment</h2><label title="Task goal">Task goal<textarea data-draft="goal" rows="2" placeholder="What should the robot do?">' +
    E(draft.goal) +
    '</textarea></label><label title="Success criteria">Success criteria<textarea data-draft="criteria" rows="2" placeholder="What should the final scene look like?">' +
    E(draft.criteria) +
    '</textarea></label><div id="params">' +
    parameter() +
    '</div><div class="prepstrip" id="preflight"></div><div class="draft-actions"><button class="action" data-review data-action="review">Review setup →</button>' +
    link("library", "Load a saved task") +
    link("manual", "Correct the scene") +
    "</div><small>" +
    (operator
      ? "Draft stays in this tab until you start."
      : "Draft stays in this tab. Starting a run is locked in preview.") +
    "</small></div>"
  );
}
const command = (k, l, ok = true) =>
  '<button class="action" data-run-action="' +
  k +
  '" ' +
  (operator && leaseReady() && ok ? "" : "disabled") +
  ">" +
  E(l) +
  "</button>";
function review() {
  reviewed = {owner:s?.owner, run:s?.experiment.session_id, pose:s?.experiment.initial_position_config?.reference?.sha256, model:currentModel()};
  const num = (x) => Number.isFinite(+x) && +x > 0 && +x <= 1,
    missing = [
      gateDesk(),
      !draft.goal.trim() && "Enter a task goal.",
      !draft.criteria.trim() && "Enter success criteria.",
      !num(draft.speed) && "Experiment speed must be above 0 and at most 1.",
      !num(draft.reset) && "Reset speed must be above 0 and at most 1.",
      !draft.meta && "Choose a Meta condition.",
      draft.meta === "with" && !draft.lib && "Select a named library.",
      !s && "Runtime status is unavailable.",
      s?.experiment?.initial_position_config?.required &&
        !s.experiment.initial_position_config.configured &&
        "Starting pose is unverified.",
      s?.capabilities?.busy && "Station busy. Wait for the current receipt.",
      s?.experiment?.busy && "An experiment operation is in progress.",
    ].filter(Boolean);
  return modal(
    "Review experiment setup",
    '<div class="fr-list">' +
      note(
        "Start can return the arm and gripper to the recorded target before capturing the initial scene.",
      ) +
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
        ["Global", "Wrist"]
          .map(
            (x) =>
              '<label><input type="checkbox" data-check="record' +
              x +
              '" ' +
              (draft["record" + x] ? "checked" : "") +
              "> " +
              x +
              "</label>",
          )
          .join(" "),
      ) +
      line(
        "Preflight",
        missing.join(" ") ||
          (draft.model && draft.model !== currentModel()
            ? "Apply the model selection in Tasks & models before starting."
            : "Draft complete. Live safety and Desk checks are still required."),
      ) +
      '<div class="fr-actions">' +
      command(
        "start",
        "Start experiment",
        !missing.length &&
          (!draft.model || draft.model === currentModel()) &&
          !isRun(),
      ) +
      link("hardware", "Inspect hardware") +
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
            ? "Disabled in Runtime"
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
  if (force || part !== key) {
    part = key;
    $("#body").innerHTML =
      '<div id="rail"></div><div class="deskline ' +
      (isRun() ? "running-desk" : "") +
      '">' +
      cam() +
      '<section class="taskarea" id="task">' +
      (isRun() ? "" : form()) +
      '</section></div><section class="logarea"><div class="sectionhead"><h2>Experiment record</h2></div><div id="log"></div></section>';
    resetFrame();
  }
  sub("rail", rail());
  const e = s?.experiment || {};
  if (isRun())
    sub(
      "task",
      '<div class="workform"><div class="kicker">Current experiment</div><h2>' +
        E(e.goal?.length > 160 ? e.goal.slice(0, 157) + "…" : e.goal) +
        "</h2>" +
        ((e.goal || "").length > 160 || (e.criteria || "").length > 220
          ? fold(
              "Full task and success criteria",
              note(e.goal) + note(e.criteria || ""),
            )
          : note(e.criteria || "")) +
        line("Phase", title(e.status)) +
        line("Counted versions", e.attempts) +
        line("Next step", title(e.reason || e.status)) +
        '<div id="activity" role="status"></div>' +
        (e.error_category || e.status === "waiting_operator"
          ? note(diagnosis(s, err)[1]) +
            link(diagnosis(s, err)[2], rooms[diagnosis(s, err)[2]][0])
          : "") +
        stageActions(e) +
        "</div>",
    );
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
    return;
  }
  if (!chosen || chosen !== e.session_id) {
    record = null;
    chosen = e.session_id || "";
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
function stageActions(e) {
  const n = e.status;
  let a = [];
  if (["waiting_reset", "paused", "interrupted"].includes(n))
    a = ["Authorize reset and continue"];
  else if (n === "waiting_operator")
    a = ["Record intervention", "Confirm scene and continue"];
  else if (e.initialization_retry_available) a = ["Retry initial capture"];
  else if (e.model_retry_supported || e.review_retry_supported)
    a = [e.review_retry_supported ? "Retry review" : "Retry model request"];
  else if (n === "error")
    a = ["Record intervention", "Confirm scene and continue"];
  else if (e.busy) a = ["Pause dispatch"];
  return (
    (n === "paused"
      ? note(
          "Inspect the scene before authorizing a reset. Opening the desk never resumes motion.",
        )
      : "") +
    '<div class="fr-actions">' +
    a
      .map((label) =>
        command(
          {
            "Authorize reset and continue": "confirm-reset",
            "Confirm scene and continue": "confirm-reset",
            "Record intervention": "note",
            "Retry initial capture": "retry-initialization",
            "Retry model request": "retry-model",
            "Retry review": "retry-review",
            "Pause dispatch": "pause",
          }[label],
          label,
          label === "Pause dispatch" || !e.busy,
        ),
      )
      .join("") +
    command("end", "End experiment", !e.busy) +
    "</div>" +
    link("safety", "Inspect blocker")
  );
}
function paintActivity() {
  const el = $("#activity");
  if (!el) return;
  const v = activity(s, act);
  el.className = "fr-watch";
  el.dataset.warn = String(v?.[1] || false);
  el.textContent = v?.[0] || "";
}
function renderRecord(r) {
  if (!r) return note("Record unavailable.");
  const m = r.reference_material;
  const refs = m
    ? m.status === "present"
      ? "With Meta · " + (m.names || []).join(", ")
      : m.status === "absent"
        ? "Without Meta"
        : "Unknown"
    : "Not recorded";
  return (
    '<div class="fr-list">' +
    line("Run", r.session_id) +
    line("Result", title(r.outcome || r.status)) +
    line(
      "Independent physical success",
      r.physical_task_success === true ? "Verified" : "Not verified",
    ) +
    line("Meta guidance", refs) +
    (m?.sha256
      ? line("Reference SHA-256", m.sha256)
      : m?.status === "present"
        ? note(
            "This older record has no frozen reference digest. See its recorded model inputs in the export.",
          )
        : "") +
    (r.reason ? line("Recorded reason", r.reason) : "") +
    fold(
      "Run details and review",
      pre({
        goal: r.goal,
        criteria: r.criteria,
        model: r.model,
        completion: r.completion_report,
        summary: r.operator_summary,
        interventions: r.interventions,
        steps: r.steps,
      }),
    ) +
    (r.versions || [])
      .map((v) =>
        fold(
          v.version + " · " + title(v.outcome || v.status),
          line("Reason", v.reason) +
            line("Review", obj(v.post)) +
            (v.failure ? pre(v.failure) : "") +
            (v.programs || [])
              .map((p) =>
                fold(
                  (p.program_id || "Revision") +
                    " · " +
                    title(p.outcome || p.status),
                  line("Source SHA-256", p.source_sha256) +
                    line("Reason", p.reason) +
                    (p.error ? pre(p.error) : "") +
                    (p.rejected?.length
                      ? fold("Machine checks", pre(p.rejected))
                      : "") +
                    fold(
                      "Source code",
                      pre(
                        (p.source || "No source recorded")
                          .split("\n")
                          .map((l, i) => String(i + 1).padStart(3) + "  " + l)
                          .join("\n"),
                      ),
                    ) +
                    fold(
                      "Execution trace · " + p.calls.length + " calls",
                      p.calls.length
                        ? p.calls
                            .map(
                              (c) =>
                                '<button class="receipt" data-call="' +
                                E(c.id) +
                                '" data-prog="' +
                                E(p.program_id) +
                                '" data-ver="' +
                                E(v.version) +
                                '"><b>L' +
                                E(c.line ?? "—") +
                                "</b> " +
                                E(c.tool) +
                                " · " +
                                (c.ok === true
                                  ? "OK"
                                  : c.ok === false
                                    ? "Failed"
                                    : "Unknown") +
                                " →</button>",
                            )
                            .join("")
                        : note("No calls recorded."),
                    ) +
                    fold(
                      "PRE-A / PRE-B / POST",
                      pre({ pre_a: p.pre_a, pre_b: p.pre_b, post: p.post }),
                    ),
                ),
              )
              .join("") +
            Object.entries(v.videos || {})
              .map(([k, x]) =>
                x.written && x.file
                  ? '<video controls preload="none" aria-label="' +
                    E(k) +
                    ' recording" src="/api/video?' +
                    new URLSearchParams({ id: r.session_id, file: x.file }) +
                    '"></video>'
                  : "",
              )
              .join("") +
            '<div class="fr-actions"><label><input type="checkbox" data-rerun-record ' +
            (operator ? "" : "disabled") +
            '> Record rerun</label><button class="action" data-rerun="' +
            E(v.version) +
            '" ' +
            (operator &&
            leaseReady() &&
            v.status === "finished" &&
            !s?.experiment?.busy &&
            (!isRun() || s.experiment.session_id === r.session_id)
              ? ""
              : "disabled") +
            ">Reset &amp; rerun</button></div>",
        ),
      )
      .join("") +
    (page === "history"
      ? native("history-panel", "Manage saved records")
      : "") +
    '<a class="fr-link" download href="/api/export?id=' +
    encodeURIComponent(r.session_id) +
    '">Export evidence ZIP ↓</a></div>'
  );
}
async function loadRecord(id) {
  const token = ++recordTicket;
  recordBusy = true;
  lastRecord = Date.now();
  try {
    const r = await get("record?id=" + encodeURIComponent(id));
    if (token !== recordTicket || id !== chosen) return;
    record = r;
    const key = JSON.stringify(r);
    const el = $("#log");
    if (el && el._content !== key) {
      const open = [...el.querySelectorAll("details[open]")].map(
        (d) => d.querySelector("summary").textContent,
      );
      el.innerHTML = renderRecord(r);
      el._content = key;
      for (const d of el.querySelectorAll("details"))
        d.open = open.includes(d.querySelector("summary").textContent);
    }
  } catch {
    if (token === recordTicket) {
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
          '<a class="fr-native" href="http://127.0.0.1:8770/" target="_blank" rel="noopener noreferrer">Open authorized station connection ↗</a>',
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
          line("FCI", deskSample?.data.fci) +
          line("Joint brakes", deskSample?.data.brake_state) +
          line("Physical emergency stop", "Confirm on site"),
      ) +
      guidance.map(([k, v]) => fold(k, note(v))).join("") +
      native("recovery-panel", "Open authorized Desk and recovery controls");
  if (page === "manual")
    body =
      section(
        "Manual positioning",
        note(
          "Programming mode uses local hand guiding. Switching control or moving the arm is a deliberate operator action. In Execution, gripper positioning is independent of arm-program recovery when the hand and native interlocks permit it.",
        ) +
          line("Availability", d[0]) +
          note(d[1]) +
          note(
            "Gripper opening is measured in cm (0–8). Support held objects and keep fingers clear.",
          ) +
          native("gripper-control", "Adjust gripper opening") +
          native("observe-panel", "Open positioning tools"),
      ) +
      section(
        "Return to experiment",
        note(
          "Returning ownership does not authorize a reset or resume a run.",
        ) + link("desk", "Experiment desk"),
      );
  if (page === "calibration")
    body =
      section(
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
        : note("Calibration evidence unavailable.")) +
      section(
        "Capture and deployment",
        note(
          "Use the installed hand–eye calibration workbench for capture, solving and independent validation. Accepting or deploying a new baseline is a separate maintenance operation. This preview cannot capture or deploy a calibration.",
        ) +
          '<a class="fr-native" href="http://127.0.0.1:8767/" target="_blank" rel="noopener noreferrer">Wrist calibration workbench ↗</a> · <a class="fr-native" href="http://127.0.0.1:8765/" target="_blank" rel="noopener noreferrer">Global calibration workbench ↗</a>' +
          note(
            "Open these maintenance tools only when the correct local workbench is running and camera ownership is coordinated.",
          ),
      );
  if (page === "library")
    body =
      section(
        "Saved tasks",
        (setup?.tasks || [])
          .map(
            (t, i) =>
              '<button class="fr-action" data-preset="' +
              i +
              '">' +
              E(t.name || t.goal) +
              " →</button>",
          )
          .join("") ||
          note(setup ? "No saved tasks." : "Task list unavailable."),
      ) +
      section(
        "Models",
        line("Station selection", mode()) +
          modelOptions()
            .map(
              ([k, l]) =>
                '<button class="fr-action" data-model="' +
                E(k) +
                '">Use ' +
                E(l) +
                " in draft →</button>",
            )
            .join("") +
          note(
            operator
              ? "Applying a model updates the idle station after confirmation."
              : "Preview selections only affect this draft. Credentials and active station settings stay unchanged.",
          ) +
          native("exp-settings", "Manage model profiles"),
      ) +
      section(
        "Meta reference libraries",
        (setup?.libraries || [])
          .map((x) => line(x.name, x.file_count + " files"))
          .join("") ||
          note("No library available.") + link("desk", "Prepare experiment"),
      );
  if (page === "tools")
    body = section(
      "Specialized tools",
      note(
        "These links open specialized controls on the authorized Franka station. Opening a tool does not run an experiment.",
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
            .slice(0, 8)
            .map(([k, r]) => "<div>" + link(k, r[0]) + "</div>")
            .join(""),
      ) +
      section(
        "Safety",
        note(
          "Use local guidance in Programming. Check the emergency stop on site. Releasing ownership, unlocking brakes, recovering a fault, resetting and continuing are distinct decisions.",
        ),
      );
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
    [r.goal, r.session_id, ...(r.tags || [])]
      .join(" ")
      .toLowerCase()
      .includes(query),
  );
  sub(
    "runs",
    items
      .map(
        (r) =>
          '<button data-run="' +
          E(r.session_id) +
          '"><b>' +
          E(r.goal || r.session_id) +
          "</b><small>" +
          E(title(r.status)) +
          " · " +
          E(r.attempts) +
          " tries · " +
          E(r.session_id) +
          "</small></button>",
      )
      .join("") || note("No matching runs."),
  );
}
function route() {
  const key = location.hash.slice(1).split("/")[0] || "desk";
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
    .map(([k, [label, i, g, zh]]) => {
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
  if (page === "history") {
    $("#body").innerHTML =
      '<div class="fr-list"><label>Find a run <input id="search" type="search" placeholder="Task, tag or run ID"></label><div class="fr-history" id="runs">Loading…</div><div id="log"></div></div>';
    loadHistory();
  }
  if (page === "calibration") {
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
function refresh(force = false) {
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
  if (page === "desk") desk(force);
  else if (page !== "history") station();
}
function clearCurrent() {
  deskSample = null;
  resetFrame();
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
let lastSetup = 0, lastOwner = '', reviewed = null;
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
async function poll() {
  if (document.hidden) return;
  const n = ++stateTicket;
  try {
    const x = await get("status");
    if (n !== stateTicket) return;
    if (lastOwner && lastOwner !== x.owner) {
      draft.meta = draft.model = draft.lib = '';
      reviewed = null;
      if ($('#details').open) $('#details').close();
      if (operator) { location.reload(); return; }
    }
    lastOwner = x.owner;
    if (s?.owner !== x.owner) {
      clearCurrent();
      lastSetup = 0;
    }
    if (s?.experiment?.session_id !== x.experiment?.session_id) act = null;
    s = x;
    err = "";
    await sampleDesk(x);
    if (!lastSetup || Date.now() - lastSetup > 45000) {
      lastSetup = Date.now();
      settings(x.owner);
    }
  } catch (e) {
    if (n !== stateTicket) return;
    s = null;
    err = e.message;
    clearCurrent();
    lastSetup = 0;
    dropFrame("Runtime status unavailable.");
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
function dropFrame(msg) {
  if (frameUrl) URL.revokeObjectURL(frameUrl);
  frameUrl = "";
  const im = $("#frame");
  if (im) {
    im.hidden = true;
    im.removeAttribute("src");
    $("#frame-note").textContent = msg;
    $("#frame-note").hidden = false;
  }
}
function resetFrame() {
  frameGen++;
  dropFrame("Waiting for a camera frame");
}
async function frame() {
  if (frameBusy || document.hidden || page !== "desk" || !s || !$("#frame"))
    return;
  frameBusy = true;
  const n = frameGen;
  try {
    const r = await fetch(
      "/api/frame?" + new URLSearchParams({ camera, channel }),
    );
    if (!r.ok) throw Error();
    const u = URL.createObjectURL(await r.blob());
    const im = new Image();
    im.src = u;
    try {
      await im.decode();
    } catch (e) {
      URL.revokeObjectURL(u);
      throw e;
    }
    if (n !== frameGen || !s || !$("#frame")) {
      URL.revokeObjectURL(u);
      return;
    }
    if (frameUrl) URL.revokeObjectURL(frameUrl);
    frameUrl = u;
    $("#frame").src = u;
    $("#frame").hidden = false;
    $("#frame-note").hidden = true;
  } catch {
    if (n === frameGen) dropFrame("Camera unavailable. Inspect Hardware.");
  } finally {
    frameBusy = false;
  }
}
document.addEventListener("click", async (ev) => {
  const b = ev.target.closest("button,a");
  if (!b) return;
  const k = b.dataset;
  if (b.matches('[data-cmd="menu"]'))
    b.setAttribute(
      "aria-expanded",
      String($("#shell").classList.toggle("show-menu")),
    );
  if ("close" in k) $("#details").close();
  if ("review" in k) review();
  if ("full" in k)
    try {
      await $(".camera").requestFullscreen();
    } catch {}
  if ("meta" in k) {
    draft.meta = k.meta;
    if (k.meta === "with" && !draft.lib) draft.lib = setup?.active || "";
    sub("params", parameter());
  }
  if ("camera" in k) {
    camera = k.camera;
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
        "Restore the scene and clear held objects. Return the arm and gripper to the recorded target and execute " +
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
    chosen = k.run;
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
    modal("Tool receipt", note("Loading…"));
    try {
      const x = await get("receipt?" + q);
      if (chosen === rid && $("#details").open) modal("Tool receipt", pre(x));
    } catch {
      if (chosen === rid && $("#details").open)
        modal(
          "Tool receipt",
          note("Receipt unavailable. See the evidence ZIP."),
        );
    }
  }
});
document.addEventListener("input", (e) => {
  const k = e.target.dataset.draft;
  if (k) draft[k] = e.target.value;
  if (e.target.id === "search") listHistory();
});
document.addEventListener("change", (e) => {
  const t = e.target;
  if (t.dataset.draft) draft[t.dataset.draft] = t.value;
  if (t.dataset.check) draft[t.dataset.check] = t.checked;
  if (t.id === "channel") {
    channel = t.value;
    resetFrame();
    frame();
  }
  if (t.dataset.draft === "reset") review();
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
  $(".pill.physical").textContent = "Operator";
  openLease().catch(showFailure);
}
window.addEventListener("hashchange", route);
route();
(async function loop() {
  await poll();
  setTimeout(loop, 4000);
})();
setInterval(fast, 750);
setInterval(frame, 1700);
function showFailure(e) {
  const code = String(e?.message || e);
  let where = "safety",
    action =
      "Inspect the fresh station state and last receipt before trying again.";
  if (/model|profile|reference|skill/.test(code)) {
    where = "library";
    action = "Check the selected model, environment and reference library.";
  } else if (/busy/.test(code)) {
    action =
      "Another operation is in progress. Wait for its receipt; the request was not repeated.";
  } else if (/session|position|unavailable|fetch|network/i.test(code)) {
    where = "hardware";
    action =
      "Verify the current Runtime connection and starting pose. Reopen the desk if the session changed.";
  }
  modal(
    /busy/.test(code) ? "Station busy" : "Action needs attention",
    note(action) + line("Runtime detail", code) + link(where, rooms[where][0]),
  );
}
async function runAction(k, b) {
  const snapshot = s;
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
        ? "Start the experiment? The arm and hand can move to the recorded starting pose."
        : "Confirm " + title(k) + " for the displayed run?",
    )
  )
    return;
  b.disabled = true;
  try {
    const fresh = await get("status");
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
        record_cameras: ["Global", "Wrist"]
          .filter((x) => draft["record" + x])
          .map((x) => x.toLowerCase()),
      };
    } else if (k === "confirm-reset")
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
      if (!reviewed || reviewed.owner!==fresh.owner || reviewed.run!==fresh.experiment.session_id ||
          reviewed.pose!==fresh.experiment.initial_position_config?.reference?.sha256 || reviewed.model!==currentModel())
        throw Error('setup_changed_review_again');
      await sampleDesk(fresh);
      if (gateDesk()) throw Error(gateDesk());
    }
    await stationRequest("experiment/" + k, data, fresh);
    if ($("#details").open) $("#details").close();
    await poll();
  } catch (error) {
    showFailure(error);
  } finally {
    if (b.isConnected) b.disabled = false;
  }
}
