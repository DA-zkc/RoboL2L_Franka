"""Geometry-sized local witnesses, with no path from reset or full-task claim."""
from runtime_plugins.tg_generated_env.profile_binding import condition_profile
import math
from task_proposer.contracts import require


def measure_local_approach(context,grasp,site,arm,*,parameters,heartbeat):
    """An actual candidate's complete preapproach/contact interval; never RRT."""
    import numpy as np
    import mujoco
    from .kinematics import clone_native_data,find_pose_witness,check_local_sweep
    heartbeat();model=context.model;contact=clone_native_data(model,context.data)
    q=np.asarray(grasp['approach_qpos'],dtype=float)
    require(q.shape==contact.qpos.shape and np.isfinite(q).all(),'actual contact configuration required')
    contact.qpos[:]=q;mujoco.mj_forward(model,contact)
    candidate=grasp.get('candidate',{});pose=candidate.get('pose',{});approach=candidate.get('approach_pose',{})
    def missing(reason):
        return dict(key_poses=dict(status='unknown',reason=reason,iterations=0,samples_checked=0),local_path=dict(status='unknown',reason=reason,samples_checked=0),reference_qpos=q.tolist(),operation_interval=dict(kind='source_gripper_approach',source_basis=dict(candidate_id=candidate.get('candidate_id')),start={},end={},complete_required_interval=False))
    try:delta=np.asarray(approach['position_m'],dtype=float)-np.asarray(pose['position_m'],dtype=float)
    except (KeyError,TypeError,ValueError):return missing('source_preapproach_geometry_missing')
    distance=float(np.linalg.norm(delta))
    if delta.shape!=(3,) or not np.isfinite(delta).all() or not math.isfinite(distance) or distance<=0:return missing('source_preapproach_geometry_missing')
    origin=contact.site_xpos[site].copy();target=origin+delta
    rotation=contact.site_xmat[site].reshape(3,3).copy()
    step=float(parameters['sweep_translation_step_m'])
    require(math.isfinite(step) and step>0,'positive local continuation step required')
    count=max(1,math.ceil(distance/step))
    budget=parameters['attempts']*parameters['max_iterations']
    current=contact;iterations=0;samples=0;segments=[];reason='local_continuation_budget_exhausted'
    # The old endpoint search's total IK allowance is shared by the entire
    # continuation. Each waypoint starts at the preceding measured solution;
    # there are no random restarts, optimizer fallback, or global route search.
    for index in range(1,count+1):
        remaining=budget-iterations
        if remaining<=0:break
        local_parameters=dict(parameters,attempts=1,max_iterations=min(parameters['max_iterations'],remaining))
        heartbeat()
        ik=find_pose_witness(model,current,site,arm,origin+delta*(index/count),parameters=local_parameters,seed=context.seed,target_rotation=rotation)
        iterations+=ik.get('iterations',0)
        segment=dict(index=index,ik=ik);segments.append(segment)
        if ik['status']!='pass':
            reason='local_continuation_ik_collision' if ik.get('collision_rejections') else 'local_continuation_ik_miss'
            break
        following=clone_native_data(model,current);following.qpos[:]=ik['qpos'];mujoco.mj_forward(model,following)
        heartbeat();outward=check_local_sweep(model,current,site,arm,following.qpos,parameters=parameters)
        segment['outward']=outward;samples+=outward['samples_checked']
        if outward['status']!='pass':reason=outward['reason'];break
        heartbeat();execution=check_local_sweep(model,following,site,arm,current.qpos,parameters=parameters)
        segment['execution']=execution;samples+=execution['samples_checked']
        if execution['status']!='pass':reason=execution['reason'];break
        current=following
    complete=len(segments)==count and segments[-1].get('execution',{}).get('status')=='pass'
    status='pass' if complete else 'unknown'
    if complete:reason='actual_geometry_sized_local_continuation'
    interval=dict(kind='source_gripper_approach',source_basis=dict(candidate_id=candidate.get('candidate_id'),candidate=candidate,distance_m=distance,required_distance_m=distance,axis_world=(-delta/distance).tolist(),reference_point='site',required_start_position_m=target.tolist(),required_end_position_m=origin.tolist(),measured_samples_checked=samples),start=dict(site_position_m=target.tolist(),position_m=target.tolist()),end=dict(qpos=q.tolist(),site_position_m=origin.tolist(),position_m=origin.tolist()),complete_required_interval=complete)
    measured_iterations=iterations+grasp.get('approach_ik',{}).get('iterations',0)
    key=dict(status=status,reason='actual_contact_and_preapproach_ik' if complete else reason,iterations=measured_iterations,samples_checked=measured_iterations,witness=segments[-1]['ik'] if segments else {},contact_qpos=q.tolist())
    path=dict(status=status,reason=reason,samples_checked=samples,segments=segments,ik_iterations=iterations,ik_iteration_budget=budget,required_segments=count)
    result=dict(key_poses=key,local_path=path,reference_qpos=q.tolist(),operation_interval=interval)
    if complete:
        interval['start']=dict(qpos=current.qpos.tolist(),site_position_m=current.site_xpos[site].tolist(),position_m=current.site_xpos[site].tolist())
        result['retreat_qpos']=current.qpos.tolist()
    return result



def functional_intervals(context,condition,terminal,functional,morphology,*,parameters):
    """Complete local payload regions from real support/entry/bore/shaft frames."""
    import numpy as np
    from runtime_plugins.tg_generated_env.parts import collision_bounds_in_frame
    model=context.model;subject=condition['subject'].split('.')[0];binding=context.bindings[subject];records=functional.get('records',[]);predicate=condition['predicate']
    free=[j for j in binding['joint_ids'] if model.jnt_type[j]==0]
    if len(free)!=1:return dict(status='unknown',reason='local_payload_free_joint_missing',candidates=[])
    joint=free[0];address=int(model.jnt_qposadr[joint]);candidates=[]
    def add(axis,distance,basis,kind,sign=1):
        axis=np.asarray(axis,dtype=float);distance=float(distance)
        if axis.shape!=(3,) or not np.isfinite(axis).all() or not math.isfinite(distance) or distance<=0 or abs(float(np.linalg.norm(axis))-1)>1e-8:return
        end=terminal.qpos.copy();start=end.copy();start[address:address+3]+=axis*distance*sign
        basis=dict(basis,required_distance_m=distance,axis_world=(-axis*sign).tolist(),reference_point='payload_body',required_start_position_m=start[address:address+3].tolist(),required_end_position_m=end[address:address+3].tolist())
        candidates.append(dict(kind=kind,sign=sign,axis=axis.tolist(),distance_m=distance,joint_id=joint,start_qpos=start.tolist(),end_qpos=end.tolist(),source_basis=dict(basis,subject_geom_ids=sorted(binding['geom_ids'].values()),distance_m=distance)))
    if predicate in ('on_released','stack_stable','inside_released'):
        kind='cavity' if predicate=='inside_released' else 'support'
        for record in records:
            if record.get('kind')!=kind or record.get('entity')==subject:continue
            try:
                frame=np.asarray(record['frame']['rotation'],dtype=float);origin=np.asarray(record['frame']['position_m'],dtype=float)
                if frame.shape!=(3,3) or not np.isfinite(frame).all() or not np.isfinite(origin).all():continue
                axis=frame[:,2]
                if float(axis@model.opt.gravity)>=0:continue
                bounds=collision_bounds_in_frame(model,terminal,binding['body_id'],origin=origin,rotation=frame)
                lower=float(bounds['lower_m'][2]);upper=float(bounds['upper_m'][2]);plane=float(record['dimensions']['entry_upper_m'][2]) if kind=='cavity' else 0.
                clearance=max(upper-lower,float(morphology['approach_distance_m']))
                add(axis,max(0.,plane-lower)+clearance,dict(record=record,payload_bounds_in_functional_frame=bounds,plane_m=plane,clearance_m=clearance),'released_payload_entry')
            except (KeyError,TypeError,ValueError):continue
    elif predicate in ('inserted','threaded','hung'):
        bore=next((r for r in records if r.get('kind')=='bore'),None);shaft=next((r for r in records if r.get('kind')=='shaft'),None)
        if bore and shaft:
            try:
                frame=np.asarray(bore['frame']['rotation'],dtype=float);origin=np.asarray(bore['frame']['position_m'],dtype=float)
                bounds=collision_bounds_in_frame(model,terminal,binding['body_id'],origin=origin,rotation=frame)
                axis=frame[:,2];shaft_frame=np.asarray(shaft['frame']['rotation'],dtype=float)
                center=float(axis@(np.asarray(shaft['frame']['position_m'])-origin));dimensions=shaft['dimensions'];half=float(dimensions['half_length_m']);wall=float(bore['dimensions']['half_thickness_m']);tolerance=float(bore['certificate']['geometry_tolerance_m'])
                projection=shaft_frame.T@axis;section=dimensions.get('cross_section',{})
                if dimensions.get('primitive')=='capsule':extent=float(dimensions['segment_half_length_m'])*abs(float(projection[2]))+float(section['radius_m'])
                elif section.get('kind')=='rectangle':extent=half*abs(float(projection[2]))+sum(abs(float(projection[i]))*float(section['half_extents_m'][i]) for i in (0,1))
                elif section.get('kind')=='circle':extent=half*abs(float(projection[2]))+float(section['radius_m'])*float(np.linalg.norm(projection[:2]))
                elif float(np.linalg.norm(projection[:2]))<1e-12:extent=half*abs(float(projection[2]))
                else:extent=None
                if extent is not None and half>0 and wall>0 and math.isfinite(tolerance) and tolerance>0:
                    moving_bore=bore['entity']==subject
                    for sign in (-1,1):
                        # Translate the moving functional part until its entire
                        # projected interval is beyond the actual opposite face.
                        distance=max(0.,extent+wall+(sign*center if moving_bore else -sign*center))+tolerance
                        add(axis,distance,dict(bore=bore,shaft=shaft,payload_bounds_in_functional_frame=bounds,projected_shaft_interval_m=[center-extent,center+extent],bore_interval_m=[-wall,wall],source_geometry_tolerance_m=tolerance,moving_functional_part='bore' if moving_bore else 'shaft'),'functional_axial_operation',sign)
            except (KeyError,TypeError,ValueError):pass
    elif predicate=='lifted_held':
        profile=condition_profile(context.profiles,condition);gravity=np.asarray(model.opt.gravity);norm=float(np.linalg.norm(gravity))
        if norm>0 and float(profile.get('lift_clearance_m',0))>0:
            # The full requested lift interval ends at the constructed target.
            add(gravity/norm,float(profile['lift_clearance_m']),dict(profile=profile,gravity=gravity.tolist()),'held_lift_operation')
    return dict(status='pass' if candidates else 'unknown',reason='source_functional_complete_local_intervals' if candidates else 'required_functional_local_interval_missing',candidates=candidates)


def check_payload_interval(context,interval,*,parameters,heartbeat,reference_qpos=None,robot_joint_ids=()):
    """Entire rigid payload interval with all robot/background collisions present.

    Released passage is a kinematic space witness, not a simulated drop or a
    claim that the body was dynamically released from the entry hand pose.
    """
    import numpy as np
    import mujoco
    from .kinematics import clone_native_data,check_free_body_sweep
    model=context.model;joint=interval['joint_id'];address=int(model.jnt_qposadr[joint]);source=clone_native_data(model,context.data)
    source.qpos[:]=interval['start_qpos']
    if reference_qpos is not None:
        reference=np.asarray(reference_qpos,dtype=float);expected=np.asarray(interval['start_qpos'])
        require(reference.shape==source.qpos.shape and np.isfinite(reference).all(),'invalid local robot reference')
        allowed=set(range(address,address+7))|{int(model.jnt_qposadr[j]) for j in robot_joint_ids}
        others=[i for i in range(model.nq) if i not in allowed]
        require(np.array_equal(reference[others],expected[others]),'local interval cannot move background coordinates')
        source.qpos[:]=reference;source.qpos[address:address+7]=expected[address:address+7]
    mujoco.mj_forward(model,source);heartbeat()
    destination=np.asarray(interval['end_qpos'])[address:address+7]
    result=check_free_body_sweep(model,source,joint,destination,parameters=parameters)
    end=source.qpos.copy();end[address:address+7]=destination
    return dict(result,reference_qpos=source.qpos.tolist(),operation_interval=dict(kind=interval['kind'],source_basis=dict(interval['source_basis'],measured_samples_checked=result['samples_checked']),start=dict(qpos=source.qpos.tolist(),position_m=source.qpos[address:address+3].tolist()),end=dict(qpos=end.tolist(),position_m=destination[:3].tolist()),complete_required_interval=True),scope='necessary_local_payload_space_not_executed_release')


def measure_attached_local(context,grasp,interval,morphology,*,parameters,heartbeat):
    """Actual target contact to geometry-defined local entry; no reset connection."""
    import numpy as np
    import mujoco
    from .kinematics import clone_native_data,find_pose_witness,check_attached_sweep
    from runtime_plugins.tg_generated_env.native_domain import native_physical_geoms
    model=context.model;wrapper=context.entry.sim.model;robot=context.entry.robots[0]
    site=int(wrapper.site_name2id(morphology['site_name']));arm=[int(wrapper.joint_name2id(n)) for n in robot.robot_model.joints];qids=[int(model.jnt_qposadr[j]) for j in arm]
    joint=interval['joint_id'];body=int(model.jnt_bodyid[joint]);address=int(model.jnt_qposadr[joint]);held=clone_native_data(model,context.data);held.qpos[:]=grasp['qpos'];mujoco.mj_forward(model,held)
    rotation=held.site_xmat[site].reshape(3,3).copy();relative_position=rotation.T@(held.xpos[body]-held.site_xpos[site]);relative_rotation=rotation.T@held.xmat[body].reshape(3,3)
    def project(native,data):
        rot=data.site_xmat[site].reshape(3,3);data.qpos[address:address+3]=data.site_xpos[site]+rot@relative_position
        quat=np.empty(4);mujoco.mju_mat2Quat(quat,(rot@relative_rotation).reshape(9));data.qpos[address+3:address+7]=quat
    displacement=np.asarray(interval['start_qpos'])[address:address+3]-np.asarray(interval['end_qpos'])[address:address+3]
    heartbeat();ik=find_pose_witness(model,held,site,arm,held.site_xpos[site]+displacement,parameters=parameters,seed=context.seed,target_rotation=rotation,state_projector=project)
    key=dict(status=ik['status'],reason='actual_local_attached_endpoint_ik' if ik['status']=='pass' else ik['reason'],iterations=ik.get('iterations',0)+grasp.get('approach_ik',{}).get('iterations',0),samples_checked=ik.get('iterations',0)+grasp.get('approach_ik',{}).get('iterations',0),witness=ik,contact_qpos=held.qpos.tolist())
    operation=dict(kind=interval['kind'],source_basis=interval['source_basis'],start=dict(qpos=ik.get('qpos',[]),position_m=np.asarray(interval['start_qpos'])[address:address+3].tolist()),end=dict(qpos=held.qpos.tolist(),position_m=held.qpos[address:address+3].tolist()),complete_required_interval=ik['status']=='pass')
    if ik['status']!='pass':return dict(key_poses=key,local_path=dict(status='unknown',reason='local_attached_endpoint_ik_miss',samples_checked=0),object_sweep=dict(status='unknown',reason='local_attached_endpoint_ik_miss',samples_checked=0),reference_qpos=held.qpos.tolist(),operation_interval=operation)
    bindings=dict(object_joint_id=joint,pad_geom_groups=[[int(wrapper.geom_name2id(n)) for n in names] for names in morphology['pad_geom_groups']],object_geom_ids=native_physical_geoms(model,body),gripper_root_body_id=int(wrapper.body_name2id(robot.gripper.root_body)),parameters=parameters)
    destination=held.qpos.copy();destination[qids]=np.asarray(ik['qpos'])[qids]
    heartbeat();outward=check_attached_sweep(model,held,site,arm,destination,**bindings)
    samples=outward['samples_checked'];execution=None
    if outward['status']=='pass':
        entry=clone_native_data(model,held);entry.qpos[:]=outward['qpos'];mujoco.mj_forward(model,entry)
        reverse=entry.qpos.copy();reverse[qids]=held.qpos[qids]
        heartbeat();execution=check_attached_sweep(model,entry,site,arm,reverse,**bindings);samples+=execution['samples_checked']
        operation['start']=dict(qpos=entry.qpos.tolist(),position_m=entry.xpos[body].tolist())
    passed=outward['status']=='pass' and execution is not None and execution['status']=='pass'
    result=dict(status='pass' if passed else 'unknown',reason='actual_complete_local_attached_sweep' if passed else outward['reason'] if outward['status']!='pass' else execution['reason'],samples_checked=samples,outward=outward,execution=execution,attachment=bindings,scope='necessary_local_attached_operation_not_path_from_reset')
    operation['source_basis']=dict(operation['source_basis'],measured_samples_checked=samples)
    return dict(key_poses=key,local_path=result,object_sweep=result,reference_qpos=held.qpos.tolist(),operation_interval=operation)
