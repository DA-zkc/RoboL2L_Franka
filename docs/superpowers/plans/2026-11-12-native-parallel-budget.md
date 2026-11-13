# Native parallel checks implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Run independent native checks concurrently without exceeding the shared 32-scene, CPU and memory budget, changing candidate sets, physical thresholds or required evidence.

**Architecture:** Existing task/seed/control/capture DAG jobs keep their real dependencies. A common file-lock resource budget covers every new native process, including internal workers. Independent candidate/condition tasks use fresh interpreter subprocesses with separate native states and deterministic input-order result selection; exhausted capacity runs the identical operation serially in its existing scene.

**Tech stack:** Python 3.10 stdlib, POSIX file locks, subprocesses, immutable JSON artifacts, original MuJoCo APIs.

**Spec:** User request to parallelize all independent checks; original D59/U03 local witness scope and unchanged original loop; d315 remains the serial reference.

## Observed implementation checkpoint

Frozen diagnostic da3c747134a59ff12ef3e8e50a036b630e3aac44eb3fbe219966d20f59191fd6 contains the shared budget, all actual spawn routes, persistent workers and grouped ordered local candidates. Real process budget/lifecycle tests and three fresh MuJoCo serial/parallel positive/blocked comparisons passed. The complete same-input F08 diagnostic finished in307.944s versus891.565s serial (2.8952x), with identical17 aggregate status/reason/required values and actual unknown retained. Four worker plus one parent scenes were observed, never an unbounded nested pool. Independent review confirmed all seven complete raw measurement dictionaries and canonical SHA values equal, coverage equal except evidence reference IDs, unchanged sample counts21/17/49/644/2/500/1, and the original500-step hold physics/goal/control sequence equal. Actual-status claim validation passed; qualification still correctly rejects three unknown checks. No qualification/full-solution claim is made.

SDK controller/goal timer latent state is not part of mjSTATE_INTEGRATION. Therefore this checkpoint retains the original parent's single target hold and bounded controller push probe. Their physical time series are not parallelized without proven complete SDK-state reconstruction. Independent kinematic/contact/sweep/geometry work runs in fresh isolated workers.

## Constraints and approach

- Total resident native scenes, including parent scenes and retained legacy processes, never exceed 32. CPU tokens and estimated scene memory are also bounded by explicit deployment policy. Estimates affect scheduling, never task acceptance.
- Four internal workers is a configurable initial engineering default, never a candidate/domain limit. Actual concurrency is the free shared budget. An internal worker never creates another pool.
- Shared mutable `NativeContext`, EGL state, process environment or runtime locks must not cross workers. Fresh subprocesses avoid forking live EGL and avoid reexecuting unguarded diagnostic scripts through multiprocessing spawn.
- The chosen process executor uses importable initializer/handler names and JSON payloads. Workers initialize independent state once, report individual results separately from stdout logs, and accept only one task at a time. Pure CPU MJB reconstruction can be supplied by the native collector; full context reopening remains an independently initialized alternative where required.
- Threads sharing a live context were rejected because state/controller/temporary-context mutation would race. A separate uncontrolled per-seed pool was rejected because 32 outer jobs could multiply into 128 scenes.
- The earliest passing input index wins, even if later work finishes first. No larger-index completion can hide an earlier unmeasured candidate. Every reported measurement retains actual per-candidate evidence and source identity.
- Parent heartbeat cancellation stops all owned workers and releases leases; worker failure preserves logs and raises rather than manufacturing pass/unknown. Capacity contention invokes serial execution without changing candidates or thresholds.
- Deployment must account explicitly for old processes which do not hold new leases. No source/runtime/qualification result from d315 is silently reclassified under the new version.

## Public check DAG audit

| Work | Independence | Necessary ordering |
|---|---|---|
| Task compilation | Across tasks | A task's config/build before its own input preparation |
| Calibration global, seed, injected controls | Across tasks, seeds and controls after scope | Profile/scope binding before collection; actual positive baseline before its injected comparison |
| Qualification seeds | Across each admitted block | Global/calibration admission before seed collection; block aggregation before adaptive next block |
| Initial physics, RGB/reset facts, hold | Independent observations may share one measured snapshot | Original reset, settling and hold time series retain order and state |
| Goal stages | Independent DAG frontier can run separately | Predecessor joint/configuration changes before dependent stage |
| Shared target configuration alternatives | Independent alternatives with separate states | Support/dependency placement and one alternative's physical settling remain ordered |
| Per-condition source/target IK and local operations | Independent after their reference state exists | Geometry/precision derivation before associated witness; same candidate's IK/contact before sweep |
| Geometric/contact candidates | Independent same-input alternatives | Candidate order determines canonical selected result, not completion time |
| Mechanism/push local checks | Source/target configuration alternatives independent | Joint interval samples, contact closure, bounded controller probe and physical time sequence retain order |
| Sweeps and IK refinement | Independent whole sweeps/candidates | One IK iteration/refinement branch and each complete collision sampling proof retain original algorithm |
| Short stability | Independent stage probes in isolated state | Each probe's physical steps, timer history and observations remain sequential |
| Registration captures | Existing 15 seeds × initial/reopen jobs independent | Matching capture provenance before assembly/reopen comparison |
| Report, coverage, calibration assembly, freeze | Pure aggregation can overlap unrelated jobs | All required exact evidence before any pass/qualification publication |

## Review focus

1. Two independent schedulers and nested workers must share a cap rather than each seeing 32 free slots.
2. Parent cancellation or worker crash must not strand capacity or descendants.
3. Faster later candidates must not change selected evidence or discard a slower earlier success.
4. A full budget must execute serially without deadlock or skipping a candidate.
5. Worker imports, model/state reconstruction and CPU-only execution must have verifiable origins; no inherited live EGL/model or secret environment capture.

## Task 1: Shared resource leases

Files: create `task_generator/scene_budget.py`; tests `tests/generator/test_scene_budget.py`.

- [ ] RED: actual separate processes contend for a scene/CPU/memory budget; reject mismatched policies; killed owner frees its lease; no unleased overcommit.
- [ ] Implement `SceneBudget(directory, policy)`, `try_acquire(resources)`, cancellable `acquire(resources, heartbeat)`, lease `close()`/`fileno()` and exact deployment policy validation. POSIX locks own the lease, metadata records allocation only.
- [ ] GREEN: run targeted tests, including simultaneously held different resource requests and CPU/memory ceilings.

## Task 2: Ordered isolated executor

Files: create `task_generator/native_parallel.py`, `task_generator/native_parallel_worker.py`; tests `tests/generator/test_native_parallel.py` and importable fixture handlers.

- [ ] RED: actual fresh processes use different PIDs/private mutable state; later completion cannot win over earlier passing input; no nested pool; full budget uses serial callable; heartbeat failure cleans workers and restores budget.
- [ ] Implement `ordered_candidates(items, *, initializer, handler, payload, serial, accept, heartbeat, budget, workers=4, folder=None)` returning the selected value or all input-order evaluated values through a documented result contract. Initializer/handler are importable `module:function` names; JSON messages/results are private artifacts.
- [ ] GREEN: real subprocess tests, plus worker exception/log preservation and no resource leak.

## Task 3: Native lifecycle and runtime integration

Files: modify `native_process.py`, `native_worker.py`, `native_device.py`, `acceptance.py`, `acceptance_runtime.py`, `calibration_driver.py`; existing lifecycle/runtime tests.

- [ ] RED: compile, verifier, capture, registration/reopen actual spawn acquire the same shared budget and propagate an inherited lease descriptor; concurrent callbacks keep context/environment isolated.
- [ ] Implement thread-local budget scope and environment propagation, parent-held/inherited lease lifetime, actual process admission and configurable runtime worker count. Preserve all original hardware/cache identities and receipts.
- [ ] GREEN: targeted budget/lifecycle/runtime tests and software suite. Coordinate collector handler integration with native_speed_sol; independently review each other's changes before new freeze.

## Task 4: Native equivalence and deployment

- [ ] Native tests compare selected candidate, complete per-candidate evidence and unchanged source state between serial and parallel paths, with real blocked-path negatives and real cancellation.
- [ ] Preserve d315 outputs, freeze a new unified source version and record actual source origins/protected48 verification.
- [ ] Root coordinates retained legacy scenes and shared CPU/memory limits before launching any new diagnostic. Measure actual concurrency and wall time for the same F04/F08 inputs; do not label the new profile qualified without fresh required calibration.

## User-confirmed execution default — 2026-11-12

After the same-input F08 comparison (891.565265108s serial versus 307.944035335s parallel; all seven raw measurements identical), the user approved four internal worker processes as the default for subsequent checks. Apply this through the common runtime; retain the shared 32-scene/CPU/memory admission budget, counting parent scenes and workers. Capacity waits or serial fallback must be visible in receipts and must not be presented as a four-worker run. Physical time sequences and SDK-state-dependent probes retain their required ordering. This approval does not qualify the F08 seed or complete all-family/training acceptance.
