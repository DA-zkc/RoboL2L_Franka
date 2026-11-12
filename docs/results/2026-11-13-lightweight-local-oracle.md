# Lightweight grasp sampling and local continuation

## Scope

Public changes only; no family/task special cases, no edits to the six task configurations, no AC/Player/V loop changes. This change does not modify proposer/generator layout prompts or claim that layout templating has been fixed.

- `task_generator/native_grasp_sampling.py`: retain original center candidates; reallocate the existing eight supplemental slots per box orientation to four interior corners and four edge/tilt samples. Candidate count does not grow. Box geometry, gripper dimensions and collision/contact checks remain authoritative; sampled fractions and angles are not restrictions on generated tasks.
- `task_generator/local_witness.py`: contact-to-preapproach continuation uses the preceding joint solution and one IK start per waypoint. Waypoint spacing follows the existing sweep translation resolution. The whole continuation shares the old `attempts * max_iterations` IK budget; each waypoint also retains the existing per-start maximum. Each segment is collision checked in both directions with the original tolerances. No random restarts, new optimizer or global planner.
- Missing/blocked/incomplete continuation returns unknown. The far endpoint and full interval are not claimed when checking stops early. An approach witness is not full task solvability or dynamic grasp execution.

## Verification (2026-11-13)

- Sampling unit tests: 2 passed (unchanged candidate count, geometry bounds, frame equivariance, valid rotations).
- New continuation tests first failed against the old implementation (including failure to reach the interval with small joint updates); passed after the change.
- Local discovery: 1,271 tests, 161 skipped, no failures, 76.938 seconds. Log: `.test-temp/lightweight-unit-results.log`. Native tests are among the local skips.
- On lq's existing MuJoCo 3.3.0 runtime: 13 real native tests passed, 1.175 seconds. These include 3 new continuation tests and 10 existing necessary-local tests. The first expanded run lacked a test fixture in the in-memory bundle; after adding that fixture, all 13 passed. Robosuite printed its existing missing-private-macros warning.
- Remote testing used an independent CPU process and in-memory source/test overlays on the frozen runtime; no deployed server code or running acceptance job was changed. Test payload: `.test-temp/lightweight-local-test-payload.json`.

## Pending acceptance

Neither the original butter scene nor six newly generated scenes has been qualified by this change. No measured whole-scene speedup is claimed.

Requested next run: use GPT-6.1-sol high for two batches of three actual proposals, then actual generated configs; preserve the raw outputs rather than manufacturing six coordinate tables. Execute each through the common generator/verifier. Report compile/initial stability/Oracle outcomes, unknown reasons, candidate counts and timings, plus cross-task layout diversity separately. Do not manually move objects or weaken tolerances to obtain a pass. Old fixed tasks are regressions only.

Subagents are prohibited in this side conversation. Sending this request to the main thread requires the user's confirmation; the side conversation has not launched the requested agent or six-scene run.
