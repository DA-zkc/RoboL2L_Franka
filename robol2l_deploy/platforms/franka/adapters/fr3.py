"""FR3 API adapter with one startup-selected control library. No implicit connection."""
import json
import time
import numpy as np
from scipy.spatial.transform import Rotation
from robol2l_deploy.common.contracts import Pose, RobotState, Observation, CameraObservation, Trajectory, IKResult, ExecutionResult
from robol2l_deploy.common.errors import ApiError, ErrorCode
from robol2l_deploy.runtime import fingerprint, OutcomeUnknown
from robol2l_deploy.cameras import rectify

class FR3Adapter:
    synthetic=False
    def __init__(self,sdk,cameras=None,*,driver=None,backend='panda_py'):
        from robol2l_deploy.platforms.franka.adapters.drivers import make_driver
        self.sdk=sdk;self.raw=None
        self.manipulation = None
        self.scene_epoch = 0
        self.workcell_identity = None
        if driver is None:
            from robol2l_deploy.platforms.franka.workcell import validate
            self.workcell_identity = validate(sdk.cfg)
        self.control_period_s=float(sdk.cfg.get("control_period_s",1./30.))
        if not np.isfinite(self.control_period_s) or self.control_period_s<=0:raise ValueError("invalid_control_period")
        self.driver=driver if driver is not None else make_driver(backend,sdk.cfg["robot_ip"],motion=sdk.cfg.get('motion'))
        if driver is None:self.driver.trace_directory=sdk.run_dir/'control-traces'
        if cameras is None:
            from robol2l_deploy.cameras import CameraOwner
            from robol2l_deploy.platforms.franka.adapters.rgbd import camera_source
            cameras={name:CameraOwner(camera_source(sdk.cfg,name),name=name) for name in ('wrist','global')}
        self.cameras=cameras
        from robol2l_deploy.platforms.franka.adapters.desk import DeskControl
        self._desk_control = DeskControl(getattr(self.driver, 'address', sdk.cfg.get('robot_ip')))
    def check_workcell(self):
        if self.workcell_identity is not None:
            from robol2l_deploy.platforms.franka.cap.common import config
            from robol2l_deploy.platforms.franka.workcell import validate
            current = config(self.sdk.cfg['config_path'])
            if validate(current) != self.workcell_identity or current != self.sdk.cfg:
                raise ValueError('Station changed; stop and review the local workcell')

    def configuration(self):
        from robol2l_deploy.common.files import read_json
        return dict(station=self.sdk.cfg,robot_backend=getattr(self.driver,'backend','custom'),controller=getattr(self.driver,'control_profile',None),
                    calibrations={name:read_json(self.sdk.cfg[name+'_calibration']) for name in ('wrist','global')})
    def describe(self):
        from robol2l_deploy.common.files import read_json
        camera_configuration={}
        for name in self.cameras:
            if name+'_calibration' not in self.sdk.cfg:continue
            cal=read_json(self.sdk.cfg[name+'_calibration'])
            camera_configuration[name]=dict(serial=self.sdk.cfg[name+'_serial'],
                backend=self.sdk.cfg.get(name+'_backend','realsense' if name=='wrist' else 'orbbec_network'),
                model=cal.get('camera_model'),calibration_status=cal.get('status'),
                accepted_thresholds=cal.get('accepted_thresholds'),resolution=[cal['intrinsics']['width'],cal['intrinsics']['height']])
        return dict(synthetic=False,embodiment='franka_fr3',arms=['primary'],cameras=list(self.cameras),
                    camera_configuration=camera_configuration,
                    gripper_configuration=dict(model=self.sdk.cfg.get('gripper_model', 'unknown'),
                        source='station_configuration',
                        clearance_verified=False),
                    robot_backend=getattr(self.driver,'backend','custom'),
                    planning_backend='scipy_ik+'+getattr(self.driver,'planner','custom'), gripper_normalization_width_m=.08,
                    motion_speed=dict(default_speed_factor=getattr(self.driver,'speed_factor',.05),
                                      max_speed_factor=getattr(self.driver,'max_speed_factor',1.),
                                      parameter='MotionStrategy.time_dilation_factor',source='station_configuration',
                                      library_minimum_speed_factor=getattr(self.driver,'minimum_speed_factor',None)),
                    accepted_goals=['base_frame_pose','joint_positions','public_trajectory'], gripper_allowed_width_m=[0.,.08],
                    planning_limits={'joint_limits':'FR3 URDF','collision_checked':False},
                    execution_policy=dict(automatic_scene=False,model_collision_gate=False,
                        grasp_target_required=False,held_object_consistency_gate=False),
                    contact_grasp=True, holding_object=self.raw['gripper']['is_grasped'] if self.raw else None,
                    holding_state_source='native_gripper_is_grasped',
                    grasp_force_n=5., grasp_monitoring='native_feedback_only')
    def device_binding(self):
        from robol2l_deploy.common.files import digest
        from robol2l_deploy.platforms.franka.cap.planning import MODEL
        return fingerprint(dict(config=self.sdk.cfg,calibrations={n:digest(self.sdk.cfg[n+'_calibration']) for n in ('wrist','global')},
                                model=digest(MODEL/'fr3_hand.urdf')))
    def install_scene(self, scene):
        from robol2l_deploy.common.manipulation import Manipulation
        if self.manipulation is not None and self.manipulation.holding:
            raise ValueError('cannot_replace_scene_while_holding')
        if scene.calibration_binding != self.device_binding():
            raise ValueError('scene_device_binding_mismatch')
        self.manipulation = Manipulation(scene)
        self.scene_epoch += 1

    def scene_reviewed(self):
        scene = self.manipulation.scene if self.manipulation is not None else None
        return bool(scene and scene.reviewed is True and scene.calibration_binding == self.device_binding())

    def check_finger_sweep(self, target, object_name):
        # No validated sweep model is installed. A scene never grants clearance.
        raise ApiError(ErrorCode.SAFETY_INTERLOCK, 'gripper_sweep_model_unavailable')

    def binding(self):
        return fingerprint(dict(device=self.device_binding(), scene_epoch=self.scene_epoch,
            backend=getattr(self.driver,'backend','custom'),
            controller=getattr(self.driver,'control_profile',None)))
    def preview_xyz(self,trajectory):
        from robol2l_deploy.platforms.franka.cap.planning import Kinematics
        kin=Kinematics()
        return [kin.forward(q)[:3,3].tolist() for q in trajectory.joint_positions]
    def unlock_joints(self):
        return self._desk_control.unlock()

    def release_desk_control(self):
        return self._desk_control.close()

    def desk_operation(self, action, recovery_view_id=None):
        if action != 'controller_recover':
            return self._desk_control.operate(action, recovery_view_id)
        receipt = dict(ok=False, operation=action, synthetic=False, command_sent=False, physical_evidence=False)
        try:
            state = self.driver.read()
            if state['mode_name'] not in ('idle', 'reflex'):
                return dict(receipt, error='controller_recovery_requires_stopped_device')
            if state['mode_name'] == 'reflex' or state['has_errors']:
                receipt['command_sent'] = True
                self.driver.recover()
            state = self.driver.read()
            self.raw = state
            receipt.update(ok=state['mode_name']=='idle' and state['has_errors'] is False,
                           mode_name=state['mode_name'], has_errors=bool(state['has_errors']), physical_evidence=True)
            if not receipt['ok']: receipt['error'] = 'controller_recovery_not_confirmed'
        except Exception:
            receipt['error'] = 'controller_recovery_outcome_unknown' if receipt['command_sent'] else 'controller_status_unavailable'
        return receipt

    def recover(self):
        self.raw=self.driver.recover();return self.raw

    def handle_execution_fault(self):
        # Read raw telemetry: get_robot_state deliberately rejects non-idle
        # states, which are exactly what needs to be distinguished here.
        state = self.driver.read()
        self.raw = state
        mode = state.get('mode_name', 'unknown')
        evidence = dict(mode_name=mode, has_errors=state.get('has_errors'),
                        timestamp_s=state.get('timestamp_s'), synthetic=False)
        if mode == 'user_stopped':
            # This mode alone cannot identify which physical stop input fired.
            return dict(kind='user_safety_stop', evidence=evidence)
        if mode == 'reflex':
            # Classification is read-only, including during replay. Only the
            # operator's separate, confirmed Desk action may change mode.
            return dict(kind='controller_fault', evidence=evidence, mode_change_requested=False)
        return dict(kind='unknown', evidence=evidence)
    def get_robot_state(self):
        from robol2l_deploy.common.geometry import pose_dict
        s=self.driver.read();self.raw=s
        if s['has_errors'] or s['mode_name']!='idle':
            raise ApiError(ErrorCode.SAFETY_INTERLOCK,'robot_not_idle',details={'robot_state':s})
        if self.workcell_identity is not None:
            from robol2l_deploy.platforms.franka.cap.devices import calibration
            calibration(self.sdk.cfg, 'wrist', s)
        p=pose_dict(s['T_base_ee'])
        # Encoder measurements can slightly exceed the nominal 80 mm stroke.
        # Keep raw metres in the device receipt; the public control coordinate
        # is saturated to its declared [0,1] range.
        opening=float(np.clip(s['gripper']['width_m']/.08,0.,1.))
        return RobotState(s['q'],s['dq'],Pose(p['position'],p['quaternion_wxyz'],'base'),opening,'base',
                          joint_names=[f'fr3_joint{i}' for i in range(1,8)],timestamp_s=s['timestamp_s'],embodiment='franka_fr3')
    def get_observation(self,camera_names=None):
        from robol2l_deploy.platforms.franka.cap.devices import calibration,_check_intrinsics
        names=list(self.cameras) if camera_names is None else camera_names
        if not names or len(set(names))!=len(names):raise ValueError('invalid_camera_names')
        # Initialize every owner before bracketing a fresh observation. Camera
        # startup latency must not age the other camera's measurement frame.
        for name in names:self.cameras[name].start()
        for name in names:self.cameras[name].latest()
        before=self.get_robot_state();stamp=time.monotonic();frames={}
        for name in names: frames[name]=self.cameras[name].latest(after=stamp)
        after=self.get_robot_state()
        after_state_return=time.monotonic()
        self.observation_diagnostics=dict(joint_delta=after.joint_positions['primary']-before.joint_positions['primary'],
            before_velocities=before.joint_velocities['primary'],after_velocities=after.joint_velocities['primary'])
        cameras={}
        for name,frame in frames.items():
            cal,transform,sha=calibration(self.sdk.cfg,name,self.raw);_check_intrinsics(frame.metadata,cal)
            if frame.metadata['serial']!=self.sdk.cfg[name+'_serial']:raise ValueError('camera_serial_mismatch')
            rgb,depth,k=rectify(frame)
            quat=Rotation.from_matrix(transform[:3,:3]).as_quat()
            cameras[name]=CameraObservation(rgb,depth,k,name+'_color_optical',Pose(transform[:3,3],quat[[3,0,1,2]],'base'),time.time())
            folder=self.sdk.run_dir/('raw-'+name+'-'+str(time.time_ns()));folder.mkdir()
            np.savez_compressed(folder/'frame.npz',rgb=frame.rgb,depth_m=frame.depth_m)
            (folder/'metadata.json').write_text(json.dumps(dict(frame.metadata,calibration_sha256=sha,
                calibration_status=cal['status'],calibration_basis=cal.get('validation_basis'),
                accepted_thresholds=cal.get('accepted_thresholds'),
                observation_request_boundary_monotonic_s=stamp,
                observation_after_state_return_monotonic_s=after_state_return)))
        return Observation(cameras,after,timestamp_s=time.time())

    def solve_ik(self,target,seed=None):
        from robol2l_deploy.platforms.franka.cap.planning import Kinematics
        try:
            if isinstance(target,dict):target=Pose(**target)
            if target.frame!='base':raise ValueError('base_frame_required')
            state=self.get_robot_state()
            kin=Kinematics()
            q=kin.solve(target.as_matrix(),state.joint_positions['primary'] if seed is None else seed)
            actual=kin.forward(q);desired=target.as_matrix()
            return IKResult(True,joint_positions=q,embodiment='franka_fr3',diagnostics=dict(
                position_residual_m=float(np.linalg.norm(actual[:3,3]-desired[:3,3])),
                rotation_residual_rad=float(Rotation.from_matrix(desired[:3,:3].T@actual[:3,:3]).magnitude()),
                joint_limit_clearance_rad=np.minimum(q-kin.lower,kin.upper-q).tolist(),
                posture_selection='seed_relative_joint_limit_barrier',
                acceptance_policy='pose_equality_solver_convergence; residuals_reported_without_project_threshold'))
        except ValueError as e:return IKResult(False,error=ApiError(ErrorCode.IK_FAILED,str(e)))
    def plan_motion(self,goal,*,speed_factor=None,start_joints=None,interpolation_dt_s=None,maximum_trajectory_dt_s=None):
        from robol2l_deploy.platforms.franka.adapters.drivers import resolve_speed_factor
        speed_factor=resolve_speed_factor(speed_factor,self.driver.speed_factor,self.driver.max_speed_factor)
        from robol2l_deploy.platforms.franka.cap.planning import plan_path, Kinematics
        if isinstance(goal,dict):goal=Pose(**goal)
        state=self.get_robot_state();raw=dict(self.raw)
        planning_state=dict(raw)
        # Position control starts at the controller's last commanded position;
        # torque control starts at the measured position. Do not reject normal
        # tracking offsets as a separate motion interlock.
        if getattr(self.driver,'backend',None)=='franky':planning_state['q']=raw['q_d']
        if start_joints is not None:planning_state['q']=np.asarray(start_joints,dtype=float).tolist()
        if isinstance(goal,Pose):
            if goal.frame!='base':raise ValueError('base_frame_pose_required')
            target={'position':goal.position.tolist(),'quaternion_wxyz':goal.quaternion_wxyz.tolist(),'frame':'base'}
            plan=plan_path(planning_state,target,self.sdk.cfg,None,scene_factory=None)
        else:
            from robol2l_deploy.common.geometry import vector,pose_dict
            joints=vector(goal,7,'joint target');kin=Kinematics()
            if np.any(joints<kin.lower) or np.any(joints>kin.upper):raise ValueError('joint_target_outside_native_range')
            plan=dict(q_samples=[planning_state['q'],joints.tolist()],target_pose=pose_dict(kin.forward(joints)))
        if np.array_equal(plan['q_samples'][0],plan['q_samples'][-1]):
            from robol2l_deploy.platforms.franka.adapters.curves import sample_interval
            timed=self.driver.prepare_samples([plan['q_samples'][0]],sample_interval(interpolation_dt_s,maximum_trajectory_dt_s))
        else:
            timing={k:v for k,v in dict(interpolation_dt_s=interpolation_dt_s,maximum_trajectory_dt_s=maximum_trajectory_dt_s).items() if v is not None}
            try:
                timed=self.driver.plan(plan['q_samples'],speed_factor=speed_factor,**timing)
            except RuntimeError as cause:
                error=ValueError('native_trajectory_planning_failed: '+str(cause))
                error.details=dict(check_stage='native_time_parameterization',dispatch='not_sent',
                    backend=getattr(self.driver,'backend','custom'),cause_type=type(cause).__name__)
                raise error from cause
        q=timed.pop('joint_positions')
        # Check the actual library curve, not the earlier path planner spline.
        kin=Kinematics();model_margin=0.
        if np.any(q<kin.lower+model_margin) or np.any(q>kin.upper-model_margin):
            raise ValueError('library_curve_joint_margin')
        plan.update(timed,interpolation=timed['backend'],planning_backend=getattr(self.driver,'backend','custom'))
        plan.update(collision_checked=False,collision_scope='not_checked',automatic_scene=False)
        trajectory=Trajectory(q,timed['dt_s'],state.joint_names['primary'],timed['backend'],False,state,embodiment='franka_fr3')
        return trajectory,plan

    def prepare_trajectory(self,trajectory):
        from robol2l_deploy.platforms.franka.cap.planning import Kinematics
        from robol2l_deploy.common.geometry import pose_dict
        result=self.driver.prepare_samples(trajectory.joint_positions,trajectory.dt_s)
        return dict(result,target_pose=pose_dict(Kinematics().forward(trajectory.joint_positions[-1])))
    def check_execution(self,plan):
        self.get_robot_state()
        if self.manipulation is not None:
            if not self.scene_reviewed(): return 'scene_not_reviewed'
            grip = self.raw['gripper']
            return self.manipulation.telemetry_error(grip['is_grasped'], grip['width_m'])
        return None
    def execute(self,plan,trajectory):
        if self.manipulation is not None and not self.scene_reviewed():
            raise ApiError(ErrorCode.SAFETY_INTERLOCK, 'scene_not_reviewed')
        raw_receipt=self.driver.execute(plan['token'])
        receipt=dict(raw_receipt,**raw_receipt.get('gripper',{}))
        if self.manipulation is not None and self.manipulation.holding:
            if 'is_grasped' not in receipt: raise OutcomeUnknown('missing_grip_receipt')
            if receipt['is_grasped'] is False:
                return ExecutionResult(False, 0, error=ApiError(ErrorCode.SAFETY_INTERLOCK,'grasp_lost'),
                                       diagnostics={'native_receipt':receipt})
        if 'q' not in receipt or 'elapsed_s' not in receipt:
            raise OutcomeUnknown('incomplete_motion_receipt')
        final=np.asarray(receipt['q'],dtype=float)
        if final.shape!=(7,) or not np.isfinite(final).all():raise OutcomeUnknown('invalid_final_state')
        from robol2l_deploy.execution_feedback import completed_motion, endpoint_accuracy
        try:accuracy=endpoint_accuracy(trajectory.joint_positions[-1],plan['target_pose'],receipt)
        except (ValueError,KeyError) as error:raise OutcomeUnknown('invalid_endpoint_measurement') from error
        error=accuracy['max_joint_error_rad']
        diagnostics=dict(native_receipt=receipt,endpoint_accuracy=accuracy,elapsed_s=receipt['elapsed_s'],
            steps_unit='public_reference_samples',motion_completed=completed_motion(receipt))
        if not diagnostics['motion_completed']:
            return ExecutionResult(False,0,error=ApiError(ErrorCode.CONTROLLER_FAILED,'controller_completion_not_confirmed'),
                final_errors={'primary':error},diagnostics=diagnostics)
        diagnostics.update(can_continue=True)
        if getattr(self,'physical_session',None):
            self.physical_session.arm_probe=True
        return ExecutionResult(True,len(trajectory.joint_positions),final_errors={'primary':error},diagnostics=diagnostics)
    def manual_hand_preflight(self):
        # Read the native channels without applying the idle/error-free ARM motion gate.
        raw = self.driver.read()
        if raw.get('mode_name') not in ('idle', 'reflex'):
            raise ValueError('manual_hand_blocked_robot_mode_' + str(raw.get('mode_name', 'unknown')))
        from robol2l_deploy.platforms.franka.motion_evidence import MotionEvidence
        speeds = np.asarray(raw.get('dq'), dtype=float)
        if speeds.shape != (7,) or not np.all(np.isfinite(speeds)) or np.max(np.abs(speeds)) > MotionEvidence.VELOCITY_TOLERANCE_RAD_S:
            raise ValueError('manual_hand_requires_stationary_arm')
        if not np.isfinite(raw['gripper']['width_m']):
            raise ValueError('invalid_gripper_reading')
        return raw

    def check_gripper(self,position):
        if not 0.<=position*.08<=.08:return 'width_outside_native_limits'
        self.get_robot_state()
        return None
    def check_close_gripper(self):
        self.get_robot_state()
        if self.manipulation is not None:
            if not self.scene_reviewed(): return 'scene_not_reviewed'
            try:
                box, width = self.manipulation.grasp_candidate(np.asarray(self.raw['T_base_ee']))
            except ValueError as exc:
                return str(exc)
            if not 0 < width <= .08: return 'width_outside_native_limits'
            self.check_finger_sweep(0., box.name)
        return None
    def close_gripper(self):
        if self.manipulation is not None:
            error = self.check_close_gripper()
            if error: raise ApiError(ErrorCode.SAFETY_INTERLOCK, error)
            ee = np.asarray(self.raw['T_base_ee'])
            box, width = self.manipulation.grasp_candidate(ee)
            receipt = self.driver.grasp(width, force=5.)
            if receipt['ok'] and receipt['is_grasped']:
                self.manipulation.attach(box, ee, receipt['width_m'])
        else:
            receipt=self.driver.grasp(force=5.)
        ok=receipt['ok'] and receipt['is_grasped']
        if not ok:return ExecutionResult(False,1,error=ApiError(ErrorCode.GRASP_FAILED,'grasp_not_confirmed'),diagnostics={'native_receipt':receipt})
        return ExecutionResult(True,1,diagnostics={'native_receipt':receipt})
    def set_gripper(self,position):
        receipt=self.driver.move_gripper(position*.08)
        # libfranka's completed move is the operation result. Width error is
        # measured feedback, not a second, invented controller-fault threshold.
        ok=receipt['ok']
        if ok and self.manipulation is not None and self.manipulation.holding:
            if receipt.get('is_grasped') is False:
                self.manipulation.release(np.asarray(self.raw['T_base_ee']))
        diagnostics={'native_receipt':receipt,'target_width_mm':position*80.,'actual_width_mm':receipt['width_m']*1000.,'width_error_mm':(receipt['width_m']-position*.08)*1000.}
        if not ok:return ExecutionResult(False,1,error=ApiError(ErrorCode.CONTROLLER_FAILED,'gripper_target_not_reached'),diagnostics=diagnostics)
        return ExecutionResult(True,1,diagnostics=dict(diagnostics,steps_unit='completed_gripper_commands'))
    def close(self):
        receipt = self.release_desk_control()
        if not receipt['ok']:
            raise RuntimeError('desk_control_release_failed')
        for owner in self.cameras.values():owner.close()
        self.driver.close()
        self.sdk.close()
        return receipt
