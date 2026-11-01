# Actor information boundary

This is the first-version experimental protocol, not a claim of deployment-equivalent sensing or adversarial host isolation.

| Surface | Actor receives | Excluded / qualification |
|---|---|---|
| `get_observation` | Rendered RGB-D, camera calibration and extrinsics, timestamp, robot state, assigned task context | No raw simulator observation dictionary or object state. Camera calibration is idealized simulator-derived information. |
| `get_robot_state` | Joint position/velocity, normalized gripper position, end-effector pose, robot embodiment and joint names | Kinematics/proprioception are idealized measurements; not unknown object poses or contact truth. |
| Perception / geometry | SAM3 masks, depth-derived clouds/localization, grasp proposals and diagnostics | Estimates can be wrong. No simulator object-pose oracle or learned task solution is substituted. |
| IK / planning / control | Public API results, errors, measured robot postconditions, final images and intermediate tool evidence | Native environment, private state and reward are not registered public tools. All native `step` calls pass the durable ledger. |
| Metadata extensions | Task identity, initialization mode/seed, controller bounds, frequency, joint-command and gripper conventions | No BDDL source, hidden goal predicate or task-specific manipulation recipe. |
| Development outcome | One task-success Boolean after a run attempt, separately from program completion | This is explicitly evaluator feedback. No in-program success oracle, reward shaping or predicate internals. It is not held-out evaluation. |
| Debugging | Executed source, diffs, public errors, observations, tool evidence, actual ticks and budget remaining | Raw Recorder files and provider internals remain outside the Actor workspace. |
| Experience | Current Actor's evidence-backed task knowledge; explicitly supplied optional Meta guidance | Initial experience is empty. No historical ASPIRE/RATs policy, skill or training summary is loaded. |

ASPIRE's `StepResult.public_view` and public `ProgramExecutor` tool wrappers remove privileged diagnostics before RPC. RoboL2L separately exports public image/array artifacts and filters sensitive fields. This is an audited API boundary, not a semantic proof that arbitrary future providers cannot leak information. New adapters/providers require the same review.

Offline analysis and CaP use separate disposable `bwrap` processes with no host network, device or credential mounts. Offline analysis can write ordinary Python and use NumPy/SciPy/PIL on its task evidence. CaP calls public tool proxies; the Runner holds the simulator. The native Desktop Actor itself still runs under the shared host account: access restrictions there are instructions and audit, not OS isolation. Neither billing declarations nor this shared-host setup claim perfect semantic bypass prevention.

Reset marks scene-dependent and conditional applicability for revalidation, preserving prior evidence and task-level experience. Frozen validation starts a fresh program namespace, resets the simulator using the declared standard initialization, and includes only the submitted source/helpers/JSON dependencies. It does not reuse previous local variables or unlisted exact scene estimates.

Source review: ASPIRE `api.py`, `runtime.py`, `registry.py`, `contracts.py`, `artifacts.py`, `libero/adapter.py`, `libero/extensions.py`, and the analogous Robosuite interfaces. The reference tree is imported read-only; RoboL2L does not invoke the historical training orchestrator, mandatory sweeps, revision quotas or ablation workflow.
