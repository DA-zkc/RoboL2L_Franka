"""Scalar mechanisms: actual contact configurations and entire requested sweep.

Endpoint contact IKs are independent necessary witnesses. The sweep measures
mechanism/body collision space with the declared reference robot, and does not
claim an actuated robot trajectory connecting those contact configurations.
"""
from runtime_plugins.tg_generated_env.profile_binding import condition_profile
from task_proposer.contracts import require


def _contact_configuration(context,condition,*,parameters,morphology,heartbeat,joint_values=None):
    import mujoco
    from .kinematics import clone_native_data,find_pose_witness
    from .native_context import temporary_native_state
    from .native_candidates import install_candidate_joints,native_grasp_candidates
    from .native_mechanism_contact import contact_candidates,measure_contact
    from .mechanism_candidate_order import interleave_mechanism_candidates
    from runtime_plugins.tg_generated_env.native_domain import native_physical_geoms
    heartbeat();model=context.model;wrapper=context.entry.sim.model;profile=condition_profile(context.profiles,condition)
    joint=int(wrapper.joint_name2id(profile['joint_ref']));moving=int(model.jnt_bodyid[joint]);entity=condition['subject'].split('.')[0]
    state=clone_native_data(model,context.data)
    if joint_values is not None:install_candidate_joints(context,state,joint_values)
    robot=context.entry.robots[0];arm=[int(wrapper.joint_name2id(name)) for name in robot.robot_model.joints];site=int(wrapper.site_name2id(morphology['site_name']))
    geoms=native_physical_geoms(model,moving);require(geoms,'actual moving mechanism collision geometry required')
    with temporary_native_state(context,state):
        pool=interleave_mechanism_candidates(contact_candidates(context,entity,geoms,parameters=parameters),native_grasp_candidates(context,entity,geom_ids=geoms)['candidates'])
    groups=[[int(wrapper.geom_name2id(name)) for name in names] for names in morphology['pad_geom_groups']];attempts=[];iterations=0
    for candidate in pool:
        heartbeat();opened=clone_native_data(model,state);pose=candidate['pose']
        openings=pose.get('gripper_joint_values',candidate.get('gripper_joint_values',morphology['open_joint_values']))
        require(set(openings)<=set(robot.gripper.joints),'mechanism contact cannot modify unrelated joints')
        install_candidate_joints(context,opened,openings)
        ik=find_pose_witness(model,opened,site,arm,pose['position_m'],parameters=parameters,seed=context.seed,target_rotation=pose['rotation'])
        iterations+=ik.get('iterations',0);row=dict(candidate=candidate,ik=ik);attempts.append(row)
        if ik['status']!='pass':continue
        actual=clone_native_data(model,opened);actual.qpos[:]=ik['qpos'];mujoco.mj_forward(model,actual)
        definition=pose.get('native_contact',dict(source_geom_ids=geoms,pad_geom_ids=[g for group in groups for g in group],pad_geom_groups=groups))
        contact=measure_contact(model,actual,definition);row['contact']=contact
        if contact['status']!='pass':continue
        key=dict(status='pass',reason='actual_scalar_mechanism_contact_ik',samples_checked=iterations,iterations=iterations,witness=ik,contact=contact,attempts=attempts,scope='independent_mechanism_contact_configuration_not_actuation')
        interval=dict(kind='mechanism_contact_configuration',source_basis=dict(joint_ref=profile['joint_ref'],joint_value=float(state.qpos[int(model.jnt_qposadr[joint])]),moving_body_id=moving,moving_geom_ids=geoms,contact_definition=definition),start=dict(qpos=state.qpos.tolist()),end=dict(qpos=actual.qpos.tolist(),position_m=actual.site_xpos[site].tolist()),complete_required_interval=True)
        return dict(key_poses=key,reference_qpos=state.qpos.tolist(),operation_interval=interval)
    key=dict(status='unknown',reason='finite_scalar_mechanism_contact_ik_search_miss',samples_checked=iterations,iterations=iterations,attempts=attempts,scope='independent_mechanism_contact_configuration_not_actuation')
    interval=dict(kind='mechanism_contact_configuration',source_basis=dict(joint_ref=profile['joint_ref'],moving_body_id=moving,moving_geom_ids=geoms),start=dict(qpos=state.qpos.tolist()),end={},complete_required_interval=False)
    return dict(key_poses=key,reference_qpos=state.qpos.tolist(),operation_interval=interval)


def _full_requested_sweep(context,condition,*,parameters,heartbeat):
    from .kinematics import check_joint_sweep
    from runtime_plugins.tg_generated_env.articulated import articulation_joint_values,verify_native_couplings
    heartbeat();profile=condition_profile(context.profiles,condition);joint=int(context.entry.sim.model.joint_name2id(profile['joint_ref']))
    source=float(context.data.qpos[int(context.model.jnt_qposadr[joint])]);target=sum(profile['target_interval'])/2
    extra={}
    if profile.get('source_joint_couplings'):
        lookup=context.entry.sim.model.joint_name2id;verify_native_couplings(context.model,lookup,profile)
        refs={n:float(context.model.qpos0[int(context.model.jnt_qposadr[int(lookup(n))])]) for row in profile['source_joint_couplings'] for n in (row['joint1'],row['joint2'])}
        def coupled(value):return {int(lookup(name)):values[0] for name,values in articulation_joint_values(profile,value,reference_values=refs).items()}
        extra['coupled_joint_values']=coupled
    result=check_joint_sweep(context.model,context.data,joint,profile['target_interval'],parameters=parameters,**extra)
    interval=dict(kind='joint_sweep',source_basis=dict(profile=profile,joint_ref=profile['joint_ref'],required_start_value=source,required_end_value=target,measured_samples_checked=result['samples_checked']),start=dict(joint_value=source,qpos=context.data.qpos.tolist()),end=dict(joint_value=target),complete_required_interval=result['status']=='pass')
    return result,interval


def measure_local_mechanism(context,condition,target,*,parameters,morphology,heartbeat):
    heartbeat()
    source=_contact_configuration(context,condition,parameters=parameters,morphology=morphology,heartbeat=heartbeat)
    destination=_contact_configuration(context,condition,parameters=parameters,morphology=morphology,heartbeat=heartbeat,joint_values=target['joint_values'])
    sweep,interval=_full_requested_sweep(context,condition,parameters=parameters,heartbeat=heartbeat)
    return dict(source_key_poses=source['key_poses'],target_key_poses=destination['key_poses'],mechanism_sweep=sweep,mechanism_interval=interval,
        source_reference_qpos=source['reference_qpos'],target_reference_qpos=destination['reference_qpos'],source_configuration_interval=source['operation_interval'],target_configuration_interval=destination['operation_interval'],
        full_solution_validated=False,scope='independent_contact_configurations_and_complete_mechanism_interval_not_full_actuation')
