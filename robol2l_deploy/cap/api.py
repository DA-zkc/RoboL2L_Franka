"""ASPIRE composition root. Device ownership remains in StationRuntime."""
from dataclasses import replace
from functools import wraps
import inspect
import numpy as np
from cap_harness.api import CapApi
from cap_harness.registry import ToolRegistry
from robol2l_deploy.common import contracts as c
from robol2l_deploy.common.errors import ApiError, ErrorCode
from robol2l_deploy.runtime import OutcomeUnknown, fingerprint

CONSTRUCTORS = {name:getattr(c,name) for name in (
    'Pose','MotionStrategy','ArmCommand','RobotAction','Trajectory','SynchronizedTrajectory')}
MOTION = frozenset({'execute_trajectory','set_gripper','step','go_home','move_to_pose',
    'move_to_joints','move_synchronized','set_grippers','open_gripper','close_gripper'})


class StationEnvironment:
    """ASPIRE adapter over the existing owner, with a frozen perception epoch."""
    manages_trajectory_dispatch = True

    def __init__(self, runtime, task_context):
        self.runtime, self.task_context = runtime, task_context
        self.embodiment = runtime.adapter.describe()['embodiment']
        self.experiment_home = None
        self.observation = None
        self.observation_id = None
        self.binding = None

    def refresh(self):
        self.observation = replace(self.runtime.get_observation(), task_context=self.task_context)
        self.observation_id = next(reversed(self.runtime.observations))
        binding = self.runtime.adapter.device_binding() if hasattr(self.runtime.adapter,"device_binding") else self.runtime.adapter.binding()
        self.binding=binding
        return self.observation

    def invalidate(self):
        self.observation = None

    def get_observation(self):
        if self.observation is None:
            return self.refresh()
        return self.observation

    def prepare_projection(self, segmentation, observation):
        # Record the selected camera for provider evidence; accept ASPIRE's raw
        # boolean masks as well as Segmentation objects. Geometry filters depth.
        self.perception_camera_name = next((name for name,camera in observation.cameras.items()
            if segmentation.camera_name in (name,camera.frame)),segmentation.camera_name)
        # Preserve raw sparse masks by default. The optional surface profile
        # rejects edges and isolated depth spikes before projection.
        from robol2l_deploy.dispatch_checks import station_config
        mode = station_config(self.runtime.adapter).get('projection_filter', 'raw')
        if mode == 'raw':
            return segmentation
        if mode != 'surface':
            raise ValueError('unknown_projection_filter')
        from scipy import ndimage
        depth = observation.cameras[self.perception_camera_name].depth_m
        valid = np.isfinite(depth) & (depth > 0)
        interior = ndimage.binary_erosion(segmentation.mask, structure=np.ones((5,5), bool))
        median = ndimage.median_filter(np.where(valid, depth, 0.), size=3)
        consistent = valid & (median > 0) & (np.abs(depth-median) <= .03*median)
        labels, _ = ndimage.label(interior & consistent)
        sizes = np.bincount(labels.ravel())
        keep = (labels != 0) & (sizes[labels] >= 9)
        self.runtime.event('projection_filter', mode=mode, observation_id=self.observation_id,
                           removed_small_component_pixels=int(np.count_nonzero((labels != 0) & ~keep)))
        return replace(segmentation, mask=keep)

    def monitor_snapshot(self):
        return self.runtime.snapshot()

    def get_task_context(self):
        return self.task_context

    def get_robot_state(self):
        return self.runtime.get_robot_state()

    def get_planning_context(self):
        state = self.get_robot_state()
        return c.RobotPlanningContext(self.embodiment,
            'fr3' if self.embodiment == 'franka_fr3' else 'mock', state.joint_names,
            {a:np.eye(4) for a in state.arms}, {a:'fr3_hand_tcp' for a in state.arms})

    def planning_scene_request(self, scene, arm):
        return scene

    def _execute(self, operation, *args, **kwargs):
        try:
            return operation(*args, **kwargs)
        except OutcomeUnknown as error:
            return c.ExecutionResult(False, 0, error=ApiError(ErrorCode.OUTCOME_UNKNOWN,
                error.diagnostics.get('cause_message','outcome_unknown'), recoverable=False,details=error.diagnostics),
                diagnostics=dict(error.diagnostics,outcome='unknown',steps_count_known=False))
        finally:
            self.invalidate()

    def execute_trajectory(self, trajectory):
        return self._execute(self.runtime.execute_trajectory, trajectory)

    def set_gripper(self, position, *, arm='primary'):
        return self._execute(self.runtime.set_gripper, position, arm=arm)

    def close_gripper(self, *, arm='primary'):
        return self._execute(self.runtime.close_gripper, arm=arm)

    def set_grippers(self, positions):
        return self._execute(self.runtime.set_grippers, positions)

    def go_home(self, *, arm='primary'):
        if self.experiment_home is not None:
            return self._execute(self.runtime._go_home, arm=arm, reference=self.experiment_home)
        return self._execute(self.runtime.go_home, arm=arm)

    def step(self, action):
        try:return self.runtime.step(action)
        finally:self.invalidate()


class StationPlanner:
    # This provider generates a native joint trajectory, without an environment model.
    requires_observed_scene = False
    accepts_start_joints = True

    def __init__(self, runtime, environment):
        self.runtime = runtime
        self.environment = environment

    def solve_ik(self, target_pose, robot_state, *, arm='primary'):
        return self.runtime.solve_ik(target_pose, robot_state.joint_positions[arm], arm=arm)

    def plan_to_pose(self, robot_state, target_pose, *, arm='primary', **kwargs):
        options={key:kwargs[key] for key in ('start_joints','interpolation_dt_s','maximum_trajectory_dt_s')
                 if kwargs.get(key) is not None}
        if kwargs.get('time_dilation_factor') is not None:options['speed_factor']=kwargs['time_dilation_factor']
        result=self.runtime.plan_motion(target_pose,arm=arm,**options)
        if not result.ok:return result
        trajectory=replace(result.trajectory,expected_start=robot_state)
        self.runtime.bind_public_plan(result.diagnostics['plan_id'],trajectory)
        return replace(result,trajectory=trajectory)

    def plan_to_joints(self, robot_state, joint_goal, *, arm='primary', **kwargs):
        return self.plan_to_pose(robot_state,joint_goal,arm=arm,**kwargs)

    def plan_synchronized_motion(self, robot_state, targets, **kwargs):
        if set(targets)!={'primary'}:
            return c.SynchronizedPlanResult(False,error=ApiError(ErrorCode.NOT_FOUND,'arm_unavailable'))
        result=self.plan_to_pose(robot_state,targets['primary'],**kwargs)
        if not result.ok:return c.SynchronizedPlanResult(False,error=result.error)
        t=result.trajectory
        trajectory=c.SynchronizedTrajectory({'primary':t.joint_positions},t.dt_s,
            {'primary':t.joint_names},t.planner,t.collision_aware,t.expected_start,embodiment=t.embodiment)
        return c.SynchronizedPlanResult(True,trajectory=trajectory,diagnostics=result.diagnostics)


class PublicAPI:
    """Compatibility facade; all public operations come from the shared CapApi."""
    def __init__(self, runtime, task_context, *, providers=None):
        self.runtime, self.task_context = runtime, task_context
        self.environment = StationEnvironment(runtime, task_context)
        from robol2l_deploy.providers.perception import configured_providers
        self.providers = configured_providers(self.environment) if providers is None else providers
        planner = StationPlanner(runtime, self.environment)
        # Home is captured by Runtime on the first measured state; no constructor I/O.
        self.core = CapApi(self.environment, default_camera='global' if 'global' in runtime.adapter.cameras else next(iter(runtime.adapter.cameras),'global'),
            home_joint_positions={},
            segmentation_provider=self.providers.get('segmentation'),
            grasp_providers=self.providers.get('grasps', {}),
            ik_providers={'station':planner}, integrated_pose_planning_providers={'station':planner},
            trajectory_planning_providers={'interpolation':planner},
            default_motion_strategy=c.MotionStrategy(ik_solver='station', pose_planner='station'))
        self.registry = self.core.register_tools(ToolRegistry())

    @wraps(CapApi.get_observation)
    def get_observation(self, camera_names=None):
        self.environment.refresh()
        return self.core.get_observation(camera_names)

    def tools(self):
        result = {spec.name:spec.function for spec in self.registry.all_specs(public_only=True)}
        result['get_observation'] = self.get_observation
        original = result['plan_motion']
        @wraps(original)
        def registered_plan(*args, **kwargs):
            plan = original(*args, **kwargs)
            if plan.ok:
                key = plan.diagnostics.get('plan_id')
                if key is not None:self.runtime.bind_public_plan(key, plan.trajectory)
            return plan
        result['plan_motion'] = registered_plan
        return result

    def describe(self):
        capabilities=self.runtime.describe()
        reference = self.environment.experiment_home
        if reference is not None:
            capabilities['home'] = reference
            capabilities['initial_position'] = dict(required=True, configured=True, reference=reference)
        # Runtime lists device primitives; the Player also has shared perception
        # and geometry tools. Do not advertise the lower-layer list as its subset.
        capabilities['runtime_operations']=capabilities.pop('supported')
        available=set(self.tools())
        if not self.providers.get('segmentation'):
            available-={'segment_text','segment_points','localize_object'}
        if not self.providers.get('grasps'):available.discard('generate_grasps')
        capabilities['supported']=sorted(available)
        return {'format':'ASPIRE Python; injected functions/types; top-level result; captured print; import math only',
            'tools':{n:str(inspect.signature(f)) for n,f in self.tools().items()},
            'constructors':list(CONSTRUCTORS), 'capabilities':capabilities,
            'perception_providers':self.core.configured_providers,
            'return_contract':{
                'access':'Live return values are typed Python objects, not the JSON dictionaries shown in history. Use attributes for declared object fields (plan.ok, plan.trajectory). diagnostics, metadata, error.details and named-arm/camera collections are read-only mappings: use [key] or .get(key), never dot access to their keys. Diagnostic keys depend on provider and outcome; a missing key is unknown, not zero or success. Do not mutate returned data.',
                'PlanResult':'plan_motion returns PlanResult: ok, trajectory, error, diagnostics. Only use trajectory when plan.ok is True; otherwise inspect plan.error.code/message/recoverable and plan.error.details. Speed and duration are optional diagnostic keys, including on failed plans.',
                'RobotState':'get_robot_state returns RobotState. Read state.joint_positions["primary"], state.joint_velocities["primary"], state.end_effector_poses["primary"], state.gripper_positions["primary"]. There is no state.gripper or state.is_grasped. get_observation returns Observation with .robot_state and .cameras[name].',
                'SegmentationSet':'segment_text/segment_points return SegmentationSet, not a mask. Check segments.ok, then choose an item from segments.segmentations; item.mask is the binary mask and item.score is its score. SegmentationSet has no .mask.',
                'LocalizationResult':'localize_object returns LocalizationResult. Check located.ok before using located.geometry; located.segmentation and located.point_cloud are optional. geometry.pose is the oriented-box pose; geometry.extents are full lengths in the box local XYZ axes, not base-frame XYZ sizes. extents[2] is not necessarily vertical height. ok means the operation succeeded, not that depth or geometry is physically reliable.',
                'GraspSet':'generate_grasps returns GraspSet with .ok, .grasps, .error, .diagnostics. select_grasp returns a GraspCandidate or None; check for None before .pose/.width_m/.score. Candidate metadata is a mapping. See grasp_semantics for TCP/frame and width meaning.',
                'ExecutionResult':'execute_trajectory and gripper commands return ExecutionResult: .ok, .error, .steps_executed, .final_observation (optional), .diagnostics. For FR3 close_gripper, diagnostics may contain native_receipt, a mapping with is_grasped and width_m; missing receipt/fields mean unknown. Other commands/backends can have different receipt layouts. Receipt feedback is not independent proof of task success.',
                'examples':{
                    'plan_speed':'plan.diagnostics.get("speed_factor")',
                    'plan_duration':'plan.diagnostics.get("duration_s")',
                    'joint_positions':'state.joint_positions["primary"]',
                    'gripper_position':'state.gripper_positions["primary"]',
                    'segmentation_mask':'segments.segmentations[0].mask if segments.ok else None',
                    'grasp_confirmed':'execution.diagnostics.get("native_receipt", {}).get("is_grasped")',
                    'grasp_width_m':'execution.diagnostics.get("native_receipt", {}).get("width_m")',
                }},
            'gripper_units':'set_gripper(position), set_grippers({"primary": position}) and RobotState.gripper_positions use normalized opening in [0,1], not metres: 0=closed, 1=open. On the installed FR3 Hand, width_m=position*0.08. GraspCandidate.width_m and native_receipt width_m are metres. open_gripper sets 1; close_gripper performs force-contact closing on FR3; set_gripper(0) is a width command, not that force-contact primitive.',
            'grasp_semantics':'generate_grasps poses are already converted from model grasp frame to configured FR3 Hand TCP, in base. width_m is predicted opening, not a measured object width. The transform is model-derived, not physically commissioned.',
            'physical_motion_for_generated_programs':bool(self.runtime.physical_session and self.runtime.physical_session.permits(self.task_context.task_name)),
            'units':'metres, radians, seconds, quaternion wxyz; named frames; arm primary',
            'motion_speed_guidance':'For station pose planning, MotionStrategy(ik_solver="station", pose_planner="station", time_dilation_factor=s) selects this plan\'s native speed factor. Default/recommended s=0.05; choose lower near contact, with held objects or uncertain geometry, and within the native speed-factor range for clear transfers. Must satisfy the native domain 0<s<=1; no additional project speed cap. Smaller is slower; actual duration is provider-dependent, not a linear task-time guarantee. Read plan.diagnostics.get("speed_factor") and plan.diagnostics.get("duration_s"); missing values mean unknown. Omit strategy to use the configured default. This does not change subsequent plans, gripper speed, controller gains, collision settings or the server limit.',
            'observation_semantics':'The model receives camera RGB images each decision turn. get_observation returns RGB-D arrays, intrinsics, camera poses and robot state. Explicit perception calls share that frozen snapshot; raw masks and retained result references are accepted, and the caller selects which snapshot to use. The agent chooses whether to segment, localize or generate grasps. Planning and gripper operations never trigger perception, build an obstacle model or require a registered target.',
            'step_semantics':'step sends one joint target over the configured control_period_s (default 1/30 s); native FR3 dynamics can reject a target too far for that duration. Use move_to_joints for full native planned moves. Camera capture follows execution; this Python API is not a 1 kHz streaming servo.',
            'home_semantics':'go_home uses the frozen arm position of this experiment.' if self.environment.experiment_home is not None else 'go_home explicitly moves to the station fixed initial position when configured; a missing fixed reference is an error. Legacy/mock stations use configured or first measured session joints. It never runs automatically.',
            'execution_semantics':'All 24 public ASPIRE tools are registered. Single-arm dictionary operations use primary. Hand columns execute at change waypoints with blocking dwell, not simultaneous servo timing. Public constructed trajectories use their supplied dt; replan after pause, dispatch, binding or start-state changes. Check collision_coverage. Environment and held objects are not checked. close_gripper performs native force-contact closing; set_gripper commands normalized opening (see gripper_units). Native ok/is_grasped/width and measured pose are feedback, not independent proof of task success.'}
