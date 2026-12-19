// Only the installed Runtime serves an operator-marked document. The preview server
// rejects all mutation verbs even if someone changes the DOM or calls fetch by hand.
export const operator = document.documentElement.dataset.station === "operator";
let owner = "",
  sid = "",
  lease = null,
  watch = null,
  lastPage = null,
  lastProof = 0,
  linkIssue = "",
  closed = false,
  pending = false,
  needed = false,
  supportsHandoff = false,
  supportsRegistrationRetry = false,
  registration = null,
  ticket = null;
const ticketKey = () => "franka.pageHandoff." + owner;
function saveTicket(value) {
  ticket = value;
  try {
    if (value) sessionStorage.setItem(ticketKey(), value);
    else sessionStorage.removeItem(ticketKey());
  } catch {} // Storage restrictions leave the server-side expiry in force.
}
export const leaseReady = () => operator && !!owner && !!lease && !closed;
async function post(path, data, extra = {}, keepalive = false, includePage = true) {
  if (!operator || (!keepalive && closed)) throw Error("read_only_or_closed");
  const r = await fetch("/api/hardware/" + path, {
    method: "POST",
    keepalive,
    ...(path.startsWith("page/") && !keepalive ? {signal: AbortSignal.timeout(3500)} : {}),
    cache: "no-store",
    headers: {
      "Content-Type": "application/json",
      "X-Console-Request": "1",
      "X-Session-Id": sid,
      "X-Runtime-Id": owner,
      ...(includePage && lease ? { "X-Control-Page": lease } : {}),
      ...extra,
    },
    body: JSON.stringify(data),
  });
  if (r.headers.get("X-Runtime-Id") !== owner) throw Error("session_changed");
  const v = await r.json();
  if (!r.ok) throw Object.assign(Error(v.error || "request_rejected"), {httpStatus:r.status});
  return v;
}
export function controlPageHint() {
  if (linkIssue === "panel_release_pending")
    return "A previous control page is disconnecting. Studio will reconnect automatically after its handover expires.";
  return "Reconnecting this control page. Desk status can still be read.";
}
export async function reconnectControlPage() {
  const until = Date.now()+4500;
  while (!closed && !leaseReady() && Date.now()<until) {
    if(owner && !pending) await pulse();
    if (!leaseReady()) await new Promise(resolve=>setTimeout(resolve,300));
  }
  return leaseReady();
}
export async function readDesk(snapshot) {
  if (!operator || !owner || closed || !snapshot || snapshot.owner !== owner ||
      !Number.isFinite(snapshot.sampled) || Math.abs(Date.now()/1000-snapshot.sampled)>=10) throw Error("current_session_required");
  return post("desk-operation",{action:"status"},{"X-Job-Generation":String(snapshot.generation)},false,false);
}
export async function stationRequest(path, data, s) {
  if (
    !leaseReady() ||
    !s ||
    s.owner !== owner ||
    Date.now() / 1000 - s.sampled >= 10
  )
    throw Error("current_session_required");
  return post(path, data, {
    "X-Job-Generation": String(s.generation),
    "X-Experiment-Id": s.experiment.session_id || "",
  });
}
// Ending a run closes its experiment record. The Runtime authenticates the
// session and checks the run ID; this route does not acquire Desk control.
export function endDisplayedExperiment(s) {
  if (!operator || closed || !owner || s?.owner !== owner || !s.experiment?.session_id ||
      !Number.isInteger(s.generation) || !Number.isFinite(s.sampled) ||
      Math.abs(Date.now()/1000-s.sampled) >= 10) throw Error("current_session_required");
  const e=s.experiment;
  return post("experiment/end", {session_id:e.session_id,expected_replay_id:e.active_replay_id},
    {"X-Job-Generation":String(s.generation),"X-Experiment-Id":e.session_id},false,false);
}
async function pulse() {
  if (pending || closed) return;
  pending = true;
  const action = lease ? "pulse" : ticket ? "resume" : supportsHandoff ? "attach" : "open";
  const requestedPage=lease;
  try {
    const body=lease ? {page:lease} : ticket ? {handoff:ticket} : {};
    if (supportsRegistrationRetry && (action==="attach" || action==="resume")) {
      if (registration?.action!==action || registration.ticket!==ticket) {
        const id=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,"0")).join("");
        registration={action,ticket,id};
      }
      body.request_id=registration.id;
    }
    const v = await post("page/" + action, body);
    registration=null;
    if (v.handoff && !closed) saveTicket(v.handoff);
    if (closed) {
      await post("page/close", { page: v.page }, {}, true);
      return;
    }
    // A delayed heartbeat reply must never resurrect a key after its stream ended.
    if(action === "pulse" && requestedPage !== lease) return;
    const fresh = lease !== v.page;
    lastPage = lease = v.page;
    lastProof = performance.now();
    linkIssue = "";
    if (needed && fresh) {
      watch?.abort();
      const w = new AbortController();
      watch = w;
      const held = lease;
      fetch("/api/hardware/page/live", {
        signal: w.signal,
        headers: { "X-Control-Page": held, "X-Runtime-Id": owner },
      })
        .then(async (r) => {
          if (!r.ok) return;
          const reader = r.body.getReader();
          while (!(await reader.read()).done) {
            // Background tabs may throttle interval timers. A running document
            // can still reply to live data. Server writes alone never renew a lease.
            if (!closed && watch === w && lease === held && performance.now()-lastProof >= 4000) pulse();
          }
        })
        .catch(() => {})
        .finally(() => {
          if (w !== watch || closed || lease !== held) return;
          lease = null;
          // An open document can recover its interrupted stream within the
          // same handoff window. pagehide never takes this path.
          if (supportsHandoff && ticket) setTimeout(() => {
            if (!closed && !lease && w === watch) pulse();
          }, 300);
        });
    }
  } catch (e) {
    // Do not discard continuity on a transient network error. Only the server
    // can establish that a ticket expired or cleanup is already committed.
    linkIssue=e.message;
    if(e.message==="session_changed" && !closed) {
      // A reload between the initial GET and first poll leaves no old status
      // snapshot to compare against. Rebind only after a fresh instance check.
      try {
        const current=await fetch("/api/hardware/session",{cache:"no-store",signal:AbortSignal.timeout(3000)});
        const id=current.headers.get("X-Runtime-Id");
        if(current.ok && id && id!==owner && !closed) location.reload();
      } catch {}
    }
    if (["panel_handoff_expired","panel_release_pending"].includes(e.message)) saveTicket(null);
    if(action !== "pulse" || e.httpStatus === 409 || e.message === "session_changed") lease = null;
    // A failed heartbeat response alone does not invalidate a still-live stream.
    // Every hardware write continues to validate the document key on the server.
  } finally {
    pending = false;
  }
}
export async function openLease() {
  if (!operator) return;
  addEventListener("pagehide", () => {
    closed = true;
    watch?.abort();
    if (lastPage) post("page/close", { page: lastPage }, {}, true).catch(() => {});
    lease = null;
  });
  addEventListener("pageshow", (e) => {
    if (e.persisted) location.reload();
  });
  let r, v;
  // A single missed bootstrap response must not strand a reloading tab.
  while (!closed) {
    try {
      r = await fetch("/api/hardware/session", {cache:"no-store", signal:AbortSignal.timeout(3000)});
      if (!r.ok) throw Error("session_unavailable");
      v = await r.json();
      break;
    } catch {
      await new Promise(resolve=>setTimeout(resolve,500));
    }
  }
  if (closed) return;
  owner = r.headers.get("X-Runtime-Id");
  sid = v.session_id || "";
  needed = v.monitor_control_page;
  supportsHandoff = v.page_handoff === true;
  supportsRegistrationRetry = v.page_registration_retry === true;
  if (supportsHandoff && !closed) {
    if (performance.getEntriesByType("navigation")[0]?.type === "reload") {
      try { ticket = sessionStorage.getItem(ticketKey()); } catch {}
    } else saveTicket(null);
  }
  if (!closed) await pulse();
  if (!closed) {
    setInterval(pulse, 4000);
    addEventListener("online", pulse);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) pulse(); });
  }
}

export function controlHeaders(){
  if(!leaseReady())throw Error("current_session_required");
  return {"X-Control-Page":lease,"X-Runtime-Id":owner,"X-Session-Id":sid};
}
