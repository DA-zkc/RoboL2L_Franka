import test from "node:test";
import assert from "node:assert/strict";
import { activity, diagnosis } from "../static/adapt.mjs";
const s = {
    owner: "a",
    capabilities: {},
    experiment: {
      session_id: "s",
      status: "generating",
      events: [{ status: "generating", time: 100 }],
    },
  },
  a = {
    owner: "a",
    activity: {
      session_id: "s",
      phase: "generate",
      started_s: 100,
      time: 110,
      tool: "write_program",
    },
  };
test("30 and 120 second boundaries, immediate work and stale scope", () => {
  assert.equal(activity(s, null, 129)[1], false);
  assert.match(activity(s, null, 130)[0], /30/);
  assert.match(activity(s, null, 220)[0], /120/);
  assert.match(activity(s, a, 110)[0], /write_program/);
  assert.equal(activity(s, a, 229)[1], false);
  assert.equal(activity(s, a, 230)[1], true);
  assert.equal(activity(s, { ...a, owner: "old" }, 135)[1], true);
  assert.equal(
    activity({ ...s, capabilities: { paused: true } }, a, 135),
    null,
  );
});
test("blocked state has a motion explanation and a recovery destination", () => {
  for (const [state, code, heading] of [
    [null, "busy", "Station busy"],
    [s, "", "Robot state unverified"],
    [
      { ...s, device: { robot_mode: "user_stopped" } },
      "",
      "User stop reported",
    ],
    [{ ...s, capabilities: { faulted: true } }, "", "Runtime dispatch locked"],
  ]) {
    const d = diagnosis(state, code);
    assert.equal(d[0], heading);
    assert.ok(d[1].length > 30);
    assert.ok(d[2]);
  }
});
