"""Single station owner. Adapters alone touch devices; no generated code runs here."""
from contextlib import contextmanager
from robol2l_deploy import dispatch_checks as checks
from dataclasses import fields, is_dataclass, replace
from collections.abc import Mapping
from enum import Enum
from pathlib import Path
import hashlib
import json
import os
import threading
import time
from uuid import uuid4
import numpy as np
from robol2l_deploy.common.contracts import ExecutionResult, PlanResult, IKResult, Pose, Trajectory, SynchronizedTrajectory
from robol2l_deploy.common.errors import ApiError, ErrorCode
from robol2l_deploy.execution_feedback import stops_runtime, feedback, execution_value, endpoint_accuracy, motion_not_started


def public(value):
    if isinstance(value,ApiError):
        from robol2l_deploy.localization import chinese_error
        return dict(code=value.code.value,message=value.message,message_zh=chinese_error(value.message,value.details),recoverable=value.recoverable,details=public(value.details))
    if is_dataclass(value): return {f.name: public(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, Mapping):
        result = {str(k): public(v) for k, v in value.items()}
        if 'code' in result and isinstance(result.get('message'),str):
            from robol2l_deploy.localization import chinese_error
            result['message_zh'] = chinese_error(result['message'], result.get('details'))
        return result
    if isinstance(value, np.ndarray): return value.tolist()
    if isinstance(value, np.generic): return value.item()
    if isinstance(value, Enum): return value.value
    if isinstance(value, (tuple, list)): return [public(v) for v in value]
    return value


def fingerprint(value):
    return hashlib.sha256(json.dumps(public(value), sort_keys=True, allow_nan=False).encode()).hexdigest()


def failure(code, message):
    return ExecutionResult(False, 0, error=ApiError(code, message))


class OutcomeUnknown(RuntimeError):
    """A dispatch occurred but no trustworthy terminal receipt is available."""
    def __init__(self, message, *, diagnostics=None):
        super().__init__(message)
        self.diagnostics = diagnostics or {}


class StationRuntime:
    def __init__(self, adapter, directory, *, allow_motion=False, initial_position_path=None):
        self.adapter = adapter
        self.directory = Path(directory); self.directory.mkdir(parents=True, exist_ok=True)
        self.allow_motion = allow_motion
        self.physical_session = None
        self.paused = False; self.faulted = False; self.closed = False
        self.pause_epoch = 0
        self.motion_dispatch_count = 0
        self.connection = dict(status='not_connected', robot_state=None, cameras={})
        self.last_execution = None
        from robol2l_deploy.platforms.franka.initial_position import InitialPositionStore
        cfg = getattr(getattr(adapter, 'sdk', None), 'cfg', {})
        configured_initial = cfg.get('initial_position_file')
        if initial_position_path is None and configured_initial:
            initial_position_path = Path(cfg['config_path']).parent / configured_initial
        self.initial_position_store = (InitialPositionStore(initial_position_path,
            getattr(adapter, 'workcell_identity', None) or
            {key:cfg.get(key) for key in ('station', 'robot_ip', 'robot_model')}, adapter.synthetic)
            if initial_position_path is not None else None)
        self.home_path = self.directory / "home.json"
        self.home = json.loads(self.home_path.read_text()) if self.home_path.exists() and self.initial_position_store is None else None
        self.expired_plans = set()
        self.plan_epoch = 0
        self.plans = {}; self.observations = {}; self.jobs = {}
        self._gate = threading.Lock(); self._mutex = threading.RLock(); self._local = threading.local()
        path = self.directory / 'jobs.json'
        if path.exists():
            self.jobs = json.loads(path.read_text())
            for job in self.jobs.values():
                if job['status'] in ('running', 'accepted'):
                    job['status'] = 'outcome_unknown' if job.get('dispatch') == 'sent' else 'interrupted'
                if job['status'] == 'outcome_unknown' or (job.get('dispatch')=='sent' and stops_runtime(job.get('result',{}))): self.faulted = True
        # CaP invokes the same dispatch path without an HTTP job. Its journal
        # must also latch failures or an interrupted dispatch across restart.
        journal=self.directory/'events.jsonl'
        last_unknown_details={}
        if journal.exists():
            pending=False
            for line in journal.read_text().splitlines():
                try:event=json.loads(line)
                except ValueError:
                    self.faulted=True;continue
                if event['kind']=='dispatch':pending=True;last_unknown_details={}
                elif event['kind']=='execution':
                    pending=False;self.faulted|=stops_runtime(event['result'])
                    self.last_execution=feedback(event['result'])
                elif event['kind']=='outcome_unknown':
                    pending=False;self.faulted|=not motion_not_started(event.get('diagnostics',{}))
                    last_unknown_details=event.get('diagnostics',{})
                    self.last_execution=dict(accuracy=None,warning_only=False,can_continue=False,error='outcome_unknown')
                elif event['kind']=='fault_acknowledged':
                    # A human read the station idle and error free and cleared the
                    # latch. Replay must not resurrect the fault they acknowledged;
                    # anything that fails afterwards latches again on its own.
                    pending=False;self.faulted=False
            self.faulted|=pending
        # Older receipts retain their original verdict. Add a read-only view of
        # their measured deviations from the archived plan, without rewriting evidence.
        for job in reversed(list(self.jobs.values())):
            if job.get('dispatch')!='sent':continue
            if not job.get('result'):
                self.last_execution=dict(accuracy=None,warning_only=False,can_continue=False,error=job.get('error','outcome_unknown'))
                break
            result=job['result'];execution=execution_value(result)
            self.last_execution=feedback(execution)
            if self.last_execution['accuracy'] is None:
                plan_id=result.get('plan',{}).get('diagnostics',{}).get('plan_id')
                if isinstance(plan_id,str) and len(plan_id)==32 and all(c in '0123456789abcdef' for c in plan_id):
                    try:
                        plan=json.loads((self.directory/('plan-'+plan_id)/'plan.json').read_text())
                        receipt=execution['diagnostics']['native_receipt']
                        self.last_execution['accuracy']=endpoint_accuracy(plan['trajectory']['joint_positions'][-1],plan['payload']['target_pose'],receipt)
                    except (OSError,ValueError,KeyError,TypeError):pass
            self.last_execution['job_id']=job['id']
            break
        if last_unknown_details and self.last_execution:
            # Enrich the displayed legacy failure from its journal; keep the
            # original job and receipt unchanged.
            from robol2l_deploy.localization import chinese_error
            message=last_unknown_details.get('cause_message','outcome_unknown')
            self.last_execution.update(error=message,error_zh=chinese_error(message),diagnostics=last_unknown_details)
            if motion_not_started(last_unknown_details):
                self.last_execution.update(accuracy=None,can_continue=not self.faulted,result_ok=False)
        self._live_jobs = {}
        self._previous_execution = self.last_execution
        self.experiment_scope = None
        self.job_generation = 0
        self._persist()
        configuration = self.adapter.configuration() if hasattr(self.adapter,'configuration') else self.adapter.describe()
        self.event('session_open', capabilities=self.describe(), configuration_binding=self.adapter.binding(), configuration=configuration)

    def _persist(self):
        with self._mutex:
            path = self.directory / 'jobs.json'; temporary = path.with_suffix('.tmp')
            with temporary.open('w') as stream:
                json.dump(self.jobs, stream, allow_nan=False); stream.flush(); os.fsync(stream.fileno())
            temporary.replace(path)

    def event(self, kind, **data):
        audit = getattr(self._local, 'attempt_audit', None)
        if audit is not None:
            try:
                audit.event(kind, data)
            except Exception:
                audit.blockers.add('motion_audit_unavailable')
        with self._mutex:
            with (self.directory / 'events.jsonl').open('a') as stream:
                stream.write(json.dumps(public(dict(kind=kind, timestamp_s=time.time(), **data)), allow_nan=False)+'\n')
                stream.flush(); os.fsync(stream.fileno())

    @contextmanager
    def lease(self):
        nested = getattr(self._local, 'owner', False)
        if not nested and not self._gate.acquire(False): raise ApiError(ErrorCode.SAFETY_INTERLOCK, 'station_busy')
        if not nested: self._local.owner = True
        try:
            if self.closed: raise ApiError(ErrorCode.SAFETY_INTERLOCK, 'station_closed')
            yield
        finally:
            if not nested:
                self._local.owner = False
                self._gate.release()

    @contextmanager
    def program_lease(self):
        """Reserve one program while allowing its own typed calls to reuse the lease."""
        if getattr(self._local, 'owner', False):
            raise ApiError(ErrorCode.SAFETY_INTERLOCK, 'nested_program_not_allowed')
        with self.lease():
            self._local.owner = True
            try:
                yield
            finally:
                self._local.owner = False

    def describe(self):
        return dict(self.adapter.describe(), motion_enabled=self.allow_motion, paused=self.paused,
                    collision_coverage=checks.collision(self.adapter), start_check=checks.limits(self.adapter),
                    physical_session=self.physical_session.describe() if self.physical_session else None,
                    faulted=self.faulted, busy=self._gate.locked(),
                    endpoint_accuracy_policy='report_deviation_without_latching_when_motion_completed_idle_error_free',
                    supported=['get_robot_state','get_observation','solve_ik','plan_motion','plan_synchronized_motion',
                        'execute_trajectory','set_gripper','set_grippers','open_gripper','close_gripper',
                        'step','go_home','move_to_pose','move_to_joints','move_synchronized'],
                    home=self.home, initial_position=self.initial_position_status(), control_period_s=self.control_period_s,
                    execution_requirements='motion enabled, not paused, no unresolved device failure',
                    trajectory_gripper_timing='blocking hand commands at change waypoints; adds dwell to arm timing')

    @contextmanager
    def audit_attempt(self, audit):
        previous = getattr(self._local, 'attempt_audit', None)
        self._local.attempt_audit = audit
        try:
            yield audit
        finally:
            self._local.attempt_audit = previous

    @contextmanager
    def monitor_attempt_motion(self):
        from robol2l_deploy.platforms.franka.motion_evidence import MotionEvidence
        previous = getattr(self._local, 'motion_evidence', None)
        evidence = MotionEvidence(self.motion_dispatch_count)
        self._local.motion_evidence = evidence
        try:
            yield evidence
        finally:
            self._local.motion_evidence = previous

    def _observe_motion(self, state):
        audit = getattr(self._local, 'attempt_audit', None)
        if audit is not None:
            audit.observe(state)
        evidence = getattr(self._local, 'motion_evidence', None)
        if evidence is not None:
            evidence.observe(state)

    def read_experiment_start_state(self):
        """Fresh telemetry before a new experiment is registered or any reset is authorized."""
        with self.lease():
            return self._read_with_reconnect(self.get_robot_state)

    def _read_with_reconnect(self, read):
        """Retry only a read, before authorizing or recording any dispatch."""
        try:
            return read()
        except Exception as error:
            driver = getattr(self.adapter, 'driver', None)
            network = isinstance(error, (ConnectionError, TimeoutError)) or any(
                s in str(error) for s in ('Net Exception', 'NetworkException', 'Connection reset', 'Broken pipe'))
            if driver is None or not network or isinstance(error, (OutcomeUnknown, ApiError)):
                raise
            self.event('experiment_start_read_reconnect', motion_replayed=False, error_type=type(error).__name__)
            driver.close()
            self.invalidate_plans()
            if hasattr(self, '_motion_api'):
                self._motion_api.environment.invalidate()
            return read()

    def manual_hand_width(self, position):
        """A human width request owns this lease only. Never clear the arm latch."""
        if type(position) not in (int, float) or not 0 <= position <= 1:
            raise ValueError('invalid_gripper_position')
        with self.lease():
            epoch = self.pause_epoch
            if self.paused:
                raise ValueError('station_paused')
            driver = getattr(self.adapter, 'driver', None)
            if driver is not None and hasattr(self.adapter, 'manual_hand_preflight'):
                self._read_with_reconnect(self.adapter.manual_hand_preflight)
            elif self.adapter.synthetic:
                reason = self.adapter.check_gripper(position)
                if reason: raise ValueError(reason)
            else:
                raise ValueError('manual_gripper_not_supported')
            if self.paused or self.closed or epoch != self.pause_epoch:
                raise ValueError('station_paused')
            if driver is not None: driver.allow_motion = True
            try:
                return self._dispatch('set_gripper', lambda: self.adapter.set_gripper(position),
                                      manual_hand=True)
            finally:
                if driver is not None: driver.allow_motion = self.allow_motion

    def get_robot_state(self):
        with self.lease():
            try:
                state = self.adapter.get_robot_state()
            except Exception as error:
                self._observe_motion(None)  # Missing telemetry invalidates no-reset evidence.
                self.connection.update(status='error', error=str(error), robot_state=None, checked_at_s=None,
                    error_details=public(error) if isinstance(error,ApiError) else None)
                raise
            self.connection.update(status='state_read', error=None, error_details=None,
                robot_state=public(state), checked_at_s=time.time())
            self._capture_home(state)
            self._observe_motion(state)
            return state

    def get_observation(self, camera_names=None):
        with self.lease():
            self.connection.update(status='connecting', error=None)
            try:
                obs = self.adapter.get_observation(camera_names)
            except Exception as error:
                self._observe_motion(None)
                self.connection.update(status='error', error=str(error), robot_state=None, checked_at_s=None,
                                       error_details=public(error) if isinstance(error, ApiError) else None, camera_failure=None)
                from robol2l_deploy.cameras import CameraUnavailable
                if isinstance(error,CameraUnavailable):
                    self.connection['camera_failure']=error.details()
                    self.event('camera_observation_failed',**error.details())
                raise
            self._observe_motion(obs.robot_state)
            self._capture_home(obs.robot_state)
            key = uuid4().hex
            folder = self.directory / ('observation-'+key); folder.mkdir()
            for name, camera in obs.cameras.items():
                # Camera names are metadata, never paths.
                index = list(obs.cameras).index(name)
                np.savez_compressed(folder / f'camera-{index}.npz', rgb=camera.rgb, depth_m=camera.depth_m, intrinsics=camera.intrinsics)
            metadata = {f.name:public(getattr(obs,f.name)) for f in fields(obs) if f.name!='cameras'}
            metadata['cameras']={name:{f.name:public(getattr(camera,f.name)) for f in fields(camera) if f.name not in ('rgb','depth_m')}
                                 for name,camera in obs.cameras.items()}
            metadata['device_binding'] = self.adapter.device_binding() if hasattr(self.adapter,'device_binding') else self.adapter.binding()
            if getattr(self.adapter,'raw',None) is not None:
                metadata['raw_robot_state'] = public(self.adapter.raw)
            if hasattr(self.adapter,'observation_diagnostics'):
                metadata['measurement_diagnostics']=public(self.adapter.observation_diagnostics)
            (folder/'metadata.json').write_text(json.dumps(metadata))
            self.observations[key] = (time.monotonic(), obs, self.adapter.binding())
            self.event('observation', observation_id=key, artifact=folder.name)
            self.connection.update(status='observation_read', error=None,error_details=None,camera_failure=None,
                robot_state=public(obs.robot_state), checked_at_s=time.time(), observation_id=key,
                cameras={name:dict(rgb_shape=list(cam.rgb.shape), depth_shape=list(cam.depth_m.shape),
                    valid_depth_fraction=float(np.mean(cam.depth_m>0))) for name,cam in obs.cameras.items()})
            return obs

    def solve_ik(self, target_pose, seed_joints=None, *, arm='primary', backend=None):
        if arm != 'primary' or backend not in (None,'station'):
            return IKResult(False, error=ApiError(ErrorCode.UNSUPPORTED, 'backend_or_arm_unavailable'))
        with self.lease(): return self.adapter.solve_ik(target_pose, seed_joints)

    def plan_motion(self, goal, start_joints=None, *, arm='primary', strategy=None, speed_factor=None,
                    interpolation_dt_s=None, maximum_trajectory_dt_s=None):
        if arm != 'primary':
            return PlanResult(False, error=ApiError(ErrorCode.NOT_FOUND, 'arm_unavailable'))
        if strategy is not None:
            return self._public_tools()['plan_motion'](goal,start_joints,arm=arm,strategy=strategy)
        with self.lease():
            try:
                planning_epoch = self.plan_epoch
                before = self.adapter.binding()
                options={k:v for k,v in dict(speed_factor=speed_factor,start_joints=start_joints,
                    interpolation_dt_s=interpolation_dt_s,maximum_trajectory_dt_s=maximum_trajectory_dt_s).items() if v is not None}
                trajectory, payload = self.adapter.plan_motion(goal,**options)
                key = uuid4().hex
                if planning_epoch != self.plan_epoch or before != self.adapter.binding():
                    raise ValueError('station_changed_during_planning')
                self.plans[key] = dict(trajectory=trajectory, payload=payload, binding=before,
                                       epoch=self.plan_epoch, digest=fingerprint(trajectory), created=time.monotonic())
                self.event('plan', plan_id=key, trajectory=trajectory, binding=before)
                folder=self.directory/('plan-'+key);folder.mkdir()
                (folder/'plan.json').write_text(json.dumps(public(dict(trajectory=trajectory,payload=payload,binding=before)),allow_nan=False))
                preview=[]
                if hasattr(self.adapter, 'preview_xyz'):
                    preview=self.adapter.preview_xyz(trajectory)
                    # The visual preview is decimated across the complete curve;
                    # the public Trajectory and native execution retain every sample.
                    if len(preview)>60:
                        preview=[preview[i] for i in np.linspace(0,len(preview)-1,60,dtype=int)]
                return PlanResult(True, trajectory=trajectory, diagnostics={'plan_id':key, 'backend':trajectory.planner,'collision_coverage':checks.collision(self.adapter,payload),'preview_xyz':preview,
                    **({k:payload[k] for k in ('speed_factor','max_speed_factor','duration_s','collision_checked','collision_scope','automatic_scene','fk_position_residual_m','fk_rotation_residual_rad','path_position_residual_m','path_rotation_residual_rad') if k in payload}
                       if isinstance(payload,dict) else {})})
            except (ApiError, ValueError) as error:
                if not isinstance(error,ApiError):
                    error=ApiError(ErrorCode.PLANNING_FAILED,str(error),details=getattr(error,'details',{}))
                self.event('planning_rejected',error=error,goal=goal,dispatch='not_sent')
                return PlanResult(False,error=error)

    def bind_public_plan(self, plan_id, trajectory):
        """Bind the upstream API's final typed trajectory to its native payload."""
        with self.lease():
            plan = self.plans[plan_id]
            old = plan['trajectory']
            if not np.array_equal(old.joint_positions, trajectory.joint_positions) or old.dt_s != trajectory.dt_s:
                return  # Cache miss: execution will prepare the caller's actual curve.
            plan.update(trajectory=trajectory, digest=fingerprint(trajectory))
            path=self.directory/('plan-'+plan_id)/'plan.json'
            path.write_text(json.dumps(public(dict(trajectory=trajectory,payload=plan['payload'],binding=plan['binding'])),allow_nan=False))
            self.event('public_plan_bound', plan_id=plan_id, trajectory=trajectory)

    @contextmanager
    def dispatch_boundary(self, stopped):
        """Apply this experiment's cancellation to every dispatch in this worker."""
        previous = getattr(self._local, 'dispatch_stopped', None)
        self._local.dispatch_stopped = stopped
        try:
            yield
        finally:
            self._local.dispatch_stopped = previous

    def _dispatch(self, operation, function, *, manual_hand=False, coverage=None, epoch=None):
        stopped = getattr(self._local, 'dispatch_stopped', None)
        if stopped and stopped():
            return failure(ErrorCode.SAFETY_INTERLOCK, 'experiment_dispatch_stopped')
        if manual_hand and operation != 'set_gripper': raise ValueError('invalid_manual_hand_operation')
        if self.paused or self.closed or (not manual_hand and (not self.allow_motion or self.faulted)):
            return failure(ErrorCode.SAFETY_INTERLOCK, 'motion_disabled_paused_or_faulted')
        if getattr(self.adapter, 'workcell_identity', None) is not None:
            try:
                self.adapter.check_workcell()
            except (ValueError, OSError, KeyError, TypeError) as exc:
                return failure(ErrorCode.SAFETY_INTERLOCK, 'workcell_changed: ' + str(exc))
        if epoch is not None and epoch != self.plan_epoch:
            return self._reject_start('control_epoch_changed')
        if self.physical_session and not manual_hand:
            if not self.physical_session.permits(self.physical_session.task_name):return failure(ErrorCode.SAFETY_INTERLOCK,'physical_session_expired')
            self.physical_session.dispatches+=1
        self.motion_dispatch_count += 1
        job = getattr(self._local, 'job', None)
        self.plan_epoch += 1
        self.event('dispatch', operation=operation, job_id=job, dispatch='sent',
                   collision_coverage=coverage or dict(status='not_checked', scope='none'))
        if job:
            self.jobs[job]['dispatch'] = 'sent'; self._persist()
        try:
            result = function()
            if coverage is not None and isinstance(result, ExecutionResult):
                result = replace(result, diagnostics=dict(result.diagnostics, collision_coverage=coverage))
            if not isinstance(result, ExecutionResult): raise OutcomeUnknown('missing_execution_receipt')
            if stops_runtime(result): self.faulted = True
            self.last_execution=feedback(result)
            self.last_execution['job_id']=job
            self.event('execution', operation=operation, result=result, physical_evidence=not self.adapter.synthetic)
            if getattr(self._local, 'attempt_audit', None) is not None:
                try:
                    self.get_robot_state()
                except Exception:
                    self._observe_motion(None)
            return result
        except Exception as error:
            diagnostics=error.diagnostics if isinstance(error, OutcomeUnknown) else {
                'cause_type':type(error).__name__,'cause_message':str(error)}
            if motion_not_started(diagnostics):
                result=ExecutionResult(False,0,error=ApiError(ErrorCode.STALE_PLAN,
                    diagnostics['cause_message'],details=diagnostics),
                    diagnostics=dict(diagnostics,outcome='not_started',steps_count_known=True))
                self.last_execution=feedback(result)
                self.last_execution['job_id']=job
                self.event('execution',operation=operation,result=result,physical_evidence=not self.adapter.synthetic)
                return result
            self.faulted = True
            if diagnostics.get('cause_type')=='ControlException':
                # libfranka explicitly reports an aborted control operation.
                # This is a known failure, even if no successful terminal
                # receipt exists. Partial progress remains unknown.
                result=ExecutionResult(False,0,error=ApiError(ErrorCode.CONTROLLER_FAILED,
                    diagnostics['cause_message'],recoverable=False,details=diagnostics),
                    diagnostics=dict(diagnostics,outcome='aborted',steps_count_known=False))
                self.last_execution=feedback(result)
                self.last_execution['job_id']=job
                self.event('execution',operation=operation,result=result,physical_evidence=not self.adapter.synthetic)
                return result
            self.last_execution=dict(accuracy=None,warning_only=False,can_continue=False,error='outcome_unknown')
            self.event('outcome_unknown', operation=operation, error_type=type(error).__name__,
                       diagnostics=diagnostics)
            raise OutcomeUnknown('dispatch_without_verified_terminal_receipt',diagnostics=diagnostics) from error

    def execute_trajectory(self, trajectory, stop_on_termination=True):
        if stop_on_termination is not True: return failure(ErrorCode.UNSUPPORTED, 'stop_on_termination_required')
        if isinstance(trajectory, SynchronizedTrajectory):
            if set(trajectory.joint_positions) != {'primary'}:
                return failure(ErrorCode.NOT_FOUND, 'arm_unavailable')
            trajectory=Trajectory(trajectory.joint_positions['primary'],trajectory.dt_s,
                trajectory.joint_names['primary'],trajectory.planner,trajectory.collision_aware,
                trajectory.expected_start,arm='primary',embodiment=trajectory.embodiment,
                gripper_positions=None if trajectory.gripper_positions is None else trajectory.gripper_positions['primary'])
        if not isinstance(trajectory, Trajectory):return failure(ErrorCode.INVALID_REQUEST,'trajectory_required')
        with self.lease():
            state=self.get_robot_state();expected=trajectory.expected_start
            if trajectory.arm not in state.arms or state.embodiment!=trajectory.embodiment or state.joint_names!=expected.joint_names:
                return failure(ErrorCode.INVALID_REQUEST,'robot_identity_changed')
            plan = self._cached_plan(trajectory)
            if not plan and fingerprint(trajectory) in self.expired_plans:
                return self._reject_start('previous_session')
            reason = checks.plan_error(self, plan) or checks.check_start(self.adapter, trajectory, state)
            if reason:
                return self._reject_start(reason)
            coverage = checks.collision(self.adapter)
            if (coverage['required'] or trajectory.collision_aware) and coverage['missing']:
                return failure(ErrorCode.SAFETY_INTERLOCK, 'collision_check_unavailable')
            self.event('trajectory_start_measurement',joint_delta={a:state.joint_positions[a]-expected.joint_positions[a] for a in expected.arms},
                joint_velocities=state.joint_velocities,gripper_positions=state.gripper_positions)
            if trajectory.gripper_positions is not None:
                from robol2l_deploy.motion import execute_with_gripper
                return execute_with_gripper(self,trajectory)
            return self._execute_arm(trajectory)

    def invalidate_plans(self):
        self.plan_epoch += 1
        self.expired_plans.update(p['digest'] for p in self.plans.values())
        self.plans.clear()

    def _cached_plan(self, trajectory):
        digest = fingerprint(trajectory)
        return next((p for p in reversed(self.plans.values()) if p['digest'] == digest), None)

    def _reject_start(self, reason):
        self.event('trajectory_rejected', reason=reason, dispatch='not_sent')
        return failure(ErrorCode.STALE_PLAN, reason)

    def _execute_arm(self, trajectory, *, segment=False):
        # Registration is a native-curve cache, not permission to execute. A
        # constructed/edited/repeated trajectory is a valid public API input.
        epoch = self.plan_epoch
        plan = None if segment else self._cached_plan(trajectory)
        reason = checks.plan_error(self, plan)
        if reason:
            return self._reject_start(reason)
        payload=plan['payload'] if plan else self.adapter.prepare_trajectory(trajectory)
        coverage = checks.collision(self.adapter, payload)
        if (coverage['required'] or trajectory.collision_aware) and coverage['status'] != 'checked':
            return failure(ErrorCode.SAFETY_INTERLOCK, 'collision_check_unavailable')
        self.event('trajectory_reference',trajectory=trajectory,native_cache_hit=plan is not None,
                   collision_coverage=coverage)
        if hasattr(self.adapter,'check_execution'):
            error=self.adapter.check_execution(payload)
            if error:return failure(ErrorCode.CONTROLLER_FAILED,error)
        reason = checks.check_start(self.adapter, trajectory, self.get_robot_state(), segment=segment)
        if reason or epoch != self.plan_epoch:
            return self._reject_start(reason or 'control_epoch_changed')
        reason = checks.plan_error(self, plan)
        if reason:
            return self._reject_start(reason)
        return self._dispatch('execute_trajectory',lambda:self.adapter.execute(payload,trajectory),
                              coverage=coverage, epoch=epoch)

    def set_gripper(self, position, *, arm='primary'):
        if arm != 'primary': return failure(ErrorCode.UNSUPPORTED, 'arm_unavailable')
        if isinstance(position, bool) or not np.isfinite(position) or not 0<=position<=1:
            raise ValueError('position must be finite in [0,1]')
        with self.lease():
            try:error = self.adapter.check_gripper(position)
            except ApiError as error:return ExecutionResult(False,0,error=error)
            if error: return failure(ErrorCode.SAFETY_INTERLOCK, error)
            return self._dispatch('set_gripper', lambda: self.adapter.set_gripper(position))

    def open_gripper(self, *, arm='primary'):
        return self.set_gripper(1., arm=arm)

    def close_gripper(self, *, arm='primary'):
        if arm != 'primary': return failure(ErrorCode.UNSUPPORTED, 'arm_unavailable')
        if not hasattr(self.adapter, 'close_gripper'): return self.unsupported()
        with self.lease():
            try:error = self.adapter.check_close_gripper()
            except ApiError as error:return ExecutionResult(False,0,error=error)
            if error: return failure(ErrorCode.SAFETY_INTERLOCK, error)
            return self._dispatch('close_gripper', self.adapter.close_gripper)

    def install_scene(self, scene):
        """Optional offline/mock fixture API; physical dispatch has no scene model."""
        with self.lease():
            if not hasattr(self.adapter,'install_scene'):
                raise ApiError(ErrorCode.UNSUPPORTED,'scene_installation_not_supported_by_adapter')
            self.adapter.install_scene(scene)
            self.event('scene_installed', scene=scene, binding=self.adapter.binding())

    def unsupported(self, *args, **kwargs): return failure(ErrorCode.UNSUPPORTED, 'operation_not_supported_by_adapter')

    @property
    def control_period_s(self):
        return float(getattr(self.adapter,'control_period_s',1./30.))

    def initial_position_status(self):
        return self.initial_position_store.snapshot() if self.initial_position_store else dict(
            required=False, configured=False, reference=None)

    def fixed_initial_position(self):
        return self.initial_position_store.load(required=True) if self.initial_position_store else None

    @staticmethod
    def validate_initial_position(reference, state):
        if (reference['embodiment'] != state.embodiment
                or reference['joint_names'] != public(state.joint_names)):
            raise ValueError('initial_position_invalid_or_station_changed')

    def capture_initial_position(self, confirmed=False):
        if confirmed is not True:
            raise ValueError('initial_position_confirmation_required')
        if self.initial_position_store is None:
            raise ValueError('initial_position_not_enabled')
        with self.lease():
            if self.allow_motion or self.faulted:
                raise ValueError('initial_position_requires_idle_read_only_station')
            state = self.adapter.get_robot_state()
            if getattr(self.adapter, 'workcell_identity', None) is not None:
                self.adapter.check_workcell()
            reference = self.initial_position_store.save(state)
            self.home = reference
            self._capture_home(state)
            self.event('human_initial_position_saved', reference=reference, motion_sent=False)
            return self.initial_position_status()

    def _capture_home(self,state):
        if self.initial_position_store is not None:
            reference = self.initial_position_store.load()
            if reference is not None:
                self.validate_initial_position(reference, state)
            if self.home is not None and (reference is None or self.home['sha256'] != reference['sha256']):
                raise ValueError('initial_position_changed_outside_capture')
            self.home = reference
            return
        configured=getattr(getattr(self.adapter,'sdk',None),'cfg',{}).get('home_joint_positions')
        if self.home is not None and (configured is None or (self.home['source']=='station_configuration'
                and self.home['joint_positions']==public(configured))):return
        self.home=dict(joint_positions=public(configured if configured is not None else state.joint_positions),
            embodiment=state.embodiment,joint_names=public(state.joint_names),
            source='station_configuration' if configured is not None else 'first_measured_state_in_session',timestamp_s=time.time())
        self.home_path.write_text(json.dumps(self.home,allow_nan=False))
        self.event('home_reference',reference=self.home)

    def _public_tools(self):
        # Convenience entry points reuse CapApi composition and the same owner.
        from robol2l_deploy.cap.api import PublicAPI
        from robol2l_deploy.common.contracts import TaskContext
        if not hasattr(self,'_motion_api'):
            context=TaskContext('deployment',0,'runtime','Runtime motion API','manual',{})
            self._motion_api=PublicAPI(self,context,providers={})
        return self._motion_api.tools()

    def move_to_joints(self,*args,**kwargs):return self._public_tools()['move_to_joints'](*args,**kwargs)
    def move_to_pose(self,*args,**kwargs):return self._public_tools()['move_to_pose'](*args,**kwargs)
    def move_synchronized(self,*args,**kwargs):return self._public_tools()['move_synchronized'](*args,**kwargs)
    def plan_synchronized_motion(self,*args,**kwargs):return self._public_tools()['plan_synchronized_motion'](*args,**kwargs)

    def go_home(self,*,arm='primary'):
        return self._go_home(arm=arm)

    def _go_home(self, *, arm, reference=None):
        with self.lease():
            state=self.get_robot_state()
            if arm not in state.arms:return failure(ErrorCode.NOT_FOUND,'arm_unavailable')
            reference = self.home if reference is None else reference
            if reference is None:
                return failure(ErrorCode.INVALID_REQUEST,'initial_position_not_configured')
            if reference['embodiment']!=state.embodiment or reference['joint_names']!=public(state.joint_names):
                return failure(ErrorCode.INVALID_REQUEST,'home_robot_identity_changed')
            joints=reference['joint_positions']
            goal=joints[arm] if isinstance(joints,dict) else joints
            self.event('home_requested',reference=reference)
            return self.move_to_joints(goal,arm=arm)

    def set_grippers(self,positions):
        if not isinstance(positions,Mapping) or set(positions)!={'primary'}:
            return failure(ErrorCode.INVALID_REQUEST,'positions_must_name_primary')
        return self.set_gripper(positions['primary'])

    def step(self,action):
        if 'step' in getattr(self.adapter, 'unsupported_operations', ()):
            from robol2l_deploy.common.contracts import StepResult
            return StepResult(False, error=ApiError(ErrorCode.UNSUPPORTED, 'step_unavailable_on_station'))
        from robol2l_deploy.motion import step
        return step(self,action)

    def pause(self, paused=True):
        self.pause_epoch += 1
        self.plan_epoch += 1
        self.paused = bool(paused); self.event('operator_pause', paused=self.paused)

    def unlock(self, confirmed=False):
        """Explicit human confirmation opens Desk joint brakes, never clears faults."""
        if confirmed is not True:
            raise ValueError('joint_unlock_safety_confirmation_required')
        with self.lease():
            if not hasattr(self.adapter, 'unlock_joints'):
                raise ApiError(ErrorCode.UNSUPPORTED, 'joint_unlock_not_supported')
            self.event('human_joint_unlock_requested', confirmed=True, synthetic=self.adapter.synthetic)
            receipt = self.adapter.unlock_joints()
            if receipt.get('command_sent') or receipt.get('ok'):
                self._await_robot_read()
            self.event('human_joint_unlock_result', receipt=receipt, synthetic=self.adapter.synthetic)
            return receipt

    def release_desk_control(self):
        with self.lease():
            if not hasattr(self.adapter, 'release_desk_control'):
                raise ApiError(ErrorCode.UNSUPPORTED, 'joint_unlock_not_supported')
            receipt = self.adapter.release_desk_control()
            self._await_robot_read()
            self.event('human_desk_control_release', receipt=receipt, synthetic=self.adapter.synthetic)
            return receipt

    def _await_robot_read(self):
        # A Desk receipt describes the web API. It cannot validate the data channel.
        self.connection = dict(status='awaiting_read', robot_state=None, cameras={})

    def desk_operation(self, action, confirmed=False, recovery_view_id=None):
        allowed = {'status', 'acquire', 'programming', 'execution', 'enable_fci', 'confirm_recovery', 'controller_recover'}
        if action not in allowed: raise ValueError('invalid_desk_action')
        if action != 'status' and confirmed is not True:
            raise ValueError('desk_action_confirmation_required')
        with self.lease():
            if action != 'status' and self.allow_motion: raise ValueError('desk_operation_requires_revoked_motion')
            if not hasattr(self.adapter, 'desk_operation'): raise ValueError('desk_operation_not_supported')
            if action != 'status':
                self.event('human_desk_action_requested', action=action, confirmed=True, synthetic=self.adapter.synthetic)
            receipt = self.adapter.desk_operation(action, recovery_view_id)
            if action != 'status':
                if receipt.get('ok') or receipt.get('command_sent'):
                    self._await_robot_read()
                self.event('human_desk_action_result', action=action, receipt=receipt, synthetic=self.adapter.synthetic)
            return receipt

    def handle_execution_fault(self):
        """Host-only stopped-attempt handling. Never clear the fault latch."""
        with self.lease():
            if self.allow_motion or not self.faulted:
                raise ValueError('fault_handling_requires_revoked_motion_and_latched_fault')
            self.event('execution_fault_handling_started', synthetic=self.adapter.synthetic)
            try:
                handler = getattr(self.adapter, 'handle_execution_fault', None)
                result = handler() if handler else dict(kind='unknown', error='fault_status_unavailable')
            except Exception as error:
                result = dict(kind='unknown', error='fault_status_unavailable', error_type=type(error).__name__)
            self.event('execution_fault_handling_result', result=result, synthetic=self.adapter.synthetic)
            return result

    def acknowledge_fault(self, reason):
        """Clear the latched execution fault on an explicit human acknowledgement.

        Called only from a host entry point a human just operated, never from
        generated code. No controller recovery is sent: the device itself must
        report idle and error free, which `get_robot_state` enforces, so a station
        still in a reflex keeps refusing. The journal records the acknowledgement,
        so the cleared latch does not come back on the next restart.
        """
        if not isinstance(reason, str) or not reason.strip(): raise ValueError('acknowledgement_reason_required')
        if self.closed: raise ApiError(ErrorCode.SAFETY_INTERLOCK, 'station_closed')
        state = self.get_robot_state()
        if self.faulted:
            self.faulted = False
            self.event('fault_acknowledged', reason=reason, state=state)
        return state

    def submit(self, request_id, operation, arguments):
        allowed = {'get_robot_state','get_observation','plan_motion','solve_ik','execute_trajectory','set_gripper','open_gripper','close_gripper'}
        if operation not in allowed or not isinstance(arguments, dict): raise ValueError('invalid_operation')
        if not isinstance(request_id, str) or not request_id: raise ValueError('invalid_request_id')
        fields = {'get_robot_state':set(), 'get_observation':{'camera_names'},
                  'plan_motion':{'goal','start_joints','arm','strategy'},
                  'solve_ik':{'target_pose','seed_joints','arm','backend'},
                  'execute_trajectory':{'plan_id'},'set_gripper':{'position','arm'},
                  'open_gripper':{'arm'},'close_gripper':{'arm'}}
        required = {'plan_motion':'goal','solve_ik':'target_pose','execute_trajectory':'plan_id','set_gripper':'position'}
        if set(arguments)-fields[operation] or (operation in required and required[operation] not in arguments):raise ValueError('invalid_arguments')
        return self._submit(request_id, operation, arguments)

    def _submit(self, request_id, operation, arguments, *, invoke=None):
        """Internal job runner shared with the fixed, typed operator API."""
        if not isinstance(request_id, str) or not request_id:raise ValueError('invalid_request_id')
        signature = fingerprint([operation, arguments])
        with self._mutex:
            if self.closed:raise ValueError('station_closed')
            if request_id in self.jobs:
                if self.jobs[request_id]['signature'] != signature: raise ValueError('request_id_conflict')
                if request_id not in self._live_jobs: raise ValueError('request_id_from_previous_session')
                return dict(self.jobs[request_id])
            if not self._gate.acquire(False): raise ApiError(ErrorCode.SAFETY_INTERLOCK, 'station_busy')
            self.jobs[request_id] = dict(id=request_id, operation=operation, signature=signature, status='accepted', dispatch='not_sent')
            self._live_jobs[request_id] = self.jobs[request_id]
            self._persist()
        def worker():
            self._local.owner=True; self._local.job=request_id
            try:
                job=self.jobs[request_id];job['status']='running';self._persist()
                args=dict(arguments)
                if invoke is None and operation=='execute_trajectory': args={'trajectory':self.plans[args['plan_id']]['trajectory']}
                result=invoke(args) if invoke is not None else getattr(self, operation)(**args)
                job.update(status='completed', result=public(result))
                if operation=='get_observation' and invoke is None:
                    # Images remain artifacts; don't persist megabytes inside the job table.
                    job['observation_id']=next(reversed(self.observations))
                    for camera in job['result']['cameras'].values(): camera.pop('rgb');camera.pop('depth_m')
            except OutcomeUnknown as error: job.update(status='outcome_unknown', error=str(error))
            except Exception as error:
                from robol2l_deploy.localization import chinese_error
                job.update(status='failed', error=str(error),message_zh=chinese_error(error))
                if isinstance(error,ApiError):job['error_details']=public(error)
                stage = getattr(error, 'device_read_stage', None)
                if stage in ('robot_connect', 'gripper_connect', 'robot_state', 'gripper_state'):
                    job['device_read_stage'] = stage
                    self.event('device_read_failed', job_id=request_id, operation=operation,
                               stage=stage, dispatch=job['dispatch'], error_type=type(error).__name__)
                    self.connection.update(status='error', robot_state=None, checked_at_s=None,
                                           error=str(error), error_details=None)
            finally:
                self._persist();self._local.owner=False;self._gate.release()
        threading.Thread(target=worker, daemon=True).start()
        return dict(self.jobs[request_id])

    def begin_experiment_scope(self, session):
        with self._mutex:
            self.experiment_scope = session
            self.job_generation += 1
            # Previous telemetry and read errors are not readings of the new run.
            # Keep the independent hardware fault latch and physical session intact.
            self.connection = dict(status='awaiting_read', robot_state=None, cameras={})
            if hasattr(self.adapter, 'raw'): self.adapter.raw = None
            self._live_jobs.clear()
            self._previous_execution = self.last_execution
            self.invalidate_plans()
            self.observations.clear()
            if hasattr(self, '_motion_api'): self._motion_api.environment.invalidate()

    def snapshot(self):
        with self._mutex:
            reading = self.connection
            stamp = reading.get('checked_at_s')
            if stamp is not None and time.time()-stamp > 10:
                reading = dict(status='awaiting_read', robot_state=None, cameras={}, last_checked_at_s=stamp)
            return public(dict(capabilities=self.describe(), connection=reading,
                               experiment_scope=self.experiment_scope, job_generation=self.job_generation, jobs=self._live_jobs,
                               last_execution=self.last_execution if self.last_execution is not self._previous_execution else None))

    def _frozen_observation(self, observation_id):
        _, obs, binding = self.observations[observation_id]
        if binding != self.adapter.binding(): raise ValueError('observation_device_changed')
        return obs

    def localize_pixel(self, observation_id, camera_name, pixel):
        obs = self._frozen_observation(observation_id)
        cam=obs.cameras[camera_name];x,y=map(int,pixel)
        if not (0<=y<cam.depth_m.shape[0] and 0<=x<cam.depth_m.shape[1]): raise ValueError('pixel_outside_image')
        z=cam.depth_m[y,x]
        if not np.isfinite(z) or z<=0: raise ValueError('invalid_depth')
        point=np.linalg.solve(cam.intrinsics, [x,y,1])*z
        return {'point':(cam.camera_pose.as_matrix()@np.r_[point,1])[:3].tolist(), 'frame':cam.camera_pose.frame}

    def measure_region(self, observation_id, camera_name, box):
        obs=self._frozen_observation(observation_id)
        cam=obs.cameras[camera_name];x,y,w,h=map(int,box)
        if min(w,h)<=0 or min(x,y)<0 or x+w>cam.depth_m.shape[1] or y+h>cam.depth_m.shape[0]:raise ValueError('invalid_region')
        yy,xx=np.mgrid[y:y+h,x:x+w];z=cam.depth_m[y:y+h,x:x+w];valid=np.isfinite(z) & (z>0)
        if not valid.any():raise ValueError('no_valid_depth')
        points=(np.linalg.inv(cam.intrinsics)@np.stack([xx[valid],yy[valid],np.ones(valid.sum())]))*z[valid]
        transform=cam.camera_pose.as_matrix();points=(transform[:3,:3]@points+transform[:3,3,None]).T
        return dict(frame=cam.camera_pose.frame,point_count=len(points),center=np.median(points,axis=0).tolist(),lower=points.min(0).tolist(),upper=points.max(0).tolist(),scope='visible_surface_only')

    def close(self):
        # A shutdown is a dispatch boundary, never an emergency stop.
        self.paused = True
        self.allow_motion = False
        driver = getattr(self.adapter, 'driver', None)
        if driver is not None:
            driver.allow_motion = False
        if self.physical_session is not None:
            self.physical_session.active = False
        with self._gate:
            if self.closed:
                return
            try:
                cleanup = self.adapter.close()
            except Exception:
                self.event('session_close_failed', error='device_cleanup_not_confirmed')
                raise
            self.closed = True
            self.event('session_closed', device_cleanup_confirmed=True,
                       desk_ownership_after=cleanup.get('ownership_after') if isinstance(cleanup, dict) else None,
                       session_id=os.environ.get('ROBOL2L_MANAGED_SESSION'))
