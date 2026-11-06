# Public robot API contract

This is the RoboL2L-owned interface reference for the supplied runtime. It specifies
available operations and data, without task demonstrations or a task-solving procedure.
Only the selected benchmark's extensions are injected. Host lifecycle, provider
implementations, native simulator objects, rewards and success predicates are not
program interfaces. Do not inspect implementation files to obtain task information.

Provenance: observed ASPIRE checkout HEAD
`510b4ff8232e8f0626a50f9e8a6e7680fb042ca2`.
API inventory source SHA-256:
`7fa193e38194dfb6849999d4419abf3d9953ce87b1bde20d3b906e56a095f3f4`.
Public data-type source SHA-256:
`5afec874da32bd7464180d81eb824eb0b65d28460d05c0f172e186023b8d21df`.
These identifiers document provenance; they do not authorise additional source reads.

## Program and data model

Programs may use `import math` without aliasing; no other imports, filesystem or
network access are available. Tools and the six constructors below are injected.
Use ordinary Python lists, tuples and dictionaries for inputs. Returned arrays and
mappings are read-only. Public objects expose attributes; they are not dictionaries
unless a field is explicitly described as a mapping. Assign a top-level `result`
for the public program result. `print` output is recorded.

Positions and extents use metres, joint angles use radians, timestamps and periods
use seconds, and quaternion components are ordered **w, x, y, z**. Every Cartesian
quantity has a named frame. A frame label describes its coordinates; changing a
label does not transform the coordinates.

## Observation and perception

These calls do not advance environment control time.

| Signature | Return | Semantics |
| --- | --- | --- |
| `get_task_context()` | `TaskContext` | Authoritative current task identity and natural-language instruction. |
| `get_observation(camera_names=None)` | `Observation` | Public calibrated cameras and robot state; optionally filter camera names. |
| `get_robot_state()` | `RobotState` | Current public joint, gripper, end-effector, frame and timestamp state. |
| `segment_text(camera_name, text)` | `SegmentationSet` | Text-prompt segmentation in one current camera image. |
| `segment_points(camera_name, points_px)` | `SegmentationSet` | Segmentation from an N-by-2 sequence of image coordinates; point labels are not exposed. |
| `mask_to_point_cloud(mask, camera_name, target_frame="robot_base")` | `PointCloud` | Project a depth mask into the requested frame. The default frame is specific to LIBERO. |
| `crop_point_cloud(point_cloud, lower_xyz, upper_xyz)` | `PointCloud` | Keep points within inclusive XYZ bounds in the cloud's frame; retain aligned colors. |
| `estimate_geometry(point_cloud)` | `ObjectGeometry` | Estimated oriented bounding box: pose, XYZ extents and point count. |
| `generate_grasps(camera_name, mask, backend="contact-graspnet", max_candidates=5)` | `GraspSet` | Up to the requested number of framed candidates from the configured backend. |
| `select_grasp(grasps, strategy="top_down")` | `GraspCandidate` or `None` | Select from a successful grasp set; strategies are `top_down` and `highest_score`. |
| `localize_object(query, *, camera_name=None, target_frame=None)` | `LocalizationResult` | Compose text segmentation, depth projection and geometry estimation. Defaults are the benchmark's wide camera and robot base frame. |

## Planning and control

Planning does not advance control time. Execution calls can move the robot and
consume simulator steps. A successful API call does not assert task success.

| Signature | Return | Control-time behavior |
| --- | --- | --- |
| `solve_ik(target_pose, seed_joints=None, *, arm="primary", backend=None)` | `IKResult` | No steps; `None` selects the benchmark's configured default IK backend. |
| `plan_motion(goal, start_joints=None, *, arm="primary", strategy=None)` | `PlanResult` | No steps; goal is a Cartesian pose or joint target. |
| `plan_synchronized_motion(targets, strategy=None)` | `SynchronizedPlanResult` | No steps; targets must cover every arm in the embodiment. |
| `step(action)` | `StepResult` | One control tick using a `RobotAction`. |
| `execute_trajectory(trajectory, stop_on_termination=True)` | `ExecutionResult` | Multiple ticks; accepts single-arm or synchronized trajectories. `False` is unsupported. |
| `move_to_joints(target, tolerance=0.01, max_steps=120, *, arm="primary")` | `ExecutionResult` | Servo to absolute joint targets until convergence or the step cap. |
| `move_to_pose(target_pose, tolerance=0.01, max_steps=120, *, arm="primary", strategy=None)` | `ExecutionResult` | Plan, execute and verify a framed Cartesian target. |
| `move_synchronized(targets, tolerance=0.01, max_steps=120, strategy=None)` | `ExecutionResult` | Plan, execute and verify targets for every arm. |
| `set_gripper(position, *, arm="primary")` | `ExecutionResult` | Multiple ticks; normalized target with 0 closed and 1 open. |
| `set_grippers(positions)` | `ExecutionResult` | One tick; mapping from every arm to its normalized gripper target. |
| `open_gripper(*, arm="primary")` | `ExecutionResult` | Multiple ticks; normalized open target. |
| `close_gripper(*, arm="primary")` | `ExecutionResult` | Multiple ticks; contact-aware completion when the adapter supports it. |
| `go_home(*, arm="primary")` | `ExecutionResult` | Servo to the configured or captured home joints, with the runtime's bounded internal retries. |

`max_steps` is a limit, not a convergence guarantee. `move_to_pose` also caps the
planned waypoint count: exceeding the cap returns an error without execution.
LIBERO, Robosuite and RoboCasa grippers accept only 0.0 or 1.0 through
`set_gripper`; intermediate targets return `unsupported`. Their actuator commands
are velocity-based. YAM uses position targets and accepts intermediate values.

On LIBERO and Robosuite, the default strategy uses PyRoki IK and joint interpolation.
Interpolation, `move_to_joints` and `go_home` do not perform collision-aware planning.
The `curobo` trajectory backend and `curobo-integrated` pose backend provide planning
when configured. BEHAVIOR defaults to cuRobo; PyRoki is unavailable there. An
unavailable requested backend returns a typed failure, without implicit fallback.

## Injected constructors

Only these six types are available for direct construction:

```text
Pose(position, quaternion_wxyz, frame)
MotionStrategy(ik_solver="pyroki", trajectory_planner="interpolation",
               pose_planner="composed", time_dilation_factor=None,
               interpolation_dt_s=None, maximum_trajectory_dt_s=None)
ArmCommand(mode, target, gripper_position=None, embodiment="robosuite")
RobotAction(arms)
Trajectory(joint_positions, dt_s, joint_names, planner, collision_aware,
           expected_start, arm="primary", gripper_positions=None,
           embodiment="robosuite")
SynchronizedTrajectory(joint_positions, dt_s, joint_names, planner,
                       collision_aware, expected_start,
                       gripper_positions=None, embodiment="robosuite")
```

- `Pose.position` has three finite values and `quaternion_wxyz` has four values
  with unit norm. `Pose.position_m` aliases `position`.
- `MotionStrategy.ik_solver` permits `pyroki`, `curobo`, `mink`;
  `trajectory_planner` permits `interpolation`, `curobo`; `pose_planner` permits
  `composed`, `curobo-integrated`. Availability depends on the configured runtime.
- `ArmCommand.mode` is `joint_position`; `target` must match the embodiment's
  joint dimension. `RobotAction.arms` maps arm names to `ArmCommand` objects.
- Every hand-built `ArmCommand`, `Trajectory` and `SynchronizedTrajectory` must
  explicitly pass `embodiment=get_robot_state().embodiment`. The constructor's
  default is not correct for every benchmark, and the Player lint requires the
  explicit argument.
- A `Trajectory` contains a nonempty waypoint-by-joint matrix, positive `dt_s`,
  matching joint names, planner identity, collision-awareness flag and the measured
  `RobotState` used as `expected_start`. Optional gripper positions have one value
  per waypoint. A synchronized trajectory uses per-arm mappings with equal waypoint
  counts. Plans are bound to their expected start state.

Cartesian motion accepts a `Pose` or a mapping containing `position`, `frame`, and
exactly one of `quaternion_wxyz` or `rpy_deg`. The latter is roll/pitch/yaw in
degrees with fixed-axis XYZ convention, `R = Rz(yaw) @ Ry(pitch) @ Rx(roll)`.
Both forms specify an absolute orientation in the named frame. Returned poses use
`quaternion_wxyz`. Ambiguous, nonfinite or malformed pose inputs are rejected.

## Returned public attributes

| Object | Public attributes |
| --- | --- |
| `TaskContext` | `suite`, `task_id`, `task_name`, `language`, `family`, `metadata` mapping. `language` defines the actual goal. |
| `Observation` | `cameras` mapping, `robot_state`, optional `task_context`, `timestamp_s`. |
| `CameraObservation` | `rgb` H-by-W-by-3 array, `depth_m` H-by-W array, 3-by-3 `intrinsics`, `frame`, `camera_pose`, `timestamp_s`. |
| `RobotState` | `joint_positions`, `joint_velocities`, `end_effector_poses`, `gripper_positions`, `joint_names` are **mappings keyed by arm name**, including single-arm robots. Also `arms`, `base_frame`, `timestamp_s`, `embodiment`. |
| `SegmentationSet` | `ok`, `segmentations` sequence, `error`, `diagnostics`. Each `Segmentation` has `mask`, `label`, `score`, `camera_name`, `frame`, optional `box_xyxy`. |
| `PointCloud` | `points` N-by-3 array, `frame`, optional aligned `colors`. |
| `ObjectGeometry` | `pose`, positive three-element `extents`, optional `point_count`; `frame` equals `pose.frame`. |
| `GraspSet` | `ok`, `grasps` sequence, `error`, `diagnostics`. |
| `GraspCandidate` | `pose`, `score`, `width_m`, `approach_distance_m`, `metadata`; `frame` equals `pose.frame`. |
| `LocalizationResult` | `ok`, optional `geometry`, `segmentation`, `point_cloud`, `error`, `diagnostics`. Successful localization carries `geometry`. |
| `IKResult` | `ok`, optional `joint_positions`, `arm`, `embodiment`, `error`, `diagnostics`. |
| `PlanResult` / `SynchronizedPlanResult` | `ok`, optional `trajectory`, `error`, `diagnostics`. |
| `StepResult` | `ok`, optional `observation`, `terminated`, `truncated`, `error`, public `diagnostics`. |
| `ExecutionResult` | `ok`, `steps_executed`, `status`, optional `final_observation`, `terminated`, `truncated`, `error`, `final_errors` mapping, public `diagnostics`. |

Recoverable failed calls have `ok=False` and a typed `error`; optional result data
may be absent. Execution status values include `success`, `terminated`, `truncated`,
`timeout`, `cancelled`, `stale_plan`, `planner_failed`, `controller_failed`,
`invalid_request`, `unsupported`, `failed`. Public results do not expose reward,
benchmark-success values or sensitive nested diagnostics. Final task success is
reported separately in the episode artifacts.

## Benchmark-specific public metadata and operations

| Benchmark | Arms | Base frame | Cameras / control frequency |
| --- | --- | --- | --- |
| LIBERO-Pro | `primary` | `robot_base` | `agentview`, `robot0_eye_in_hand`; 20 Hz. |
| Robosuite | `primary`, optionally `secondary` | `robot0_base` | Agent view and per-robot eye-in-hand cameras; 20 Hz. |
| BEHAVIOR-1K | `primary` (left), `secondary` (right) | `odom` | `head`, `left_wrist`, `right_wrist`; 30 Hz. |

`libero.get_task_metadata()` returns public task identity, family, language, seed,
suite, and initial-state selection metadata. `libero.get_controller_metadata()`
reports arms, cameras, action dimensions and bounds, frequency/period, controller,
gripper and joint-command semantics, and action modes.

`robosuite.get_task_metadata()` returns public task identity, arms, camera names,
environment, robots, family and language. `robosuite.get_controller_metadata()`
reports arms, base frame, cameras, action bounds, controller, frequency/period,
action modes and `controllable_gripper_arms`; some embodiments have fixed tools.

`behavior.get_task_metadata()` reports public task/activity/instance identity,
scene model, arms, cameras, family, language and support/target prompts.
`behavior.get_controller_metadata()` includes public base pose in `odom`, arms,
cameras, controllable grippers, controller, frequency/period and torso joint limits.
Only BEHAVIOR injects these additional operations:

| Signature | Return / meaning |
| --- | --- |
| `behavior.get_base_pose()` | Base `(x, y, yaw)` in `odom`. |
| `behavior.navigate_to_pose(x, y, yaw, *, planner="curobo", tolerance_m=0.05, tolerance_rad=0.1, max_steps=1500)` | `ExecutionResult`; move the base using collision-aware `curobo` or direct `servo`. |
| `behavior.move_torso(target, *, tolerance=0.01, max_steps=300)` | `ExecutionResult`; four torso joint targets in radians. |
| `behavior.reset_torso()` | `ExecutionResult`; move the torso to its reset pose. |
| `behavior.plan_standoff_pose(support_cloud, object_cloud, standoff_m=0.3)` | Pure geometric `(x, y, yaw)` in `odom` at the support's nearest edge, facing the object. |
| `behavior.plan_approach_pose(object_cloud, distance_m=0.7)` | Pure geometric `(x, y, yaw)` in `odom` offset along the current line of sight. |
| `behavior.base_pose_is_free(x, y)` | Whether the base footprint fits according to the traversability map; true when no map exists. |

Metadata mappings are read-only and benchmark-specific. Describing an extension
does not make it available in a different benchmark. Public metadata does not
authorise native state, asset, source, reward or success-predicate inspection.
