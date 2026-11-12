# Joint dispatch and active asset rebinding

## Approved repair workflow update (2026-11-12)

The user approved faster feedback before final packaging. Do not maintain two agents without independent work. Current implementation owner is native_speed_sol; root integrates and runs diagnostics. Dynamic remains idle.

1. Trace the actual failed scene through the verifier before fixing the first exception. For the fixed source plane, the recorded consumer analysis is `docs/results/2026-11-12-fixed-plane-consumers.md`.
2. Implement only the common geometry inventory, snapshot and workspace-envelope consumers identified there. Preserve all source colliders and native contact checks, strict complete-volume bounds, numerical thresholds and original AC/Player/V. No family-specific path.
3. Transfer only changed public files and targeted tests into an isolated diagnostic workspace based on verified 01ed073a. Record the base identity and all changed hashes. Where existing runtime interfaces require immutable code identity, generate a local diagnostic snapshot/lock on the server; do not disable those checks or treat it as a final release. Reuse SDK/source data rather than repeatedly uploading full bundles.
4. Run the actual failed oven scene and a known finite tabletop control first. Check opening, geometry snapshot, physics-profile preparation, actual physics and subsequent verifier stages. Retain unknown/failure evidence; no new pass merely because the entry opens.
5. Run affected-module tests after the real case advances. Run the full suite and final immutable source/runtime packaging once the repair round is ready for integration, rather than before every real diagnostic attempt.
6. Independent configurations may receive diagnostic compile/reset/render checks while a common issue is repaired. Final all-family acceptance still uses one complete version and the shared 32-scene budget. Report actual pipeline progress, not only test counts.

Fixed-plane implementation decision: keep the strict whole-body finite-bounds function unchanged in meaning. Add a complete physical-geometry inventory with explicitly partial finite bounds and separately described, physically proven fixed planes. Use that inventory only in snapshot and the root-position workspace envelope; keep full native collision ownership and geometry unchanged. Moving/mocap planes and unsupported shapes cannot silently receive the fixed-plane treatment. No geometry relocation to the arena is necessary or authorized by this implementation decision.

User approved both tracks after the 165-asset integration audit. This work continues the common implementation; it does not change AC/Player/V or family definitions.

## Fixed inputs and constraints

- Active catalog: `e0c9ef8a420a6aa35416cef10e91a6dab85f6206d9b334185ef08c468395e04a`; annotations: `a25020baf33539edfcbd042176ddd3638eb93291f075382ec7b89fb3b5134ccd`.
- Preserve 165 active assets and the suspension of complete yellow_stove and flat_stove. Do not restore them through historical aliases.
- Preserve the 26-case, 13-family coverage plan. Twenty cases permit reference rebinding; six F02/F11a/Mix cases require replacement bindings. Repaired cases have new identities and must not inherit old passes.
- Default four independent native workers, original candidate sets, physical thresholds, evidence requirements, and real physical time ordering.
- Shared total capacity 32 resident scenes, including parent scenes, children, other active checks, and retained workloads. No independent nested pools.

## Track A: common joint dispatch

- Reserve a heavy job's parent plus four worker slots atomically before its parent starts. Reserve light jobs separately; explicit CPU, memory, and GPU limits apply.
- Dynamically choose an admissible GPU, then borrow worker slots only from that job's reserved group. Six full groups consume 30 slots, leaving at most two slots for other work.
- Test actual calibration collection-stage classification, multiple schedulers, contention, cancellation, parent death with live children, cross-GPU isolation, and return of capacity.
- Validate a small real multi-job run before deploying the full matrix. Record actual devices, worker count, and maximum occupied capacity; queued work should start as slots return.

## Track B: common catalog/matrix rebinding

- F02 background substitutions retain task goal and meaningful scene entities.
- F11a must use a real source-backed rotational mechanism. Static knob meshes are not mechanisms. Keep source joint ranges and passive couplings; add functional annotations with exact provenance.
- Mix keeps its original operation structure; replacement mechanisms must remain benchmark-supported. No extra unsupported core operations.
- Preserve matrix-specific profiles/structures as explicit overlays without replacing the active business catalog with a smaller historical catalog.
- Verify compile, original goal binding, actual articulated motion, reset physics, and rendering for changed cases. Asset rendering alone does not establish task feasibility.

## Integration and completion evidence

- [x] Track A targeted software/process tests pass (full software run: 1152 tests, 128 skipped; `.test-temp/joint-dispatch-software-final.log`).
- [x] Track A small real joint run demonstrates dynamic refill and resource caps (unchanged a826 production snapshot, approved fixture v3; server `joint-dispatch-review/a826b4d0-native-v3-fixture/run-native.result.json` and `joint-three-group-receipt.json`). Two GPU groups each held one parent and four workers; the third refilled a released group. This is dispatch evidence, not full-family task qualification.
- [ ] All 26 configs bind against active catalog plus explicit valid overlays, without suspended assets.
- [ ] Changed cases pass the relevant native binding/mechanism checks; unknown seeds remain excluded.
- [ ] Freeze one common source/runtime/catalog matrix and launch all-family calibration.
- [ ] Follow actual results, retaining failed evidence and fixing only common implementation defects.

Calibration first blocks are 26 × 20 seed checks; later qualification has its own sampling and 15-pass selection. Neither catalog integration nor dispatch validation is a training admission.

## Native layout finding — original failure and repair scope

The full active Kitchen asset cannot be treated as a tabletop stove replacement merely by aligning its knob with the old stove. The source `d4rl/kitchen/adept_envs/franka/assets/franka_kitchen_jntpos_act_ab.xml` mounts the fixed robot at `[0, 0, 1.8]` with yaw `1.57`, and the kitchen desk at `[-0.1, 0.75, 0]`. The exported knob has local height `2.3404 m`; aligning it to the old control height `0.92 m` moves the entire kitchen root to `-1.4204 m`. That is not evidence of a valid scene.

At discovery, the common native domain inherited LIBERO tabletop and had no explicit source-backed robot mounting pose application. That public capability is repaired in the final checkpoint below; the actual replacement cases still require floor/table collision and reachability validation. Preserve fixed-base Panda, complete geometry and original task goals; do not translate geometry underground, shrink assets, or treat successful compilation/rendering as layout qualification. Mechanism-only diagnostic results remain separate from full environment acceptance.

## Authorized parallel public-module repairs

User explicitly authorized both repairs in parallel, without family-specific branches or relaxed verification.

- Workspace owner: `dynamic_gpu_sol`. Trace source workspace profiles through config, descriptor and native assembly; add explicit fixed robot mounting and scene placement support with source provenance. Existing tabletop configurations remain compatible. Check actual floor/support geometry, reset, rendering and reachability rather than certifying poses from metadata alone.
- Constraint owner: `native_speed_sol`. The actual v4 exported model has zero equalities although the source object has five. Trace the real object-to-task-to-environment assembly boundary, preserve all source constraints and validate the final compiled model, paired-coordinate goal and physical coupling. The object-only merge test is insufficient.
- Integration owner: root. Review both implementations, maintain the original protected main files, freeze one common version and run native regressions before the joint 26-case run. Keep diagnostic layouts and historical passes out of qualification.
- Shared-file coordination: separate helpers; coordinate edits to `native_domain.py`. Neither repair may dispatch on family IDs or revive suspended assets.

Acceptance: demonstrate a failing real integration case before each repair; preserve original source joint IDs/coefficients/references and fixed-base robot semantics; verify existing tabletop regression and source workspace behavior; inspect final model geometry and constraints; retain the default four-worker policy and total 32-scene budget.

Implementation decisions (within the authorized common-module repair):

- Reuse `scene.workspace_profile` rather than add a family-specific task shape. Its optional source-backed `native_workspace` describes arena, fixed robot root pose and explicit workspace anchor. A missing field keeps the existing tabletop behavior.
- Carry the workspace selection through binding and the persisted native descriptor, then verify the actual compiled root pose after reset/reopen. Source evidence must remain hash-checked and included in dependency closure.
- Carry every source object's equality constraints through task assembly using copied XML, preserving names, attributes and multiplicity. Verify the final native model, including constraints unrelated to the goal. Do not equate live/export agreement with agreement to source assets.
- Regression cases must cover nonzero joint reference coordinates, multiple source equalities, repeated assembly, unchanged source XML, default tabletop compatibility and explicit fixed mounting transforms.

### Repair evidence and remaining checks

- Diagnostic snapshot `1eb5c4f68c259946881afabff3822e881ae064fc0d260fd26393e021eb591a72` restores six constraints into a real generated LIBERO environment, but its integration regression still fails: source equality `solref=0.037` was changed before capture of the imported object. The expected source parameter remains unchanged; fix the earlier import boundary rather than accepting the altered value.
- The same snapshot reproduces a real two-instance MuJoCo failure for source names containing spaces (`repeated name 'burner plate' in body`). The common identifier rewrite must preserve scalar names as complete strings and only split explicitly list-valued attributes.
- Server evidence: `common-repair-review/1eb5c4f6-constraints-v5/run.log`. This is a failing diagnostic run, not qualification. Earlier launcher/fixture failures are retained separately.
- Audit the procedural-object export boundary as well: body/asset-only export must not silently discard source equalities or required referenced dependencies.

Subsequent diagnostic snapshot `54e7fc2773439d959d8de1c704cfa5885e484d0c0c079c7c66ebdaa240e98698` passed all three real constraint integration regressions (5.222 s, no skips): full generated environment with six equalities and original solver defaults/nonzero references, physical passive motion and paired-goal positive/negative controls; two-instance whitespace-name preservation; rejection of unsupported degree-to-radian reference mismatch. Evidence: `common-repair-review/54e7fc27-constraints-v1/result.json`. The degree case proves rejection of misinterpretation, not support for arbitrary mixed-unit source conversion.

The parallel workspace regression has not passed. After correcting the test launcher's GPU ID convention, it reproduced `EmptyArena`'s assumption that every floor source contains textures named `texplane` and `tex-wall`. The common explicit-source arena path must preserve the actual source scene without injecting fabricated textures or modifying the SDK. Evidence: `common-repair-review/54e7fc27-workspace-v2/run.log`.

Snapshot `99a9276252bb5a763e704617c6594dfdefa5ede0c2d7601f6fea83a4e33a82b4` subsequently passed both real suites in parallel: constraints 4/4 (6.910 s, including export→reload→final environment), workspace 1/1 (7.758 s, repeated reset/reopen and default-table compatibility), no skips. Evidence: `common-repair-review/99a92762-{constraints,workspace}-v1/result.json`. These are public-module regression results, not task qualification.

Actual original MountedPanda with RethinkMount was compiled read-only: `robot0_base` and fixed child `robot0_link0` have identical world frames; `bottom_offset=[0,0,-0.912]` is a placement helper, not an offset between these bodies. Never add it again to an explicit root pose. Original D4RL `panda0_link0` is likewise a fixed body beneath its declared installation wrapper.

The original D4RL full XML is rejected by current MuJoCo for a legacy top-level default declaration. For installation reference measurement only, extract the hash-locked source's complete fixed ancestor transform chain (including includes and compiler angle conventions) and evaluate that reference chain with MuJoCo. Reject movable/mocap ancestors and unsupported coordinate conventions. This does not alter or truncate any generated task asset; final full geometry, constraints, floor collisions and reachability remain subject to normal native verification.

Final common repair checkpoint: `931219dc1452a13d7dfa05935e9af1a21d498340fd1b60beb2dbf45d5aa985ad` passed 1191 software tests (136 explicit native-dependency skips) and all nine server-native regressions without skips. Source frame measurement now also handles repeated compiler declarations with verified MuJoCo per-attribute override semantics; actual legacy D4RL reference passed. Source arena checks include full mesh vertices/faces and hfield payloads, with mutation rejection tests. The original 48 files remain unchanged. Common repairs are complete at this checkpoint; the six replacement case inputs and full 26-case qualification remain pending and must use the common path.
