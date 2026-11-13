# Public native check parallelism

The user authorized CPU parallelism inside a seed, subsequently covering all
independent public checks. This changes execution scheduling only. Candidate
sets, numerical parameters, source geometry intervals, sampling and unknown
semantics remain the necessary-local-v2 contract. The d315 serial F04/F08 runs
remain immutable comparison evidence.

## Dependency boundaries

| Work | Scheduling | Reason |
| --- | --- | --- |
| Initial reset, initial relations, physics and profile binding | Precondition | Later claims refer to this exact native model and initial state. |
| Stage predecessor construction and shared target backtracking | Original dependency order | A target candidate changes the geometry used for dependent conditions; joint targets must remain jointly compatible. |
| Source-functional records and precision per condition | Independent jobs after target construction | Each reads the same complete common target configuration. |
| Contact IK, closure and local sweep per grasp candidate | Independent jobs, original-order prefix aggregation | Each uses its own exact integration state, original seed and full collision scene. The first original-order passing candidate wins. |
| Target interval directions | Preserve original order | A complete miss must retain both geometry-backed directions and all candidates. |
| Mechanism checks of separate conditions | Independent stage jobs | Each restores the predecessor state in its own native context. |
| Bounded push process | Original parent context in this version | Full SDK latent state is not represented by MuJoCo integration state. |
| Stage short stability | Once per stage in the original parent context | The parent preserves SDK latent state; all matching conditions reuse the same actual 500 physics steps. |
| Physics steps and bounded controller probe | Serial within its job | Integration and temporal goal history depend on the preceding timestep. |
| Required-check packaging and shared-scene judgment | After evidence joins | No result can claim a prerequisite that has not been measured. |

## Process contract

One persistent pool per seed uses the common global scene/CPU/memory budget.
Each worker opens an original NativeContext once and restores the complete
`mjSTATE_INTEGRATION` for each job. Native model/data, SDK controllers, temporal
trackers and contacts are never shared mutably between processes. Controller
probes retain the existing private controller copies and serial timesteps.
Dynamic probes remain in the original parent context until complete SDK-state
binding is independently established. Worker preparation may cache the original grasp pool/data only for the exact
same integration state and subject in that independently owned context.

`native_candidates.prepare_native_grasp_search` separates source geometry and
native data preparation from `evaluate_native_grasp_candidate`. The latter
keeps every original IK restart, actual closure fraction, bilateral contact and
full-scene collision check. The serial iterator continues to call these same
functions lazily and is available for differential testing.

`local_parallel.handle(context, job, heartbeat)` is the common task handler.
Candidate jobs carry the original candidate, subject/condition, full integration
state, unchanged parameters, morphology and full operation interval. Ordered
aggregation keeps every earlier unsuccessful IK/contact record, the first
contact fallback, and independent key-pose evidence. Speculative later work can
be canceled only after all preceding candidates needed to determine the original
first success have completed. A complete miss exhausts the original pool.

The execution pool belongs to `native_parallel.py`; cross-process resource
leases belong to `scene_budget.py`. There are no nested pools. Budget exhaustion
uses the same handler serially. Worker exceptions/cancellation propagate rather
than becoming physical `pass`, `fail` or `unknown` evidence.

## Validation and measurements

1. Software contracts cover original-order selection, lazy serial behavior,
   failed-IK records, complete-miss fallback, independent IK evidence, all
   conditions and exactly one same-stage hold.
2. Native tests compare the refactored contact search to the immutable d315
   iterator, including an actual bilateral-contact positive and a blocked local
   segment. Worker replay must preserve all original state coordinates.
3. Spawn isolation/resource tests belong to the common executor. Complete fixed
   F04-composition1002 and F08-source1002 diagnostics compare actual judgments,
   required coverage, sample evidence and full-seed wall time. No fast unknown
   is counted as a qualified speedup or a successful environment.

Serial evidence: F04 returned 81.1916s with all 17 required aggregate checks
passing and separately validated 25 per-condition coverage records. F08 returned
891.5653s, including 856.3933s in target-local candidate checking; object sweep,
shared scene and short stability remained unknown. Both are qualified=false.

## Completed fixed-seed differential measurement

The immutable parallel snapshot is
`da3c747134a59ff12ef3e8e50a036b630e3aac44eb3fbe219966d20f59191fd6`.
The F08 source seed1002 diagnostic completed in **307.944035335s**, including
worker initialization, compared with **891.565265108s** for d315: **2.8952x**
observed wall-time ratio. Actual four independent worker processes ran the
original candidates; their state/data and native entry ownership were separate.
The shared candidate stage took 274.660s. Stage dependencies, dynamic push
probes and the once-per-stage short hold retain their original parent-context
execution in this version; complete SDK latent-state transfer is not claimed.

All 17 aggregate judgments match the serial report. More strongly, the seven
per-condition raw measurement dictionaries are exactly equal, including all
stored candidate evidence, original parameters, full operation intervals,
reference states, and the 500 short-hold physics/control/goal samples. Their
seven canonical measurement hashes are identical. Sample counts remain
21 / 17 / 49 / 644 / 2 / 500 / 1 (grasp / hang / key poses / local path / object
sweep / short stability / shared scene). Coverage dictionaries excluding
artifact-reference identities also match exactly. Both use the original build,
config, task, seed and the same numerical/scope profile.

Each claim passes strict validation under its actual measured status. The
object-sweep, shared-scene and short-stability checks remain unknown, so the
admission validator correctly rejects qualification. This is an equivalent-work
performance result, not a qualified environment or proof of complete solvability.

Validation: all 1135 local software tests passed (126 native-dependent skips),
and all three server native differential tests passed with zero skips. The
latter include the frozen contact-search differential and an actual fresh
NativePool/MuJoCo positive and blocked-interval comparison with full integration
state preservation. The complete raw audit is
`.test-temp/f08-da3c-parallel-raw-comparison.json`; the read-only reproduction
script is `.test-temp/compare-f08-parallel-raw.py`.
