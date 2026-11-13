"""Private finite dynamic Lift search in a fresh calibration-only native scene.

This records real actions/contact/goal observations. Finite control-search misses
are unknown; this helper neither enables profiles nor qualifies/freeze tasks.
"""
import argparse,importlib,json,math,hashlib,inspect,os
from pathlib import Path



PROTOCOL=dict(protocol_version='reset_initial_hold_then_grasp_hold_v4',initial_hold_steps=20,settle_steps=20,approach_steps=80,descend_steps=80,close_steps=40,lift_steps=100,grasp_hold_steps=20,approach_and_lift_delta_m=.12,initial_hold_duration_s=1.,grasp_hold_duration_s=1.,stability_tail_duration_s=.2)


def _require(condition,message):
    if not condition:raise ValueError(message)


def verify_binding_files(binding):
    from task_generator.qualification import verify_tree
    verify_tree(binding,Path('/'))
    execution=binding.get('execution',{})
    if 'code_manifest' in execution:
        from runtime_plugins.freeze_code import verify_code
        verify_code(Path(execution['code_manifest']['path']).parent)




class UnsupportedInitialHold(ValueError):
    def __init__(self,observation):
        super().__init__(observation.get('reason','unsupported_initial_gripper_hold_mapping'));self.observation=observation


def initial_gripper_latent_targets(initial_qpos,ctrl_ranges):
    """Invert the observed SDK bias+weight mapping; no clipping or guessed pose."""
    _require(len(initial_qpos)==len(ctrl_ranges)==2,'unsupported_initial_gripper_hold_mapping: two position targets required')
    result=[]
    for position,bounds in zip(initial_qpos,ctrl_ranges):
        _require(len(bounds)==2 and all(math.isfinite(float(v)) for v in [position,*bounds]) and bounds[0]<bounds[1],'unsupported_initial_gripper_hold_mapping: invalid native control range')
        bias=.5*(bounds[1]+bounds[0]);weight=.5*(bounds[1]-bounds[0]);latent=(position-bias)/weight
        _require(-1<=latent<=1,'unsupported_initial_gripper_hold_mapping: initial target outside native ctrlrange')
        result.append(latent)
    return result


def panda_initial_hold_plan(model,data,robot):
    """Read actual actuator/joint/SDK mappings, without changing native state."""
    from task_proposer.artifacts import file_ref
    import numpy as np
    sources={}
    try:
        gripper=robot.gripper
        for key,obj in (('gripper_class',type(gripper)),('format_action',gripper.format_action),('grip_action',robot.grip_action),('osc_controller',type(robot.controller))):sources[key]=file_ref(inspect.getfile(obj))
        base=next((base for base in type(gripper).__mro__ if base.__name__=='GripperModel'),None)
        _require(base is not None,'unsupported_initial_gripper_hold_mapping: SDK GripperModel reset constructor missing')
        sources['gripper_model_constructor']=file_ref(inspect.getfile(base))
        _require(type(gripper).__name__=='PandaGripper' and gripper.dof==1 and np.asarray(gripper.current_action).shape in ((1,),(2,)),'unsupported_initial_gripper_hold_mapping: actual SDK gripper is not supported Panda reset latent1/2')
        joints=[int(robot.sim.model.joint_name2id(name)) for name in gripper.joints]
        actuators=[int(robot.sim.model.actuator_name2id(name)) for name in gripper.actuators]
        _require(len(joints)==len(actuators)==2 and len(set(joints))==len(set(actuators))==2 and all(j>=0 for j in joints) and all(a>=0 for a in actuators),'unsupported_initial_gripper_hold_mapping: two native fingers/actuators required')
        _require(all(int(model.jnt_type[j])==2 and model.jnt_limited[j] for j in joints),'unsupported_initial_gripper_hold_mapping: bounded slide fingers required')
        actuator_joints=[int(model.actuator_trnid[a,0]) for a in actuators]
        _require(set(actuator_joints)==set(joints),'unsupported_initial_gripper_hold_mapping: native actuator/joint binding mismatch')
        for actuator in actuators:
            gain=float(model.actuator_gainprm[actuator,0]);bias=model.actuator_biasprm[actuator]
            _require(int(model.actuator_trntype[actuator])==0 and int(model.actuator_dyntype[actuator])==0 and int(model.actuator_gaintype[actuator])==0 and int(model.actuator_biastype[actuator])==1 and model.actuator_ctrllimited[actuator],'unsupported_initial_gripper_hold_mapping: joint position servo required')
            _require(np.array_equal(model.actuator_gear[actuator],np.array([1.,0.,0.,0.,0.,0.])) and math.isfinite(gain) and gain>0 and np.isclose(bias[0],0,rtol=0,atol=1e-12) and np.isclose(bias[1],-gain,rtol=0,atol=1e-12) and math.isfinite(float(bias[2])) and bias[2]<=0,'unsupported_initial_gripper_hold_mapping: unsupported native position-servo scaling')
        qids=[int(model.jnt_qposadr[j]) for j in joints]
        desired=[float(data.qpos[int(model.jnt_qposadr[j])]) for j in actuator_joints]
        ranges=model.actuator_ctrlrange[actuators].tolist();latent=initial_gripper_latent_targets(desired,ranges)
        return dict(schema_version='private_initial_gripper_hold_plan_v4',status='supported',source_refs=sources,joint_names=list(gripper.joints),joint_ids=joints,joint_qpos_indices=qids,initial_gripper_qpos=[float(data.qpos[i]) for i in qids],initial_current_action_shape=list(np.asarray(gripper.current_action).shape),initial_current_action=np.asarray(gripper.current_action).tolist(),actuator_names=list(gripper.actuators),actuator_ids=actuators,actuator_joint_ids=actuator_joints,actuator_ctrlrange=ranges,initial_actuator_ctrl=data.ctrl[actuators].tolist(),desired_position_ctrl=desired,latent_targets=latent,initial_eef_position=data.site_xpos[int(robot.eef_site_id)].tolist(),hold_action=[0.]*7,ee_policy='existing_OSC_zero_delta',gripper_policy='actual_initial_qpos_target_via_latent_and_SDK_zero_action')
    except (ValueError,AttributeError,KeyError,TypeError,IndexError,OSError) as error:
        return dict(schema_version='private_initial_gripper_hold_plan_v4',status='unknown',reason=str(error),source_refs=sources)


def apply_initial_hold(plan,data,robot):
    """Change only this verifier gripper's latent goal and normal SDK controls."""
    import numpy as np
    if plan.get('status')!='supported':return dict(status='unknown',reason=plan.get('reason','unsupported_initial_gripper_hold_mapping'),plan=plan)
    before=data.qpos.copy();time_before=float(data.time)
    try:
        # SDK initializes current_action with dof=1 and its first format_action
        # broadcasts to two fingers. Replace the private goal vector likewise.
        robot.gripper.current_action=np.array(plan['latent_targets'],dtype=float,copy=True)
        # Same SDK path as normal Robot.control; no native state/model edits.
        robot.grip_action(gripper=robot.gripper,gripper_action=np.zeros(1))
        observed=data.ctrl[plan['actuator_ids']].copy();latent=np.asarray(robot.gripper.current_action).copy()
        _require(np.array_equal(data.qpos,before) and float(data.time)==time_before,'unsupported_initial_gripper_hold_mapping: SDK preflight changed physical state/time')
        _require(np.allclose(latent,plan['latent_targets'],rtol=0,atol=1e-12) and np.allclose(observed,plan['desired_position_ctrl'],rtol=0,atol=1e-12),'unsupported_initial_gripper_hold_mapping: actual SDK zero action does not preserve initial targets')
        return dict(status='supported',plan=plan,actual_sdk_zero_action=[0.]*7,actual_current_action=latent.tolist(),actual_position_ctrl=observed.tolist(),qpos_unchanged=True,time_unchanged=True)
    except (ValueError,AttributeError,KeyError,TypeError,IndexError,RuntimeError) as error:
        return dict(status='unknown',reason=str(error),plan=plan,qpos_unchanged=bool(np.array_equal(data.qpos,before)),time_unchanged=float(data.time)==time_before)


def calibration_subject(config):
    task=config.get('definition',{});conditions=task.get('goal',{}).get('conditions',[])
    _require(task.get('family')=='F01' and len(conditions)==1,'unsupported_calibration_prototype: exactly one F01 condition required')
    condition=conditions[0];subject=condition.get('subject')
    _require(condition.get('predicate')=='lifted_held' and isinstance(subject,str) and subject and condition.get('target') is None,'unsupported_calibration_prototype: one lifted subject and no secondary target required')
    _require(sum(e.get('id')==subject for e in task.get('entities',[]))==1,'unsupported_calibration_prototype: exactly one bound subject required')
    return subject


def native_protocol(control_freq_hz):
    _require(type(control_freq_hz) in (int,float) and math.isfinite(control_freq_hz) and control_freq_hz>0,'actual positive control frequency required')
    return dict(PROTOCOL,initial_hold_steps=math.ceil(control_freq_hz*PROTOCOL['initial_hold_duration_s']),grasp_hold_steps=math.ceil(control_freq_hz*PROTOCOL['grasp_hold_duration_s']))


def summarize_rgb(shape,values,*,dtype):
    shape=list(shape);values=[float(value) for value in values]
    shape_valid=len(shape)==3 and all(type(size) is int and size>0 for size in shape) and shape[-1]==3
    finite=bool(values) and all(math.isfinite(value) for value in values)
    complete=shape_valid and len(values)==math.prod(shape)
    # A solid red/blue/etc frame is spatially constant despite channel changes.
    pixels=[tuple(values[i:i+3]) for i in range(0,len(values),3)] if complete else []
    nonconstant=bool(pixels) and any(pixel!=pixels[0] for pixel in pixels[1:])
    return dict(shape=shape,dtype=str(dtype),sample_count=len(values),shape_valid=shape_valid,finite=finite,nonconstant=nonconstant,minimum=min(values) if finite else None,maximum=max(values) if finite else None,status='pass' if complete and finite and nonconstant else 'unknown')


def _rgb_arrays_summary(images):
    result={}
    for name,image in images.items():
        _require(image.dtype.kind in 'uif','unsupported raw RGB array dtype')
        summary=summarize_rgb(list(image.shape),image.flat,dtype=str(image.dtype))
        summary['array_sha256']=hashlib.sha256(image.tobytes(order='C')).hexdigest();result[name]=summary
    return result


def save_reset_rgb(observation,path):
    """Save exact reset arrays as private numeric-only NPZ; never synthesize RGB."""
    import numpy as np
    from task_proposer.artifacts import file_ref
    images={name:np.asarray(value) for name,value in observation.items() if name.endswith('_image')}
    summaries=_rgb_arrays_summary(images)
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as out:
        np.savez_compressed(out,**images);out.flush();os.fsync(out.fileno())
    record=dict(schema_version='private_reset_rgb_v1',raw_npz=file_ref(path),images=summaries,status='pass' if summaries and all(s['status']=='pass' for s in summaries.values()) else 'unknown',scope='actual_wrapper_reset_rgb_observations')
    verify_reset_rgb(record)
    return record


def validate_reset_rgb_record(record):
    from task_proposer.artifacts import read_ref
    import stat
    _require(isinstance(record,dict) and record.get('schema_version')=='private_reset_rgb_v1','actual reset RGB observation record required')
    raw=record.get('raw_npz');_require(isinstance(raw,dict),'raw reset RGB NPZ reference required')
    read_ref(raw,json_value=False)
    _require(stat.S_IMODE(Path(raw['path']).stat().st_mode)==0o600,'raw reset RGB NPZ must be private mode0600')
    images=record.get('images');_require(isinstance(images,dict),'RGB summaries required')
    good=bool(images) and all(summary.get('status')=='pass' and summary.get('shape_valid') is True and summary.get('finite') is True and summary.get('nonconstant') is True and len(summary.get('shape',[]))==3 and summary['shape'][-1]==3 and summary.get('sample_count')==math.prod(summary['shape']) and isinstance(summary.get('array_sha256'),str) and len(summary['array_sha256'])==64 for summary in images.values())
    _require(record.get('status')==('pass' if good else 'unknown'),'RGB status contradicts observations')
    return good


def verify_reset_rgb(record):
    """Native consumer independently decodes raw arrays with pickle disabled."""
    import numpy as np
    validate_reset_rgb_record(record)
    with np.load(record['raw_npz']['path'],allow_pickle=False) as archive:
        images={name:archive[name] for name in archive.files}
        _require(_rgb_arrays_summary(images)==record['images'],'raw RGB arrays differ from recorded summaries/hash')
    return record['status']=='pass'


def target_velocity_binding(model,body,subject,native_bindings):
    _require(int(model.body_jntnum[body])==1,'unsupported_calibration_prototype: subject requires exactly one native free joint')
    joint=int(model.body_jntadr[body]);_require(int(model.jnt_type[joint])==0 and int(model.jnt_bodyid[joint])==body,'unsupported_calibration_prototype: subject must be a native free body')
    start=int(model.jnt_dofadr[joint]);indices=list(range(start,start+6))
    _require(start>=0 and indices[-1]<model.nv,'invalid actual free-joint dof addresses')
    name=model.joint(joint).name
    bindings=[b for b in native_bindings if b['entity']==subject]
    _require(len(bindings)==1 and bindings[0]['joints']==[name],'actual free-joint name differs from native subject binding')
    return dict(subject=subject,body_id=body,body_name=model.body(body).name,joint_id=joint,joint_name=name,joint_type='native_free_joint',native_nv=int(model.nv),dof_start=start,linear_dof_indices=indices[:3],angular_dof_indices=indices[3:],velocity_convention='native_free_joint_qvel_no_world_frame_transform_claim')


def sample_target_velocity(qvel,binding):
    indices=binding['linear_dof_indices']+binding['angular_dof_indices']
    _require(len(indices)==6 and len(set(indices))==6 and all(type(i) is int and 0<=i<len(qvel) for i in indices),'invalid bound target velocity addresses')
    values=[float(qvel[i]) for i in indices];finite=all(math.isfinite(value) for value in values)
    values=[value if math.isfinite(value) else None for value in values]
    return dict(linear_qvel_m_s=values[:3],angular_qvel_rad_s=values[3:],finite=finite)


def hold_observations(rows,*,tail_duration_s,phase):
    hold=[(index,row) for index,row in enumerate(rows) if row['phase']==phase]
    _require(hold and hold[0][0]>0,'actual hold observations required')
    _require(type(tail_duration_s) in (int,float) and math.isfinite(tail_duration_s) and tail_duration_s>0,'positive observation window required')
    end=hold[-1][1]['time'];start=rows[hold[0][0]-1]['time']
    tail=[(index,row) for index,row in hold if row['time']>=end-tail_duration_s-1e-9]
    finite=all(row['target_freebody_velocity']['finite'] for index,row in hold)
    norm=lambda values:math.sqrt(sum(value*value for value in values))
    linear=[norm(row['target_freebody_velocity']['linear_qvel_m_s']) for index,row in tail if row['target_freebody_velocity']['finite']]
    angular=[norm(row['target_freebody_velocity']['angular_qvel_rad_s']) for index,row in tail if row['target_freebody_velocity']['finite']]
    return dict(phase=phase,observation_kind='reset_initial_configuration_static_candidate' if phase=='initial_hold' else 'F01_post_lift_grasp_candidate',scope='raw_hold_observations_pending_formal_profile_thresholds',stability_status='not_evaluated',hold_start_time_s=start,hold_end_time_s=end,observed_hold_duration_s=end-start,hold_sample_count=len(hold),initial_gripper_qpos=rows[hold[0][0]-1].get('gripper_qpos'),final_gripper_qpos=hold[-1][1].get('gripper_qpos'),max_gripper_joint_abs_drift_m=max(abs(value-initial) for index,row in hold for value,initial in zip(row.get('gripper_qpos',[]),rows[hold[0][0]-1].get('gripper_qpos',[]))) if rows[hold[0][0]-1].get('gripper_qpos') else None,tail_requested_duration_s=tail_duration_s,tail_observed_span_s=end-tail[0][1]['time'],tail_row_indices=[index for index,row in tail],target_velocity_observations_finite=finite,tail_max_linear_qvel_norm_m_s=max(linear) if linear and finite else None,tail_max_angular_qvel_norm_rad_s=max(angular) if angular and finite else None)


def validate_dynamic_witness(evidence,*,expected_binding,applied_profile,allowed_producers):
    """Reject legacy/relabelled/partial evidence before any path can pass."""
    _require(evidence.get('schema_version')=='private_lift_dynamic_witness_v4','fresh v4 witness required; legacy evidence cannot promote')
    rgb_valid=validate_reset_rgb_record(evidence.get('reset_rgb'))
    binding=evidence.get('binding',{})
    _require(binding.get('schema_version')=='private_lift_binding_v4','fresh v4 binding required')
    for key in ('build_manifest','config','profile','contract_helper','execution','native_binding','seed','protocol'):
        _require(key in expected_binding and binding.get(key)==expected_binding[key],'witness replay binding mismatch: '+key)
    _require(binding.get('helper') in allowed_producers,'untrusted dynamic producer helper binding')
    verify_binding_files(binding)
    _require(evidence.get('metadata',{}).get('applied_physics_profile')==applied_profile,'recomputed trusted native profile differs from witness profile')
    _require(type(evidence.get('seed')) is int and evidence['seed']>=0,'explicit nonnegative native seed required')
    params=evidence.get('parameters',{});_require(params==binding['protocol'],'witness parameters differ from bound producer protocol');_require(evidence['seed']==binding['seed'],'witness seed differs from bound native seed');phase_keys=(('initial_hold','initial_hold_steps'),('settle_open','settle_steps'),('approach','approach_steps'),('descend','descend_steps'),('close','close_steps'),('lift','lift_steps'),('grasp_hold','grasp_hold_steps'))
    expected=['initial_reset']
    for phase,key in phase_keys:
        count=params.get(key);_require(type(count) is int and count>0,'positive complete phase counts required: '+key)
        expected.extend([phase]*count)
    _require(params.get('protocol_version')=='reset_initial_hold_then_grasp_hold_v4','fresh initial_hold/grasp_hold protocol v4 required')
    for key in ('initial_hold_duration_s','grasp_hold_duration_s','stability_tail_duration_s'):
        _require(type(params.get(key)) in (int,float) and math.isfinite(params[key]) and params[key]>0,'positive bound observation duration required')
    _require(params['stability_tail_duration_s']<=min(params['initial_hold_duration_s'],params['grasp_hold_duration_s']),'tail observation window exceeds hold duration')
    delta=params.get('approach_and_lift_delta_m')
    _require(type(delta) in (int,float) and math.isfinite(delta) and delta>0,'positive finite motion parameter required')
    rows=evidence.get('rows',[])
    _require(isinstance(rows,list) and [r.get('phase') for r in rows]==expected,'complete ordered native phases required')
    hz=evidence.get('metadata',{}).get('control_freq_hz');dt=evidence.get('metadata',{}).get('physics_timestep_s')
    _require(type(hz) in (int,float) and math.isfinite(hz) and hz>0 and type(dt) in (int,float) and math.isfinite(dt) and 0<dt<=1/hz,'valid native timing parameters required')
    velocity_binding=binding['native_binding'].get('target_velocity_binding')
    _require(isinstance(velocity_binding,dict) and evidence.get('metadata',{}).get('target_velocity_binding')==velocity_binding,'actual target velocity binding required')
    initial_plan=binding['native_binding'].get('initial_hold_plan',{})
    original_shape=initial_plan.get('initial_current_action_shape');original_action=initial_plan.get('initial_current_action',[])
    _require(original_shape in ([1],[2]) and len(original_action)==original_shape[0] and all(type(v) in (int,float) and math.isfinite(v) for v in original_action),'actual Panda reset latent shape/value metadata required')
    previous=None;width=None;velocities_finite=True
    for index,row in enumerate(rows):
        timestamp=row.get('time');q=row.get('qpos')
        _require(type(timestamp) in (int,float) and math.isfinite(timestamp),'finite native timestamp required')
        if previous is not None:_require(timestamp>previous and math.isclose(timestamp-previous,1/hz,rel_tol=1e-6,abs_tol=1e-8),'strict native chronology/control timestep required')
        previous=timestamp
        _require(all(isinstance(row.get(key),list) and len(row[key])==2 and all(type(v) in (int,float) and math.isfinite(v) for v in row[key]) for key in ('gripper_qpos','gripper_actuator_ctrl')),'actual two-finger state/control observations required')
        latent=row.get('gripper_current_action');latent_width=original_shape[0] if index==0 else 2
        _require(isinstance(latent,list) and len(latent)==latent_width and all(type(v) in (int,float) and math.isfinite(v) for v in latent),'actual initial/active gripper latent shape mismatch')
        if index==0:_require(latent==original_action,'original reset gripper latent values changed')
        velocity=row.get('target_freebody_velocity',{})
        vectors=velocity.get('linear_qvel_m_s',[])+velocity.get('angular_qvel_rad_s',[])
        _require(len(velocity.get('linear_qvel_m_s',[]))==len(velocity.get('angular_qvel_rad_s',[]))==3 and all(v is None or type(v) in (int,float) and math.isfinite(v) for v in vectors),'complete native target velocity observations required')
        finite=all(v is not None for v in vectors);_require(velocity.get('finite') is finite,'velocity finite summary mismatch')
        velocities_finite=velocities_finite and finite
        _require(isinstance(q,list) and q and all(type(v) in (int,float) and math.isfinite(v) for v in q),'finite native qpos required')
        width=len(q) if width is None else width;_require(len(q)==width,'native trajectory dimensions changed')
        action=row.get('action')
        _require(action is None if index==0 else isinstance(action,list) and len(action)==7 and all(type(v) in (int,float) and math.isfinite(v) for v in action),'complete finite native action rows required')
    setup=evidence.get('metadata',{}).get('initial_hold_setup',{})
    plan=binding['native_binding'].get('initial_hold_plan',{})
    _require(plan.get('status')=='supported' and setup.get('status')=='supported' and setup.get('plan')==plan and setup.get('qpos_unchanged') is True and setup.get('time_unchanged') is True,'supported actual initial gripper hold mapping required')
    _require(setup.get('actual_sdk_zero_action')==[0.]*7 and all(math.isclose(a,b,rel_tol=0,abs_tol=1e-12) for a,b in zip(setup.get('actual_current_action',[]),plan['latent_targets'])) and len(setup.get('actual_current_action',[]))==2,'initial SDK zero action/latent mapping mismatch')
    _require(len(setup.get('actual_position_ctrl',[]))==2 and all(math.isclose(a,b,rel_tol=0,abs_tol=1e-12) for a,b in zip(setup['actual_position_ctrl'],plan['desired_position_ctrl'])),'initial native position-control mapping mismatch')
    indices=plan.get('joint_qpos_indices',[])
    _require(len(indices)==2 and len(set(indices))==2 and all(type(i) is int and 0<=i<width for i in indices),'actual initial gripper qpos binding required')
    _require(all(row['gripper_qpos']==[row['qpos'][i] for i in indices] for row in rows),'gripper observations differ from actual bound qpos')
    _require(plan.get('hold_action')==[0.]*7 and all(row['action']==plan['hold_action'] for row in rows if row['phase']=='initial_hold'),'initial_hold must preserve zero EE/gripper action')
    _require(all(all(math.isclose(a,b,rel_tol=0,abs_tol=1e-12) for a,b in zip(row['gripper_current_action'],plan['latent_targets'])) and all(math.isclose(a,b,rel_tol=0,abs_tol=1e-12) for a,b in zip(row['gripper_actuator_ctrl'],plan['desired_position_ctrl'])) for row in rows if row['phase']=='initial_hold'),'initial_hold control targets differ from actual initial gripper position')
    for phase in ('initial_hold','grasp_hold'):
        observed=hold_observations(rows,tail_duration_s=params['stability_tail_duration_s'],phase=phase)
        _require(evidence.get(phase+'_observations')==observed,'actual '+phase+' observations mismatch')
        if evidence.get('status')=='pass':_require(observed['observed_hold_duration_s']+1e-8>=params[phase+'_duration_s'],'declared '+phase+' duration not observed')
    if evidence.get('status')=='pass':
        _require(rgb_valid and velocities_finite,'RGB and finite velocity observations required for candidate pass')
    return {phase:[row for row in rows if row['phase']==phase] for phase in ('initial_reset',*(p for p,k in phase_keys))}


def derive_native_profile(model,data,body,robot_root,trusted_profile):
    """Apply only externally supplied caps to freshly derived native pair IDs."""
    import numpy as np
    from task_generator.geometry import transform_bounds
    from runtime_plugins.tg_generated_env.native_domain import native_physical_geoms
    _require(trusted_profile.get('stage')=='calibration_caps_not_production_thresholds','explicit trusted calibration caps required')
    profile=dict(trusted_profile);robot_cap=profile.pop('robot_scene_cap_m')
    _require(type(robot_cap) in (int,float) and math.isfinite(robot_cap) and robot_cap>=0,'invalid trusted robot cap')
    object_geoms=set(native_physical_geoms(model,body));_require(object_geoms,'actual object collision geometry missing')
    robot_bodies={robot_root}
    while True:
        expanded=robot_bodies|{i for i in range(1,model.nbody) if int(model.body_parentid[i]) in robot_bodies}
        if expanded==robot_bodies:break
        robot_bodies=expanded
    robot_geoms={g for g in range(model.ngeom) if int(model.geom_bodyid[g]) in robot_bodies}
    allowances=dict(profile.get('allowed_contact_depth_m',{}))
    _require(all(isinstance(key,str) and len(key.split(':'))==2 and all(x.isdigit() for x in key.split(':')) and 0<=int(key.split(':')[0])<int(key.split(':')[1])<model.ngeom and type(value) in (int,float) and math.isfinite(value) and value>=0 for key,value in allowances.items()),'invalid trusted native pair allowance')
    rotation=data.xmat[body].reshape(3,3);lows=[];highs=[]
    for geom in sorted(object_geoms):
        local=model.geom_aabb[geom];basis=rotation.T@data.geom_xmat[geom].reshape(3,3);position=rotation.T@(data.geom_xpos[geom]-data.xpos[body])
        lo,hi=transform_bounds(list(map(float,local[:3])),list(map(float,local[3:])),basis.tolist(),position.tolist());lows.append(lo);highs.append(hi)
    feature=float(np.min(np.max(highs,axis=0)-np.min(lows,axis=0)));_require(math.isfinite(feature) and feature>0,'invalid actual native feature')
    object_cap=min(.003,.05*feature)
    for i in range(model.ngeom):
        for j in range(i+1,model.ngeom):
            if i in robot_geoms or j in robot_geoms:allowances.setdefault(f'{i}:{j}',robot_cap)
            elif i in object_geoms or j in object_geoms:allowances.setdefault(f'{i}:{j}',object_cap)
    profile.update(allowed_contact_depth_m=allowances,target_feature_m=feature,target_nonrobot_pair_cap_m=object_cap)
    return profile


def capture_binding(bundle,profile_path,helper_path,env,model,data,body,robot,seed):
    """Bind actual inputs and executing sources, not labels in a witness file."""
    import sys
    import task_generator
    import numpy as np
    from runtime_plugins.freeze_code import verify_code
    from task_generator.importers.native_check import FIELDS
    from task_proposer.artifacts import file_ref,read_ref
    from task_proposer.identity import canonical
    build=file_ref(bundle/'build-manifest.json');manifest=read_ref(build)
    _require(env._tg['config']==read_ref(manifest['config']) and env._tg['binding_map']==manifest['binding_map'],'actual native config/bindings differ from supplied build')
    code=Path(task_generator.__file__).resolve().parent.parent;frozen=verify_code(code)
    runtime=Path(sys.prefix).resolve().parent;isolation=file_ref(runtime/'isolation-manifest.json');identity=read_ref(isolation)
    _require(identity.get('execution_mode')=='frozen_code' and identity.get('outer_code_sha256')==frozen['code_sha256'] and Path(identity['isolated_root']).resolve()==runtime,'actual isolated frozen runtime required')
    names=('task_generator.kinematics','task_generator.physics','task_generator.geometry','task_proposer.contracts','runtime_plugins.tg_generated_env.native_domain','cap_harness','libero','robosuite','mujoco','numpy',type(env).__module__,type(robot.controller).__module__)
    origins={}
    for name in names:
        path=Path(importlib.import_module(name).__file__).resolve()
        if name.startswith(('task_generator.','task_proposer.','runtime_plugins.')):_require(path.is_relative_to(code),'mutable checker import origin')
        if name=='cap_harness':_require(path.is_relative_to(runtime/'src'),'mutable harness import origin')
        origins[name]=file_ref(path)
    native={field:np.asarray(getattr(model,field)).tolist() for field in FIELDS}
    pads=robot.gripper.important_geoms
    from runtime_plugins.tg_generated_env.native_domain import native_physical_geoms
    binding=dict(schema_version='private_lift_binding_v4',seed=seed,protocol=native_protocol(robot.controller.control_freq),build_manifest=build,config=manifest['config'],profile=file_ref(profile_path),helper=file_ref(helper_path),contract_helper=file_ref(Path(__file__)),execution=dict(code_manifest=file_ref(code/'runtime-code-manifest.json'),isolation_manifest=isolation,python=file_ref(sys.executable),origins=origins),native_binding=dict(initial_hold_plan=panda_initial_hold_plan(model,data,robot),target_velocity_binding=target_velocity_binding(model,body,calibration_subject(env._tg['config']),env._tg['binding_map']),model_fields_sha256=hashlib.sha256(canonical(native).encode()).hexdigest(),initial_qpos_sha256=hashlib.sha256(canonical(data.qpos.tolist()).encode()).hexdigest(),native_bindings=env._tg['binding_map'],pad_names=[pads['left_fingerpad'],pads['right_fingerpad']],object_geom_ids=sorted(native_physical_geoms(model,body)),geom_names=[model.geom(i).name for i in range(model.ngeom)]))
    verify_binding_files(binding)
    return binding


def check_continuous_approach(model,data,site,robot_joints,qids,rows,parameters,*,sweep,forward):
    """One independent robot-only candidate with nonrobot state fixed throughout.

    It deliberately does not reconstruct recorded object motion or claim a
    connection through closure to the separate measured grasp state.
    """
    _require(rows,'nonempty continuous approach candidate required')
    paths=[]
    for row in rows:
        target=data.qpos.copy()
        for index in qids:target[index]=row['qpos'][index]
        result=sweep(model,data,site,robot_joints,target,parameters=parameters)
        paths.append(dict(phase=row['phase'],time=row['time'],result=result))
        for index in qids:data.qpos[index]=target[index]
        forward(model,data)
    return paths


def main(*,vertical=False,helper_path=None):
    p=argparse.ArgumentParser();p.add_argument('--bundle',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--seed',type=int,default=1001);p.add_argument('--profile',type=Path,required=True)
    a=p.parse_args()
    from task_proposer.artifacts import file_ref,read_ref
    profile_ref=file_ref(a.profile);profile=read_ref(profile_ref)
    source_build=read_ref(file_ref(a.bundle/'build-manifest.json'))
    requested_subject=calibration_subject(read_ref(source_build['config']))
    from runtime_plugins.tg_generated_env import native_benchmark
    from runtime_plugins.tg_generated_env.native_domain import register_native_problem
    from task_generator.geometry import transform_bounds,body_collision_bounds
    from task_generator.kinematics import _rotation_error
    from task_generator.physics import measure_native,judge_native
    from task_proposer.contracts import require
    import mujoco
    import numpy as np
    register_native_problem();module=native_benchmark().__name__.rsplit('.',1)[0]
    wrapper=importlib.import_module(module+'.envs').OffScreenRenderEnv(bddl_file_name=str(a.bundle/'task.bddl'),camera_heights=64,camera_widths=64)
    rows=[]
    try:
        wrapper.seed(a.seed);reset_observation=wrapper.reset();env=wrapper.env
        require(env._tg['calibration_only'],'helper is not a production verifier')
        require(env._tg['config']['definition']['family']=='F01','Lift calibration family required')
        subject=calibration_subject(env._tg['config']);require(subject==requested_subject,'native calibration subject changed')
        obj=env.get_object(subject);body=env.sim.model.body_name2id(obj.root_body)
        model=env.sim.model._model;data=env.sim.data._data;robot=env.robots[0];site=int(robot.eef_site_id)
        controller=robot.controller
        require(type(controller).__name__=='OperationalSpaceController' and controller.control_dim==6
                and controller.use_delta and controller.impedance_mode=='fixed' and env.action_dim==7,
                'unsupported native calibration controller')
        require(np.array_equal(controller.input_max,np.ones(6)) and np.array_equal(controller.input_min,-np.ones(6))
                and np.array_equal(controller.output_min,-controller.output_max),'unsupported controller action scaling')
        pads=robot.gripper.important_geoms
        pad_names=[pads['left_fingerpad'],pads['right_fingerpad']]
        pad_ids=[[env.sim.model.geom_name2id(name) for name in names] for names in pad_names]
        object_geoms=set(body_collision_bounds(model,data,body)['geom_ids'])
        trusted_profile=profile
        profile=derive_native_profile(model,data,body,env.sim.model.body_name2id(robot.robot_model.root_body),trusted_profile)
        binding=capture_binding(a.bundle,a.profile,Path(__file__) if helper_path is None else helper_path,env,model,data,body,robot,a.seed)
        require(binding['profile']==profile_ref,'trusted profile changed before native capture')
        reset_rgb=save_reset_rgb(reset_observation,a.output.with_suffix('.reset-rgb.npz'))
        velocity_binding=binding['native_binding']['target_velocity_binding'];protocol=binding['protocol'];initial_plan=binding['native_binding']['initial_hold_plan']
        def record(phase,action=None):
            goal=env.observe_generated_goal();physics=measure_native(model,data,[body])
            contacts=[];bilateral=[False,False]
            for index in range(data.ncon):
                c=data.contact[index];pair={int(c.geom1),int(c.geom2)}
                if not pair.intersection(object_geoms):continue
                force=np.zeros(6);mujoco.mj_contactForce(model,data,index,force)
                contacts.append(dict(pair=sorted(pair),signed_distance_m=float(c.dist),normal_force_n=float(force[0])))
                for side,ids in enumerate(pad_ids):
                    if pair.intersection(ids) and float(c.dist)<=0 and float(force[0])>0:bilateral[side]=True
            physical_checks=None if profile is None else judge_native(physics,profile)
            rows.append(dict(gripper_qpos=[float(data.qpos[i]) for i in initial_plan.get('joint_qpos_indices',[])],gripper_actuator_ctrl=[float(data.ctrl[i]) for i in initial_plan.get('actuator_ids',[])],gripper_current_action=np.asarray(getattr(robot.gripper,'current_action',[])).tolist(),target_freebody_velocity=sample_target_velocity(data.qvel,velocity_binding),phase=phase,action=None if action is None else np.asarray(action).tolist(),bilateral_contact=all(bilateral),object_contacts=contacts,physical_checks=physical_checks,time=float(data.time),eef=data.site_xpos[site].tolist(),object_position=data.xpos[body].tolist(),grasped=bool(env._check_grasp(robot.gripper,obj.contact_geoms)),gripper_contact=bool(env.check_contact(robot.gripper,obj)),goal=goal,physics=physics,qpos=data.qpos.tolist()))
            return goal['success']
        def step(action,phase):wrapper.step(action);return record(phase,action)
        initial_goal=record('initial_reset')
        require(not initial_goal,'calibration task initially solved')
        initial_setup=apply_initial_hold(initial_plan,data,robot)
        if initial_setup['status']!='supported':raise UnsupportedInitialHold(initial_setup)
        hold_action=np.zeros(env.action_dim)
        for _ in range(protocol['initial_hold_steps']):step(hold_action,'initial_hold')
        idle=np.zeros(env.action_dim);idle[-1]=-1
        for _ in range(20):step(idle,'settle_open')
        bounds=body_collision_bounds(model,data,body);object_rotation=data.xmat[body].reshape(3,3).copy()
        lower=np.full(3,np.inf);upper=-lower
        for g in bounds['geom_ids']:
            center=list(map(float,model.geom_aabb[g,:3]));half=list(map(float,model.geom_aabb[g,3:]));rotation=object_rotation.T@data.geom_xmat[g].reshape(3,3);translation=object_rotation.T@(data.geom_xpos[g]-data.xpos[body])
            lo,hi=transform_bounds(center,half,rotation.tolist(),translation.tolist());lower=np.minimum(lower,lo);upper=np.maximum(upper,hi)
        pads=robot.gripper.important_geoms
        pad_names=[pads['left_fingerpad'],pads['right_fingerpad']]
        pad_ids=[[env.sim.model.geom_name2id(name) for name in names] for names in pad_names]
        centers=[np.mean(data.geom_xpos[ids],axis=0) for ids in pad_ids]
        start_rotation=data.site_xmat[site].reshape(3,3).copy()
        midpoint_local=start_rotation.T@((centers[0]+centers[1])/2-data.site_xpos[site])
        jaw=centers[0]-centers[1];desired=object_rotation[:,int(np.argmin((upper-lower)[:2]))]
        yaw=math.atan2(desired[1],desired[0])-math.atan2(jaw[1],jaw[0])
        zrot=np.array([[math.cos(yaw),-math.sin(yaw),0],[math.sin(yaw),math.cos(yaw),0],[0,0,1]])
        target_rotation=zrot@start_rotation
        if vertical:
            local_jaw=start_rotation.T@jaw;local_jaw[2]=0;local_jaw/=np.linalg.norm(local_jaw)
            world_jaw=desired.copy();world_jaw[2]=0;world_jaw/=np.linalg.norm(world_jaw)
            local_z=np.array([0.,0.,1.]);world_z=np.array([0.,0.,-1.])
            target_rotation=np.column_stack([world_jaw,np.cross(world_z,world_jaw),world_z])@np.column_stack([local_jaw,np.cross(local_z,local_jaw),local_z]).T
        center=data.xpos[body]+object_rotation@((lower+upper)/2)
        grasp=center-target_rotation@midpoint_local
        # A higher source-geometry grasp candidate avoids the table with thin
        # objects; object pose/config and physical parameters stay unchanged.
        grasp[2]+=(upper[2]-lower[2])/4
        metadata=dict(initial_hold_setup=initial_setup,target_velocity_binding=velocity_binding,applied_physics_profile=profile,pad_geom_ids=pad_ids,object_geom_ids=sorted(object_geoms),controller=type(controller).__name__,control_dim=controller.control_dim,use_delta=controller.use_delta,impedance_mode=controller.impedance_mode,input_min=controller.input_min.tolist(),input_max=controller.input_max.tolist(),output_min=controller.output_min.tolist(),control_freq_hz=controller.control_freq,physics_timestep_s=float(model.opt.timestep),controller_source_sha256=hashlib.sha256(Path(inspect.getfile(type(controller))).read_bytes()).hexdigest(),output_max=np.asarray(controller.output_max).tolist(),source_pad_names=pad_names,pad_midpoint_eef_local_m=midpoint_local.tolist(),native_object_local_bounds_m=[lower.tolist(),upper.tolist()],target_rotation=target_rotation.tolist(),grasp_eef_target_m=grasp.tolist())
        def move(target,grip,phase,count):
            for _ in range(count):
                action=np.zeros(env.action_dim);delta=target-data.site_xpos[site]
                angular,_=_rotation_error(target_rotation,data.site_xmat[site].reshape(3,3))
                action[:3]=np.clip(delta/np.asarray(controller.output_max)[:3],-1,1)
                action[3:6]=np.clip(angular/np.asarray(controller.output_max)[3:6],-1,1);action[-1]=grip
                step(action,phase)
            return float(np.linalg.norm(target-data.site_xpos[site]))
        errors={}
        errors['approach']=move(grasp+np.array([0,0,.12]),-1,'approach',80)
        errors['descend']=move(grasp,-1,'descend',80)
        errors['close']=move(grasp,1,'close',40)
        errors['lift']=move(grasp+np.array([0,0,.12]),1,'lift',100)
        errors['grasp_hold']=move(grasp+np.array([0,0,.12]),1,'grasp_hold',protocol['grasp_hold_steps'])
        held=rows[-protocol['grasp_hold_steps']:];observed=all(row['goal']['success'] and row['grasped'] and row['bilateral_contact'] for row in held)
        physical_pass=profile is not None and all(all(c['status']=='pass' for c in row['physical_checks']) for row in rows)
        initial_hold=hold_observations(rows,tail_duration_s=protocol['stability_tail_duration_s'],phase='initial_hold')
        grasp_hold=hold_observations(rows,tail_duration_s=protocol['stability_tail_duration_s'],phase='grasp_hold')
        velocity_finite=all(row['target_freebody_velocity']['finite'] for row in rows)
        passed=observed and physical_pass and reset_rgb['status']=='pass' and velocity_finite and all(value['observed_hold_duration_s']+1e-8>=protocol[key+'_duration_s'] for key,value in [('initial_hold',initial_hold),('grasp_hold',grasp_hold)])
        reason='native_dynamic_lift_hold_physics_and_rgb_candidate_witness' if passed else 'reset_rgb_invalid_or_missing' if reset_rgb['status']!='pass' else 'target_velocity_nonfinite' if not velocity_finite else 'physical_profile_or_validity_missing' if observed else 'finite_dynamic_lift_search_no_witness'
        result=dict(schema_version='private_lift_dynamic_witness_v4',reset_rgb=reset_rgb,initial_hold_observations=initial_hold,grasp_hold_observations=grasp_hold,prototype_scope='single_subject_single_lift_condition',binding=binding,status='pass' if passed else 'unknown',reason=reason,seed=a.seed,initial_goal_false=not initial_goal,goal_contact_observed=observed,physics_status='unknown' if profile is None else 'pass' if physical_pass else 'fail',profile_ref=None if a.profile is None else dict(path=str(a.profile.resolve()),sha256=hashlib.sha256(a.profile.read_bytes()).hexdigest()),profile_enabled=False,qualified=False,scope='private_calibration_caps_dynamic_candidate_witness_not_environment_qualification',parameters=protocol,metadata=metadata,phase_errors_m=errors,rows=rows)
        validate_dynamic_witness(result,expected_binding=binding,applied_profile=profile,allowed_producers=[binding['helper']])
        verify_binding_files(binding)
    except UnsupportedInitialHold as unsupported:
        result=dict(schema_version='private_lift_dynamic_diagnostic_v4',status='unknown',reason='unsupported_initial_gripper_hold_mapping',seed=a.seed,qualified=False,profile_enabled=False,binding=binding,reset_rgb=reset_rgb,initial_hold_setup=unsupported.observation,rows=rows,phase_errors_m={},scope='diagnostic_only_no_complete_initial_hold_or_grasp_protocol')
    finally:wrapper.close()
    a.output.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd=os.open(a.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as out:json.dump(result,out,allow_nan=False)
    print(json.dumps({k:result[k] for k in ('status','reason','seed','phase_errors_m')}))

if __name__=='__main__':main()
