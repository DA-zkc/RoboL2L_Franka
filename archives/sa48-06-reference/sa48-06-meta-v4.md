# Accepted AC append log


## Accepted AC: tg_21a3545dc1fa4389ce3dde58c3ac1c83

### Original task goal

Lift the lift cube off the table and hold it. Task requirements: lifted: Lift tg lift cube mkndojpkpecp object clear of its support and keep holding it. All requirements must hold together at completion.

Source task: libero-pro:tg_21a3545dc1fa4389ce3d:0

Selected round: 1

Claim scope: Observed benefits in the listed categories on this task only; learning_behavior does not establish outcome, cost or transfer gains.

### Strategic

1. **Ground the next decision.** Establish the authoritative goal and obtain enough current scene and controller information to choose a plausible complete strategy. Reuse adequate localization and geometry. Request alternative grasp proposals or feasibility checks when their answers could change that choice—not simply because those tools exist. Reachability alone does not establish successful contact.

2. **Learn through useful execution.** Once sufficiently grounded, let an ordinary task attempt test the remaining dependencies together. Investigate the earliest unresolved prerequisite that actually blocks progress. An attempt stopped before capture supplies no capture evidence; early successful termination does not validate later planned behavior.

3. **Repair without discarding evidence.** Interpret the completed outcome alongside the reached stage and public motion evidence. Preserve components that remain supported. Make the smallest justified repair, correction, or retry, then resume task execution to test whether it unlocks the next dependency. Distinguish controller acceptance from the physical precision needed for the next maneuver.

4. **Test necessity, then stop.** After reliable completion, use any required comparison—or a genuinely decision-relevant simplification—to challenge one uncertain structural precaution. Predict an observable consequence, compare complete outcomes, and retain or restore the component according to the evidence. Do not replace an informative comparison with endless numerical tuning. Finish required validation and stop when remaining uncertainty would not change the solution; acknowledge unreached behavior rather than investigating everything.

### Tactical

- **When to use:** An action returns not-ok or stops unexpectedly, and it is unclear whether the cause is motion failure, an acceptance gate, or task completion.
- **Method:** First inspect the completed task verdict and last reached operation. Then align the relevant planning and trajectory results, final pose residual, and endpoint observation. Judge the residual against the next maneuver’s required clearance or precision, not merely against the software flag.
- **Possible outcomes → next decisions:** Task success caused termination → do not repair a failure that did not occur; later behavior remains untested. Nonterminal completion of planning and trajectory, with an appropriate endpoint and sufficiently small residual → test a physically justified acceptance-policy repair while preserving target geometry. Failed planning/execution or an unsuitable endpoint → investigate feasibility, tracking, or target choice instead of merely relaxing acceptance. Inconclusive evidence → retain uncertainty; obtain one missing pose/view if it would change the repair, or return to a justified execution/retry without claiming the cause is known.
- **When to skip / opportunity cost:** Skip deeper inspection when existing evidence already settles the next action. Additional tracing or sensing delays the next whole-task retry or useful structural comparison; it must discriminate between different repairs.

### Provenance

~~~json
{
  "candidate": {
    "path": "/runs/sa/runs/sa48-06/original-loop/branches/tg_21a3545dc1fa4389ce3dde58c3ac1c83/round-01/ac/candidate.json",
    "sha256": "cd1db981c6f9de2b163ec590f63c37102c697f7fb49483d2cb51ac305b1cfba7"
  },
  "family_ref": {
    "path": "/runs/sa/runs/sa48-06/original-loop/branches/tg_21a3545dc1fa4389ce3dde58c3ac1c83/round-01/family.json",
    "sha256": "ffe2a4e6db140458eabf7e49f1ff3cfa90fb6b9113bd29ceb5292868aa069639"
  },
  "verdict": {
    "path": "/runs/sa/runs/sa48-06/original-loop/branches/tg_21a3545dc1fa4389ce3dde58c3ac1c83/round-01/verdict.json",
    "sha256": "c768a3209ce547e24c98aeaf744ea59843dfcd7d8b127c73a8f1042865d876d6"
  }
}
~~~

Appended verbatim; conflicts and cross-task transfer are not evaluated.


## Accepted AC: tg_15ef85a685b12bc7ad9bedb872f7104a

### Original task goal

Lift the lift cube off the table and hold it. Task requirements: lifted: Lift tg lift cube mkndojpkpecp object clear of its support and keep holding it. All requirements must hold together at completion.

Source task: libero-pro:tg_15ef85a685b12bc7ad9b:0

Selected round: 1

Claim scope: Observed benefits in the listed categories on this task only; learning_behavior does not establish outcome, cost or transfer gains.

### Strategic

1. **Form a sufficient starting hypothesis.** Read the public goal and reuse available capabilities. Resolve target identity, approximate geometry, and access only far enough to justify a plausible attempt. An absent preferred grasp proposal does not establish unreachability; consider an alternative supported by current observations.

2. **Learn through task execution.** Once an attempt is justified, let it advance the task and test unresolved interaction assumptions. After a stop, distinguish what failed from what never executed. A stop before contact leaves grasp and retention untested: preserve supported perception and address the blocking prerequisite. Reopen geometry when observations contradict it, not merely because overall success is absent.

3. **Make repairs unlock further learning.** Before another full attempt, compare the recovery's completion test with the physical precondition of the next action. Use existing endpoint evidence first. Spend a targeted trial only when it can distinguish explanations requiring different repairs. Once the prerequisite is demonstrated, resume downstream execution rather than seeking a complete controller explanation.

4. **Validate, simplify, and finish.** Interpret public task verdicts alongside execution evidence; an intermediate tool flag alone need not establish task failure or success. After reliable execution, complete required comparisons by testing an unproven structural choice rather than reopening everything. Select among demonstrated alternatives and stop when requirements are met, leaving unexecuted behavior unclaimed.

### Tactical

- **When to use:** A near-target, nonterminal, recoverable motion stop blocks useful manipulation, and physical readiness may differ from the tool's completion criterion.
- **Method:** Define the next action's required pose, orientation, and stability from the current task and geometry. Compare commanded and measured state in a common frame; identify the units and criterion behind the failure. Reuse returned state before adding an observation. If a real residual blocks progress and a same-goal correction is supported, try one bounded correction and reassess.
- **Possible outcomes → next decisions:** **Ready despite timeout:** measured pose and stability meet the next action's requirements; revise the advancement condition and continue, without claiming tool convergence. **Physical shortfall:** the pose remains outside requirements or motion persists; repair or replan motion before changing downstream grasp assumptions. **Inconclusive:** state is missing, inconsistent, or invalidated by scene changes; retain uncertainty, seek a discriminating observation, or choose another supported attempt without claiming readiness. Do not repeatedly perform an unchanged ambiguous check.
- **When to skip / opportunity cost:** Skip when ordinary execution already demonstrates readiness or another failure dominates. Additional inspection or correction delays a full-task retry or investigation of actual contact and retention; use it only when its outcomes change the next decision.

### Provenance

~~~json
{
  "candidate": {
    "path": "/runs/sa/runs/sa48-06/original-loop/branches/tg_15ef85a685b12bc7ad9bedb872f7104a/round-01/ac/candidate.json",
    "sha256": "1fee2b146812cd5ba4a7b2244fb231e4feacb233e02bd9b1f874b35d0ebbb90d"
  },
  "family_ref": {
    "path": "/runs/sa/runs/sa48-06/original-loop/branches/tg_15ef85a685b12bc7ad9bedb872f7104a/round-01/family.json",
    "sha256": "f7f5184797dcce3dead7de2286d1c3863ce20bbe1277d3a7477ffeaeeb142fde"
  },
  "verdict": {
    "path": "/runs/sa/runs/sa48-06/original-loop/branches/tg_15ef85a685b12bc7ad9bedb872f7104a/round-01/verdict.json",
    "sha256": "2f540b9b02319fb419c9e42b81d1901eb459b1f945b4e426fa70db8ba2ca25d1"
  }
}
~~~

Appended verbatim; conflicts and cross-task transfer are not evaluated.


## Accepted AC: tg_559debf2b4006e94a48e5a020c8c56da

### Original task goal

Place the akita black bowl on the plate and release it. Task requirements: placed: Place akita black bowl object on plate support and release it. All requirements must hold together at completion.

Source task: libero-pro:tg_559debf2b4006e94a48e:0

Selected round: 1

Claim scope: Observed benefits in the listed categories on this task only; learning_behavior does not establish outcome, cost or transfer gains.

### Strategic

1. **Get enough evidence to attempt the task.** Use the public goal and available observations to identify the manipulated object, support, and plausible grasp geometry. Reuse localization and motion capabilities; check generated proposals against visible/depth geometry rather than equating provider success with suitability. If this is already adequate, execute instead of adding a preliminary study.

2. **Learn through consequential execution.** Let ordinary execution test the remaining dependencies. For consequential pose actions, examine both positional and orientation agreement with the target from the outset. Separate measured robot state, object evidence, tool status, and task completion. A downstream action that never occurred remains untested.

3. **Repair the blocking transition.** After partial progress, investigate the first unmet prerequisite of the next action. Preserve supported geometry and capabilities while repairing that transition. Do not redesign placement because release never ran, or launch a perception study for an ambiguous reading that does not govern the next decision.

4. **Validate, then stop explaining.** Once complete outcomes meet the required cases, perform any mandated comparison and interpret it at the stage actually reached. A pre-closure failure does not test retention. Select the supported executed solution; leave irrelevant contact mechanisms or alternative policies unresolved.

### Tactical

- **When to use:** A pose action reports failure, and you must choose between continuing, retrying, and changing the approach.
- **Method:** Reuse the action's status, target, and actual pose in the same frame. Compare position and orientation errors with locally justified requirements for the next action; inspect corresponding RGB/depth evidence when object contact or support matters. Distinguish recoverable controller reports from other failure classes; a small positional error alone is insufficient.
- **Possible outcomes → next decisions:** A recoverable, nonterminal failure with an endpoint compatible with the next action → test bounded continuation while retaining geometry, then assess the resulting task progress. A substantial mismatch or visibly blocked entry → repair or retry that transition rather than relax the same guard. **Inconclusive:** missing or contradictory pose/scene evidence → retain uncertainty; choose a useful alternative observation or a conservative retry without declaring the endpoint acceptable.
- **When to skip / opportunity cost:** Skip this investigation when completion is already established or the failed prerequisite is clear. Additional observation delays the next justified task action or a repaired-entry attempt; do not repeatedly inspect unchanged evidence.

### Provenance

~~~json
{
  "candidate": {
    "path": "/runs/sa/runs/sa48-06/original-loop/branches/tg_559debf2b4006e94a48e5a020c8c56da/round-01/ac/candidate.json",
    "sha256": "70c698558c04ae7e036e64b18fd63d80e2ac9763f65df56a883fb76aa6646cb3"
  },
  "family_ref": {
    "path": "/runs/sa/runs/sa48-06/original-loop/branches/tg_559debf2b4006e94a48e5a020c8c56da/round-01/family.json",
    "sha256": "a8ac5128c2c53a9f0b8b6e2a0bd4199c7f9f33495290ae6bba7f801c8018610d"
  },
  "verdict": {
    "path": "/runs/sa/runs/sa48-06/original-loop/branches/tg_559debf2b4006e94a48e5a020c8c56da/round-01/verdict.json",
    "sha256": "65c25568c27e9e0c372581bc906b59108056948559245d9c562008b7d29b2875"
  }
}
~~~

Appended verbatim; conflicts and cross-task transfer are not evaluated.


## Accepted AC: tg_c4568057058efd41e522eb1c662dfcd4

### Original task goal

Place the alphabet soup inside the basket and release it. Task requirements: placed: Place alphabet soup object inside basket container contain region and release it. All requirements must hold together at completion.

Source task: libero-pro:tg_c4568057058efd41e522:0

Selected round: 1

Claim scope: Observed benefits in the listed categories on this task only; learning_behavior does not establish outcome, cost or transfer gains.

### Strategic

1. **Ground an executable hypothesis.** Identify the required end state, relevant entities, and what the motion tools actually promise. Reuse available capabilities; compare proposed targets with visible/depth geometry in a common frame. Resolve contradictions that block execution, but leave an unreliable optional provider aside when a plausible alternative exists.
2. **Use execution to expose dependencies.** Once a plausible complete attempt is available, let it advance the task and test uncertain components together. Across layouts, distinguish observed geometry, conditionally successful behavior, and stages never reached. An approach failure does not test later retention or placement.
3. **Repair the current bottleneck.** Use the earliest contradicted expectation and existing traces/images to choose the next question. Provisionally preserve supported components. Separate endpoint feasibility from actual path behavior, including clearance for a held object. Prefer a bounded repair evaluated through ordinary execution; add an observation only when its possible results imply different next actions. If the repair fails, reconsider competing explanations rather than repeat it blindly.
4. **Consolidate and finish.** When complete execution meets the required reliability, stop local troubleshooting. Complete required choice comparisons and final validation; otherwise investigate only uncertainties that could change execution or selection. Retain the strongest executed candidate without requiring every successful component's necessity to be established.

### Tactical

- **When to use:** A pose request fails, and the next decision is whether to change the goal geometry or the execution path.
- **Method:** Locate the earliest failed motion. Compare its planning/IK and execution returns, requested versus achieved pose, and before/after images. Check whether the relevant object was already displaced before this motion; use another available camera when it clarifies contact. Start with existing evidence, not a new physical trial.
- **Possible outcomes → next decisions:** Planning fails before movement → recheck frames, reachability, and goal construction rather than tuning the route. Planning succeeds, execution stalls, and new contact or displacement is visible → test a path/clearance change while provisionally retaining a plausible goal; the exact collision mechanism remains uncertain. Inconclusive: timeout without a decisive view leaves contact, tracking, and geometry unresolved → consult another available view or return to a useful execution attempt while retaining uncertainty, rather than repeatedly checking.
- **When to skip / opportunity cost:** Skip when evidence already supports the next repair or execution succeeds. Observation-only movement displaces a repaired full attempt or retry; do not add it merely to confirm an adequate diagnosis.

### Provenance

~~~json
{
  "candidate": {
    "path": "/runs/sa/runs/sa48-06/original-loop/branches/tg_c4568057058efd41e522eb1c662dfcd4/round-01/ac/candidate.json",
    "sha256": "5205d813a3cb5b5df4f754f9b7ae720627c628d3b2bf2c279f6d138d57400bec"
  },
  "family_ref": {
    "path": "/runs/sa/runs/sa48-06/original-loop/branches/tg_c4568057058efd41e522eb1c662dfcd4/round-01/family.json",
    "sha256": "f9b8789c88af50e9fed92600c7d109474aa17b1ee54d5f0bece69b16cd6af2a4"
  },
  "verdict": {
    "path": "/runs/sa/runs/sa48-06/original-loop/branches/tg_c4568057058efd41e522eb1c662dfcd4/round-01/verdict.json",
    "sha256": "fd6fc001191c0f0c59f3c98e0441c979edf76d300ba087108aba22c50605e81b"
  }
}
~~~

Appended verbatim; conflicts and cross-task transfer are not evaluated.
