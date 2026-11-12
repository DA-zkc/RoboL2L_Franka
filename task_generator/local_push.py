"""Non-grasp push: independent local access and the original bounded real probe."""
from task_proposer.contracts import require


def _source_probe(context,condition,*,parameters,protocol,heartbeat):
    from .native_push import find_native_push_candidate
    return find_native_push_candidate(context,condition,parameters=parameters,protocol=protocol,heartbeat=heartbeat,local_only=True)


def _target_contact(context,condition,target,*,parameters,morphology,heartbeat):
    import mujoco
    from .kinematics import clone_native_data,find_pose_witness
    from .native_candidates import install_candidate_joints
    from .native_context import temporary_native_state
    from .native_control import source_gripper_openings
    from .native_push import native_push_candidates,_local_candidate_approach
    model=context.model;state=clone_native_data(model,context.data);install_candidate_joints(context,state,target['joint_values'])
    wrapper=context.entry.sim.model;robot=context.entry.robots[0];arm=[int(wrapper.joint_name2id(n)) for n in robot.robot_model.joints];site=int(wrapper.site_name2id(morphology['site_name']))
    attempts=[];fallback=None;best_key=None
    with temporary_native_state(context,state):
        candidates,actual_morphology,_=native_push_candidates(context,condition,gap_m=parameters['position_tolerance_m'],openings=source_gripper_openings(context))
        for candidate in candidates:
            heartbeat();opened=clone_native_data(model,state);install_candidate_joints(context,opened,candidate['gripper_joint_values']);pose=candidate['pose']
            ik=find_pose_witness(model,opened,site,arm,pose['position_m'],parameters=parameters,seed=context.seed,target_rotation=pose['rotation']);record=dict(candidate=candidate,ik=ik);attempts.append(record)
            if ik['status']!='pass':continue
            local=_local_candidate_approach(context,candidate,ik,actual_morphology,site,arm,parameters=parameters,heartbeat=heartbeat);record['local_approach']=local
            if best_key is None or local['key_poses']['status']=='pass':best_key=local['key_poses']
            if fallback is None:fallback=local
            if local['local_path']['status']=='pass':return dict(local,attempts=attempts)
    if fallback is not None:return dict(fallback,key_poses=best_key,attempts=attempts)
    count=sum(row['ik'].get('iterations',0) for row in attempts)
    return dict(key_poses=dict(status='unknown',reason='finite_target_push_contact_ik_miss',samples_checked=count,iterations=count,attempts=attempts),local_path=dict(status='unknown',reason='finite_target_push_local_approach_miss',samples_checked=0,attempts=attempts),operation_interval=None)


def _select_source_local(result):
    if result.get('local_approach') is not None:return result['local_approach']
    rows=[row['local_approach'] for row in result.get('attempts',[]) if 'local_approach' in row]
    if rows:
        return next((row for row in rows if row['local_path']['status']=='pass'),next((row for row in rows if row['key_poses']['status']=='pass'),rows[0]))
    count=sum(row.get('ik',{}).get('iterations',0) for row in result.get('attempts',[]))
    return dict(key_poses=dict(status='unknown',reason='finite_source_push_contact_ik_miss',samples_checked=count,iterations=count,attempts=result.get('attempts',[])),local_path=dict(status='unknown',reason='finite_source_push_local_approach_miss',samples_checked=0),operation_interval=None)


def _process_interval(context,result,protocol):
    probe=result.get('probe') or next((row['probe'] for row in reversed(result.get('attempts',[])) if row.get('probe')),None)
    require(result['status']!='pass' or probe and probe.get('rows'),'actual bounded push pass requires native time samples')
    if not probe:
        qpos=list(context.data.qpos)
        return dict(kind='bounded_push_contact_process',source_basis=dict(required_duration_s=protocol['duration_s'],protocol=protocol),start=dict(qpos=qpos,time_s=float(context.data.time)),end={},complete_required_interval=False)
    duration=probe['rows'][-1]['time_s']-probe['initial_time_s']
    return dict(kind='bounded_push_contact_process',source_basis=dict(required_duration_s=duration,protocol=protocol),start=dict(time_s=probe['initial_time_s'],qpos=probe['initial_qpos']),end=dict(time_s=probe['rows'][-1]['time_s'],integration_state=probe['final_integration_state']),complete_required_interval=result['status']=='pass')


def measure_local_push(context,condition,target,*,parameters,morphology,protocol,heartbeat):
    heartbeat();process=_source_probe(context,condition,parameters=parameters,protocol=protocol,heartbeat=heartbeat)
    source=_select_source_local(process);destination=_target_contact(context,condition,target,parameters=parameters,morphology=morphology,heartbeat=heartbeat)
    rows=[source['local_path'],destination['local_path']];intervals=[row.get('operation_interval') for row in (source,destination)];usable=[row for row in intervals if row is not None]
    local=dict(status='pass' if all(row['status']=='pass' for row in rows) else 'unknown',reason='actual_source_and_target_push_local_access',samples_checked=sum(row['samples_checked'] for row in rows),measurements=rows)
    operation=dict(kind='composite',source_basis=dict(required_segments=usable),start=usable[0]['start'] if usable else {},end=usable[-1]['end'] if usable else {},complete_required_interval=len(usable)==2 and all(row['complete_required_interval'] for row in usable))
    process_interval=_process_interval(context,process,protocol)
    geometry=dict(status=source['key_poses']['status'],reason='actual_source_pusher_contact_configuration_not_force_proof',samples_checked=source['key_poses']['samples_checked'],key_poses=source['key_poses'],attempts=process.get('attempts',[]),scope='source_pusher_geometry_not_dynamic_push_success')
    return dict(source_key_poses=source['key_poses'],target_key_poses=destination['key_poses'],source_local_path=source['local_path'],target_local_path=destination['local_path'],local_path=local,operation_interval=operation,
        object_sweep=process,push_process=process,process_interval=process_interval,grasp=geometry,full_solution_validated=False,scope='necessary_local_push_evidence_not_complete_goal_region_strategy')
