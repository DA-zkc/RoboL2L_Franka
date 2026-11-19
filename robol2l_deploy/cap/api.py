"""ASPIRE composition root. Device ownership remains in StationRuntime."""
from dataclasses import replace
from functools import wraps
import inspect
import numpy as np
from cap_harness.api import CapApi
from cap_harness.registry import ToolRegistry
from .. import contracts as c
from ..errors import ApiError, ErrorCode
from ..runtime import OutcomeUnknown, fingerprint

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
        return segmentation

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

    def go_home(self, **kwargs):
        return self._execute(self.runtime.go_home, **kwargs)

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
        from ..providers.perception import configured_providers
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
            'grasp_semantics':'generate_grasps poses are already converted from model grasp frame to configured FR3 Hand TCP, in base. width_m is predicted opening, not a measured object width. The transform is model-derived, not physically commissioned.',
            'physical_motion_for_generated_programs':bool(self.runtime.physical_session and self.runtime.physical_session.permits(self.task_context.task_name)),
            'units':'metres, radians, seconds, quaternion wxyz; named frames; arm primary',
            'motion_speed_guidance':'For station pose planning, MotionStrategy(ik_solver="station", pose_planner="station", time_dilation_factor=s) selects this plan\'s native speed factor. Default/recommended s=0.05; choose lower near contact, with held objects or uncertain geometry, and within the native speed-factor range for clear transfers. Must satisfy the native domain 0<s<=1; no additional project speed cap. Smaller is slower; actual duration is provider-dependent, not a linear task-time guarantee. Check plan.diagnostics.speed_factor and duration_s. Omit strategy to use the configured default. This does not change subsequent plans, gripper speed, controller gains, collision settings or the server limit.',
            'observation_semantics':'The model receives camera RGB images each decision turn. get_observation returns RGB-D arrays, intrinsics, camera poses and robot state. Explicit perception calls share that frozen snapshot; raw masks and retained result references are accepted, and the caller selects which snapshot to use. The agent chooses whether to segment, localize or generate grasps. Planning and gripper operations never trigger perception, build an obstacle model or require a registered target.',
            'step_semantics':'step sends one joint target over the configured control_period_s (default 1/30 s); native FR3 dynamics can reject a target too far for that duration. Use move_to_joints for full native planned moves. Camera capture follows execution; this Python API is not a 1 kHz streaming servo.',
            'home_semantics':'go_home explicitly moves to configured home joints, or the session first measured joints persisted in home.json. It never runs automatically.',
            'execution_semantics':'All 24 public ASPIRE tools are registered. Single-arm dictionary operations use primary. Hand columns execute at change waypoints with blocking dwell, not simultaneous servo timing. Public constructed trajectories use their supplied dt; registration and single-use are not required. plan_motion solves IK and time-parameterizes a native trajectory; collision_checked=False. No software scene, collision or held-object inference blocks dispatch. close_gripper performs native force-contact closing; set_gripper commands opening width. Native ok/is_grasped/width and measured pose are feedback, not independent proof of task success.'}
