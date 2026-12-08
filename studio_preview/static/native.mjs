// Only the installed Runtime serves an operator-marked document. The preview server
// rejects all mutation verbs even if someone changes the DOM or calls fetch by hand.
export const operator = document.documentElement.dataset.station === "operator";
let owner = "",
  sid = "",
  lease = null,
  watch = null,
  closed = false,
  pending = false,
  needed = false;
export const leaseReady = () => operator && !!owner && !!lease && !closed;
async function post(path, data, extra = {}, keepalive = false) {
  if (!operator || (!keepalive && closed)) throw Error("read_only_or_closed");
  const r = await fetch("/api/hardware/" + path, {
    method: "POST",
    keepalive,
    cache: "no-store",
    headers: {
      "Content-Type": "application/json",
      "X-Console-Request": "1",
      "X-Session-Id": sid,
      "X-Runtime-Id": owner,
      ...(lease ? { "X-Control-Page": lease } : {}),
      ...extra,
    },
    body: JSON.stringify(data),
  });
  if (r.headers.get("X-Runtime-Id") !== owner) throw Error("session_changed");
  const v = await r.json();
  if (!r.ok) throw Error(v.error || "request_rejected");
  return v;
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
async function pulse() {
  if (pending || closed) return;
  pending = true;
  try {
    const v = await post(
      "page/" + (lease ? "pulse" : "open"),
      lease ? { page: lease } : {},
    );
    if (closed) {
      await post("page/close", { page: v.page }, {}, true);
      return;
    }
    const fresh = lease !== v.page;
    lease = v.page;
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
          while (!(await reader.read()).done) {}
        })
        .catch(() => {})
        .finally(() => {
          if (w === watch && lease === held) lease = null;
        });
    }
  } catch {
    lease = null;
  } finally {
    pending = false;
  }
}
export async function openLease() {
  if (!operator) return;
  const r = await fetch("/api/hardware/session", { cache: "no-store" });
  if (!r.ok) throw Error("session_unavailable");
  const v = await r.json();
  owner = r.headers.get("X-Runtime-Id");
  sid = v.session_id || "";
  needed = v.monitor_control_page;
  await pulse();
  setInterval(pulse, 4000);
  addEventListener("pagehide", () => {
    closed = true;
    watch?.abort();
    if (lease) post("page/close", { page: lease }, {}, true).catch(() => {});
    lease = null;
  });
  addEventListener("pageshow", (e) => {
    if (e.persisted) location.reload();
  });
}

export function controlHeaders(){
  if(!leaseReady())throw Error("current_session_required");
  return {"X-Control-Page":lease,"X-Runtime-Id":owner,"X-Session-Id":sid};
}
