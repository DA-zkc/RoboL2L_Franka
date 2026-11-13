"""Lazy source-contact reuse across complete shared target alternatives."""
import copy
import json
import itertools


class TransportMemo:
    """One fixed predecessor/model/seed only; never a cross-context cache.

    measure_attached_transport uses the actual grasp qpos, subject destination
    world frame and complete parameters. Other final-stage entities are not
    installed in its carried scene. Cache copies prevent evidence mutation.
    """
    def __init__(self):self.results={}

    def measure(self,subject,grasp,target_pose,parameters,compute):
        key=json.dumps([subject,grasp['qpos'],target_pose,parameters],sort_keys=True,allow_nan=False)
        if key not in self.results:self.results[key]=copy.deepcopy(compute())
        return copy.deepcopy(self.results[key])


def measure_source_approach(context,before,site,arm,grasp,*,parameters,heartbeat):
    """Check an actual source preapproach corridor, retaining the full original fallback."""
    import math
    import numpy as np
    import mujoco
    from task_generator.kinematics import clone_native_data,check_local_sweep,find_pose_witness
    from task_generator.path_search import find_local_path
    from task_proposer.contracts import require
    heartbeat();model=context.model;wrapper=context.entry.sim.model
    fingers=[int(wrapper.joint_name2id(n)) for n in context.entry.robots[0].gripper.joints]
    require(all(model.jnt_type[j] in (2,3) for j in fingers),'source gripper requires actual scalar joints')
    opened=clone_native_data(model,before);target=np.asarray(grasp['approach_qpos'],dtype=float);aperture=None
    if any(opened.qpos[int(model.jnt_qposadr[j])]!=target[int(model.jnt_qposadr[j])] for j in fingers):
        for j in fingers:opened.qpos[int(model.jnt_qposadr[j])]=target[int(model.jnt_qposadr[j])]
        limits=dict(parameters,sweep_joint_step=min(parameters['sweep_joint_step'],parameters['sweep_translation_step_m'],parameters['sweep_rotation_step_rad']))
        heartbeat();aperture=check_local_sweep(model,before,site,fingers,opened.qpos,parameters=limits)
        if aperture['status']!='pass':return dict(status='unknown',reason='source_aperture_access_blocked',samples_checked=aperture['samples_checked'],aperture=aperture)
        mujoco.mj_forward(model,opened)
    qids=[int(model.jnt_qposadr[j]) for j in arm];other=[i for i in range(model.nq) if i not in qids]
    require(target.shape==opened.qpos.shape and np.array_equal(target[other],opened.qpos[other]),'source approach cannot change nonarm state')
    samples=0
    def checked(source,destination):
        nonlocal samples
        heartbeat();result=check_local_sweep(model,source,site,arm,destination,parameters=parameters);samples+=result['samples_checked'];return result
    direct=checked(opened,target)
    if direct['status']=='pass':return dict(direct,reason='native_checked_direct_path',qpos=target.tolist(),waypoints=[opened.qpos[qids].tolist(),target[qids].tolist()],segments=[dict(direct,qpos=target.tolist())],attempts_used=0,aperture=aperture,scope='kinematic_collision_checked_path_not_dynamic_strategy',sample_accounting='arm_sweeps_including_failed_attempts_aperture_reported_separately')
    candidate=grasp.get('candidate',{});approach=candidate.get('approach_pose');pose=candidate.get('pose');corridor=None
    def valid_position(row):
        value=row.get('position_m') if isinstance(row,dict) else None
        return isinstance(value,(list,tuple)) and len(value)==3 and all(type(v) in (int,float) and math.isfinite(v) for v in value)
    usable=valid_position(approach) and valid_position(pose)
    if usable:
        delta=np.asarray(approach['position_m'])-np.asarray(pose['position_m']);distance=float(np.linalg.norm(delta));usable=math.isfinite(distance) and distance>0
    if not usable:corridor=dict(reason='unusable_source_approach_hint')
    if usable:
        endpoint=clone_native_data(model,opened);endpoint.qpos[:]=target;mujoco.mj_forward(model,endpoint)
        endcheck=checked(endpoint,target)
        corridor=dict(reason='source_contact_endpoint_blocked',endpoint_check=endcheck)
        if endcheck['status']=='pass':
            origin=endpoint.site_xpos[site].copy();rotation=endpoint.site_xmat[site].reshape(3,3).copy();axis=delta/distance
            step=max(4*parameters['sweep_translation_step_m'],parameters['position_tolerance_m']);count=math.ceil(distance/step);current=clone_native_data(model,endpoint);checks=[];stop=None
            for index in range(1,count+1):
                heartbeat();ik=find_pose_witness(model,current,site,arm,origin+axis*min(index*step,distance),parameters=parameters,seed=context.seed,target_rotation=rotation)
                if ik['status']!='pass':stop=dict(stage='ik',measurement=ik);break
                outward=checked(current,ik['qpos'])
                if outward['status']!='pass':stop=dict(stage='outward_sweep',measurement=outward);break
                nextstate=clone_native_data(model,current);nextstate.qpos[:]=ik['qpos'];mujoco.mj_forward(model,nextstate)
                execution=checked(nextstate,current.qpos)
                if execution['status']!='pass':stop=dict(stage='execution_sweep',measurement=execution);break
                checks.append(dict(ik=ik,outward=outward,execution=dict(execution,qpos=current.qpos.tolist()),from_qpos=current.qpos.tolist(),to_qpos=nextstate.qpos.tolist()));current=nextstate
            corridor=dict(checks=checks,stop=stop,distance_m=distance,step_m=step,candidate_id=candidate.get('candidate_id'))
            if checks:
                connection=find_local_path(model,opened,site,arm,current.qpos,parameters=parameters,seed=context.seed,heartbeat=heartbeat)
                corridor['connection']=connection;samples+=connection['samples_checked']
                if connection['status']=='pass':
                    segments=connection['segments']+[row['execution'] for row in reversed(checks)]
                    return dict(status='pass',reason='native_checked_source_approach_corridor',qpos=target.tolist(),waypoints=connection['waypoints']+[np.asarray(row['from_qpos'])[qids].tolist() for row in reversed(checks)],segments=segments,aperture=aperture,corridor=corridor,direct_attempt=direct,samples_checked=samples,sample_accounting='arm_sweeps_including_failed_attempts_aperture_reported_separately',attempts_used=connection['attempts_used'],scope='kinematic_collision_checked_source_access_not_dynamic_strategy')
    result=find_local_path(model,opened,site,arm,target,parameters=parameters,seed=context.seed,heartbeat=heartbeat)
    return dict(result,aperture=aperture,source_corridor_attempt=corridor,fallback_measurement=result,samples_checked=samples+result['samples_checked'],sample_accounting='arm_sweeps_including_failed_attempts_aperture_reported_separately')

def stage_access_continuation(context,before,conditions,*,morphology,kinematics,search,heartbeat):
    from task_generator.kinematics import clone_native_data,_collision_free
    from task_generator.native_context import temporary_native_state
    from task_generator.native_candidates import iter_native_grasp_candidates,install_candidate_joints
    from task_generator.native_precision import measure_precision_parameters
    from task_generator.path_search import find_local_path
    from task_generator.attached_path import measure_attached_transport
    model=context.model;wrapper=context.entry.sim.model
    site=int(wrapper.site_name2id(morphology['site_name']))
    arm=[int(wrapper.joint_name2id(name)) for name in context.entry.robots[0].robot_model.joints]
    eligible=[condition for condition in conditions if condition['predicate'] not in ('joint_in_state','pushed_to_region') and any(model.jnt_type[j]==0 for j in context.bindings[condition['subject'].split('.')[0]]['joint_ids'])]
    caches={};streams={};source_attempts={};approaches={};exhausted=set();stage_cache={};round_size=1;transports=TransportMemo()
    def source_prefix(cid,condition):
        if cid not in streams:
            source_attempts[cid]=[];caches[cid]=[]
            streams[cid]=iter_native_grasp_candidates(context,condition['subject'].split('.')[0],joint_values={},parameters=kinematics,closure_samples=search['gripper_closure_samples'],heartbeat=heartbeat,attempts=source_attempts[cid])
        while len(caches[cid])<round_size and cid not in exhausted:
            try:caches[cid].append(next(streams[cid]))
            except StopIteration:exhausted.add(cid)
        return caches[cid][:round_size]
    def stage_key(stage):return json.dumps(stage['joint_values'],sort_keys=True)
    def available(cached):
        pools=[[index for index,row in enumerate(cached['evaluations'].get(c['id'],[])) if row['status']=='pass'] for c in eligible]
        if not all(pools):return None
        return next((selection for selection in itertools.product(*pools) if selection not in cached['rejected']),None)
    def reject_realized(stage,measured):
        cached=stage_cache[stage_key(stage)];selection=tuple(measured.get('source_selection',[]))
        if selection:cached['rejected'].add(selection)
        cached['retry_realized']=True
    def measure(stage):
        measured={};passed=True;key=stage_key(stage)
        cached=stage_cache.setdefault(key,dict(precision={},evaluations={},selected={},target_poses={},rejected=set(),retry_realized=False))
        expand_rejected=cached['retry_realized'] and available(cached) is None
        # The finite target pool gets a complete round with source grasp1 before
        # grasp2 is requested. All callbacks use the actual predecessor scene.
        with temporary_native_state(context,before):
            for condition in eligible:
                cid=condition['id']
                if cid not in cached['precision']:
                    proposed=clone_native_data(model,before);install_candidate_joints(context,proposed,stage['joint_values'])
                    body=context.bindings[condition['subject'].split('.')[0]]['body_id']
                    cached['target_poses'][cid]=dict(position_m=proposed.xpos[body].tolist(),rotation=proposed.xmat[body].tolist(),subject_joint_values=[proposed.qpos[int(model.jnt_qposadr[j]):int(model.jnt_qposadr[j])+(7,4,1,1)[int(model.jnt_type[j])]].tolist() for j in context.bindings[condition['subject'].split('.')[0]]['joint_ids']])
                    with temporary_native_state(context,proposed):
                        precision=measure_precision_parameters(context,condition,kinematics,divisor=search.get('precision_clearance_divisor',4))
                        if precision['status']=='pass' and not _collision_free(context.data,precision['parameters']):precision=dict(precision,status='unknown',reason='actual_target_exceeds_source_precision_contact_cap')
                    cached['precision'][cid]=precision
                precision=cached['precision'][cid];parameters=precision['parameters']
                evaluations=cached['evaluations'].setdefault(cid,[])
                selected=cached['selected'].get(cid)
                if precision['status']!='unknown' and (selected is None or selected['status']!='pass' or expand_rejected):
                    for index,grasp in enumerate(source_prefix(cid,condition)):
                        if index<len(evaluations):continue
                        heartbeat();approach_key=(cid,grasp['candidate']['candidate_id'],json.dumps(parameters,sort_keys=True))
                        if approach_key not in approaches:approaches[approach_key]=measure_source_approach(context,before,site,arm,grasp,parameters=parameters,heartbeat=heartbeat)
                        approach=approaches[approach_key]
                        initial=dict(status=approach['status'],selected_index=0 if approach['status']=='pass' else None,attempts=[dict(pose=grasp['pose'],witness=grasp['approach_ik'],path=approach)])
                        if approach['status']=='pass':initial.update(initial['attempts'][0])
                        transport=transports.measure(condition['subject'].split('.')[0],grasp,cached['target_poses'][cid],parameters,lambda:measure_attached_transport(context,condition,grasp,stage,morphology,parameters=parameters,heartbeat=heartbeat)) if approach['status']=='pass' else dict(status='unknown',reason='source_grasp_approach_blocked',samples_checked=0)
                        from task_generator.native_release import release_semantics,measure_release_transport
                        if approach['status']=='pass' and transport['status']!='pass' and release_semantics(condition):
                            # Release geometry depends on the full target stage,
                            # so only the existing stage/pair cache may reuse it.
                            released=measure_release_transport(context,condition,grasp,stage,morphology,parameters=parameters,physics=dict(context.profile['physics'],profile_ref=context.profile['id']),search=search,heartbeat=heartbeat)
                            transport=dict(released,carried_to_rest=transport) if released['status']=='pass' else dict(transport,release_alternative=released)
                        status='pass' if approach['status']=='pass' and transport['status']=='pass' else 'unknown'
                        continuation=dict(status=status,reason='same_source_grasp_access_and_attached_target',initial_group=initial,transport=transport)
                        row=dict(interaction=dict(grasp,continuation=continuation),initial_group=initial,transport=transport,precision=precision,status=status)
                        evaluations.append(row)
                        if selected is None or status=='pass':selected=row
                        if status=='pass':break
                if selected is None:selected=dict(status='unknown',precision=precision,interaction=dict(status='unknown',reason='finite_source_grasp_or_precision_search_miss',attempts=source_attempts.get(cid,[])),initial_group=dict(status='unknown',selected_index=None,attempts=[]),transport=dict(status='unknown',reason='actual_carried_target_access_unresolved',samples_checked=0))
                cached['selected'][cid]=selected
                measured[cid]=dict(selected,target_access_attempts=[dict(candidate_id=row['interaction']['candidate']['candidate_id'],continuation=row['interaction']['continuation']) for row in evaluations])
                passed=passed and selected['status']=='pass'
        selection=available(cached) if passed else None
        if passed and selection is None:passed=False
        if selection is not None:
            for condition,index in zip(eligible,selection):
                cid=condition['id'];row=cached['evaluations'][cid][index]
                measured[cid]=dict(row,target_access_attempts=measured[cid]['target_access_attempts'])
        realized={};conflict=False
        if passed:
            for row in measured.values():
                for name,value in row['transport'].get('realized_joint_values',{}).items():
                    if name in realized:
                        from task_generator.native_release import joint_values_match
                        joint=int(wrapper.joint_name2id(name));conflict=conflict or not joint_values_match(int(model.jnt_type[joint]),realized[name],value,row['precision']['parameters'])
                    else:realized[name]=value
            passed=passed and not conflict
        revalidation={}
        if realized and passed:
            actual=clone_native_data(model,before);install_candidate_joints(context,actual,dict(stage['joint_values'],**realized))
            with temporary_native_state(context,actual):
                for condition in eligible:
                    cid=condition['id'];check=measure_precision_parameters(context,condition,kinematics,divisor=search.get('precision_clearance_divisor',4))
                    same=check['status']!='unknown' and check['parameters']==measured[cid]['precision']['parameters'] and _collision_free(context.data,check['parameters'])
                    transport=measured[cid]['transport'];endpoint=clone_native_data(model,before)
                    if transport.get('realized_joint_values'):install_candidate_joints(context,endpoint,transport['realized_joint_values'])
                    elif transport.get('path',{}).get('qpos') is not None:
                        endpoint.qpos[:]=transport['path']['qpos']
                        import mujoco
                        mujoco.mj_forward(model,endpoint)
                    else:same=False
                    from task_generator.kinematics import _rotation_error
                    import numpy as np
                    b=context.bindings[condition['subject'].split('.')[0]]['body_id']
                    _,angle=_rotation_error(endpoint.xmat[b].reshape(3,3),actual.xmat[b].reshape(3,3))
                    same=same and float(np.linalg.norm(endpoint.xpos[b]-actual.xpos[b]))<=check['parameters']['position_tolerance_m'] and angle<=check['parameters']['rotation_tolerance_rad']
                    from task_generator.native_release import joint_values_match
                    for joint in context.bindings[condition['subject'].split('.')[0]]['joint_ids']:
                        kind=int(model.jnt_type[joint]);address=int(model.jnt_qposadr[joint]);size=(7,4,1,1)[kind]
                        same=same and joint_values_match(kind,endpoint.qpos[address:address+size],actual.qpos[address:address+size],check['parameters'])
                    revalidation[cid]=dict(precision=check,parameters_unchanged=same)
                    passed=passed and same
        result=dict(status='pass' if passed else 'unknown',conditions=measured,source_grasp_round=round_size,realized_joint_values=realized,realized_precision_revalidation=revalidation,source_selection=list(selection) if selection is not None else [],realized_joint_conflict=conflict)
        if selection is not None and not passed:reject_realized(stage,result)
        return result
    def has_more(stage):
        cached=stage_cache[stage_key(stage)]
        if cached['retry_realized'] and available(cached) is not None:return True
        return any((cached['selected'][condition['id']]['status']!='pass' or cached['retry_realized'])
                   and cached['precision'][condition['id']]['status']!='unknown'
                   and (condition['id'] not in exhausted or len(cached['evaluations'][condition['id']])<len(caches.get(condition['id'],[])))
                   for condition in eligible)
    def advance_round():
        nonlocal round_size
        round_size+=1
    measure.has_more=has_more;measure.advance_round=advance_round;measure.reject_realized=reject_realized
    return measure if eligible else None
