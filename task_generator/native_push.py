"""Source-contact local push witnesses, independent of full task completion."""
from runtime_plugins.tg_generated_env.profile_binding import condition_profile
import math
from task_proposer.contracts import require


def judge_push_probe(samples, *, initial_position_m, direction, minimum_displacement_m, profile):
    require(len(direction)==3 and all(math.isfinite(v) for v in direction) and abs(sum(v*v for v in direction)-1)<1e-6,'unit source push direction required')
    require(math.isfinite(minimum_displacement_m) and minimum_displacement_m>0,'positive measured motion resolution required')
    displacement=max([sum((row['position_m'][i]-initial_position_m[i])*direction[i] for i in range(3)) for row in samples]+[0.])
    contact=any(row['contact_push'] for row in samples)
    valid=bool(samples) and all(row['physics_pass'] and not row['grasped'] and row['bottom_height_m']<=profile['support_height_m']+profile['max_lift_m'] for row in samples)
    passed=valid and contact and displacement>=minimum_displacement_m
    return dict(status='pass' if passed else 'unknown',reason='actual_bounded_source_push_contact_and_motion' if passed else 'finite_local_push_candidate_miss',samples_checked=len(samples),force_contact_observed=contact,maximum_directed_displacement_m=displacement,process_valid=valid,samples=samples,scope='local_contact_mobility_not_full_goal_region_strategy')


def native_push_candidates(context, condition, *, gap_m, openings=None):
    """External contact candidates from source pusher colliders and object bounds."""
    import numpy as np
    from task_generator.geometry import body_collision_bounds
    from task_generator.native_candidates import box_pose_candidates,measure_gripper_geometry,install_candidate_joints
    from task_generator.kinematics import clone_native_data
    model=context.model;data=clone_native_data(model,context.data);morphology=measure_gripper_geometry(context)
    install_candidate_joints(context,data,morphology['open_joint_values'])
    profile=condition_profile(context.profiles,condition);p=dict(condition_profile(context.profiles,condition,ref=profile['process_profile']),**profile)
    body=context.bindings[condition['subject'].split('.')[0]]['body_id'];bounds=body_collision_bounds(model,data,body)
    lower=np.asarray(bounds['lower_m']);upper=np.asarray(bounds['upper_m']);center=(lower+upper)/2
    target=(np.asarray(p['region_xy_lower_m'])+np.asarray(p['region_xy_upper_m']))/2;preferred=np.r_[target-center[:2],0.]
    directions=[]
    for direction in [preferred,*[np.array([math.cos(i*math.pi/4),math.sin(i*math.pi/4),0.]) for i in range(8)]]:
        norm=float(np.linalg.norm(direction))
        if norm>1e-10:directions.append(direction/norm)
    site=int(context.entry.sim.model.site_name2id(morphology['site_name']));eef_r=data.site_xmat[site].reshape(3,3);eef_p=data.site_xpos[site]
    frames=[eef_r,*[np.asarray(c['pose']['rotation']) for c in box_pose_candidates(dict(center_m=[0,0,0],half_size_m=[1,1,1],rotation=np.eye(3).tolist(),native_geom='push_orientation'),max_jaw_width_m=3,pad_offset_eef_m=[0,0,0],eef_from_contact=np.eye(3).tolist(),approach_distance_m=gap_m)]]
    result=[]
    for opening in openings or [dict(joint_values=morphology['open_joint_values'])]:
        install_candidate_joints(context,data,opening['joint_values'])
        eef_r=data.site_xmat[site].reshape(3,3);eef_p=data.site_xpos[site]
        for name in p['pusher_geoms']:
            geom=int(context.entry.sim.model.geom_name2id(name));local=model.geom_aabb[geom];geom_r=data.geom_xmat[geom].reshape(3,3)
            local_center=eef_r.T@(data.geom_xpos[geom]+geom_r@local[:3]-eef_p);local_r=eef_r.T@geom_r
            for direction in directions:
                object_radius=float(abs(direction)@((upper-lower)/2))
                for rotation in frames:
                    extent=float(abs(direction@(rotation@local_r))@local[3:])
                    point=center-direction*(object_radius+extent+gap_m);position=point-rotation@local_center
                    result.append(dict(gripper_joint_values=opening['joint_values'],gripper_target=opening.get('normalized_target'),pusher_geom=name,direction=direction.tolist(),pose=dict(frame='world',position_m=position.tolist(),rotation=rotation.tolist()),scope='actual_source_external_contact_candidate_not_push_proof'))
    return result,morphology,p


def _local_candidate_approach(context,candidate,ik,morphology,site,arm,*,parameters,heartbeat):
    """The full source-sized contact neighborhood, with no home connection."""
    from .local_witness import measure_local_approach
    pose=candidate['pose'];distance=morphology['approach_distance_m']
    approach=dict(pose,position_m=[value-distance*direction for value,direction in zip(pose['position_m'],candidate['direction'])])
    local_candidate=dict(candidate,approach_pose=approach)
    return measure_local_approach(context,dict(approach_qpos=ik['qpos'],approach_ik=ik,candidate=local_candidate),site,arm,parameters=parameters,heartbeat=heartbeat)


def find_native_push_candidate(context,condition,*,parameters,protocol,heartbeat,local_only=False):
    heartbeat()

    from task_generator.kinematics import clone_native_data,find_pose_witness
    from task_generator.path_search import find_local_path as check_local_sweep
    from task_generator.native_candidates import install_candidate_joints
    from task_generator.native_control import controller_probe,joint_position_action,source_gripper_openings,synchronize_gripper_target
    from task_generator.native_context import temporary_native_state
    from task_generator.physics import judge_native
    from runtime_plugins.tg_generated_env.stack_push import native_push_sample
    candidates,morphology,profile=native_push_candidates(context,condition,gap_m=parameters['position_tolerance_m'],openings=source_gripper_openings(context))
    model=context.model;subject=condition['subject'].split('.')[0];body=context.bindings[subject]['body_id'];initial=context.data.xpos[body].tolist()
    arm_names=list(context.entry.robots[0].robot_model.joints);arm=[int(context.entry.sim.model.joint_name2id(n)) for n in arm_names];site=int(context.entry.sim.model.site_name2id(morphology['site_name']))
    opened=clone_native_data(model,context.data);install_candidate_joints(context,opened,morphology['open_joint_values']);attempts=[]
    def observe(ctx):
        sample,_=native_push_sample(ctx.entry,subject,profile)
        return dict(sample,position_m=ctx.data.xpos[body].tolist())
    for candidate in candidates:
        heartbeat();pose=candidate['pose'];install_candidate_joints(context,opened,candidate['gripper_joint_values'])
        ik=find_pose_witness(model,opened,site,arm,pose['position_m'],parameters=parameters,seed=context.seed,target_rotation=pose['rotation']);record=dict(candidate=candidate,ik=ik);attempts.append(record)
        if ik['status']!='pass':continue
        if local_only:
            local=_local_candidate_approach(context,candidate,ik,morphology,site,arm,parameters=parameters,heartbeat=heartbeat)
            path=local['local_path'];record['local_approach']=local
        else:path=check_local_sweep(model,opened,site,arm,ik['qpos'],parameters=parameters,seed=context.seed,heartbeat=heartbeat)
        record['path']=path
        if path['status']!='pass':continue
        values=dict(candidate['gripper_joint_values'],**{name:[float(ik['qpos'][model.jnt_qposadr[j]])] for name,j in zip(arm_names,arm)})
        # A nearby contact configuration is a kinematic candidate only: move
        # the private object with the pusher for IK, then measure the real push
        # from the unchanged initial object using the original joint controller.
        import numpy as np
        import mujoco
        predicted=clone_native_data(model,opened);predicted.qpos[:]=ik['qpos']
        step=np.asarray(candidate['direction'])*protocol['translation_per_control_m']
        free=next((j for j in context.bindings[subject]['joint_ids'] if int(model.jnt_type[j])==0),None)
        require(free is not None,'source push subject needs its actual free joint')
        adr=int(model.jnt_qposadr[free]);predicted.qpos[adr:adr+3]+=step;mujoco.mj_forward(model,predicted)
        next_pose=(np.asarray(pose['position_m'])+step).tolist()
        destination=find_pose_witness(model,predicted,site,arm,next_pose,parameters=parameters,seed=context.seed,target_rotation=pose['rotation']);record['local_destination_ik']=destination;record['predicted_object_translation_m']=step.tolist()
        if destination['status']!='pass':continue
        result=probe_push_candidate(context,condition,candidate,ik,destination,
            parameters=parameters,protocol=protocol,heartbeat=heartbeat)
        record['probe']=result['probe'];record['probe_attempts']=result['probe_attempts']
        record['judgment']={k:v for k,v in result.items() if k not in ('probe','probe_attempts')}
        if result['status']=='pass':
            returned=dict(result,candidate=candidate,joint_values=values,pose=pose,attempts=attempts)
            if local_only:returned.update(local_approach=local,source_ik=ik,local_destination_ik=destination)
            return returned
    return dict(status='unknown',reason='finite_source_push_candidate_search_miss',samples_checked=sum(len(a.get('probe',{}).get('rows',[])) for a in attempts),attempts=attempts)


def probe_push_candidate(context,condition,candidate,ik,destination,*,parameters,protocol,heartbeat):
    """Probe increasing per-control targets inside the existing duration bound.

    The initial short probe is retained; a longer attempt uses only the already
    declared maximum local duration. All attempts restore source state, keep the
    original controller, and retain the same physical/motion criteria.
    """
    import numpy as np
    import mujoco
    from .kinematics import clone_native_data,find_pose_witness
    from .native_control import controller_probe,joint_position_action,synchronize_gripper_target
    from .physics import judge_native
    from runtime_plugins.tg_generated_env.stack_push import native_push_sample
    model=context.model;subject=condition['subject'].split('.')[0];body=context.bindings[subject]['body_id']
    profile=condition_profile(context.profiles,condition);profile=dict(condition_profile(context.profiles,condition,ref=profile['process_profile']),**profile)
    initial=context.data.xpos[body].tolist();robot=context.entry.robots[0];wrapper=context.entry.sim.model
    arm_names=list(robot.robot_model.joints);arm=[int(wrapper.joint_name2id(n)) for n in arm_names]
    site=int(wrapper.site_name2id(robot.gripper.important_sites['grip_site']))
    free=next(j for j in context.bindings[subject]['joint_ids'] if int(model.jnt_type[j])==0);address=int(model.jnt_qposadr[free])
    values=dict(candidate['gripper_joint_values'],**{name:[float(ik['qpos'][model.jnt_qposadr[j]])] for name,j in zip(arm_names,arm)})
    base=np.asarray(candidate['pose']['position_m']);step=np.asarray(candidate['direction'])*protocol['translation_per_control_m']
    maximum=context.profile['max_local_probe_duration_s'];duration=protocol['duration_s']
    require(0<duration<=maximum,'push duration must fit existing local probe bound')
    durations=[duration]+([maximum] if duration<maximum else []);attempts=[]
    for duration in durations:
        ticks=0;targets=[]
        def action(live):
            nonlocal ticks
            ticks+=1;position=base+step*ticks
            if ticks==1:target=destination
            else:
                predicted=clone_native_data(model,live.data)
                predicted.qpos[address:address+3]+=position-predicted.site_xpos[site]
                mujoco.mj_forward(model,predicted)
                target=find_pose_witness(model,predicted,site,arm,position,parameters=parameters,
                    seed=live.seed,target_rotation=candidate['pose']['rotation'])
            targets.append(dict(control_index=ticks,position_m=position.tolist(),ik=target))
            qpos=target['qpos'] if target['status']=='pass' else live.data.qpos
            return joint_position_action(live,qpos,gripper_action=synchronize_gripper_target(live,candidate['gripper_target']))
        def observe(live):
            sample,_=native_push_sample(live.entry,subject,profile)
            return dict(sample,position_m=live.data.xpos[body].tolist())
        probe=controller_probe(context,joint_values=values,action=action,duration_s=duration,
            max_duration_s=maximum,heartbeat=heartbeat,observe=observe)
        samples=[dict(row['observation'],physics_pass=all(c['status']=='pass' for c in
            judge_native(row['physics'],dict(context.profile['physics'],profile_ref=context.profile['id'])))) for row in probe['rows']]
        result=judge_push_probe(samples,initial_position_m=initial,direction=candidate['direction'],
            minimum_displacement_m=parameters['position_tolerance_m'],profile=profile)
        attempts.append(dict(duration_s=duration,targets=targets,probe=probe,judgment=result))
        if result['status']=='pass':break
    return dict(result,probe=probe,probe_attempts=attempts)


def push_probe_frames(context,result):
    """Replay the measured short probe, including its actual initial velocity."""
    require(result.get('status')=='pass' and result.get('attempts'),'measured local push witness required')
    probe=result['attempts'][-1]['probe'];actions=probe['policy_actions'];model=context.model
    values={}
    for joint in range(model.njnt):
        name=model.joint(joint).name;require(name,'source replay requires named native joints')
        address=int(model.jnt_qposadr[joint]);size=(7,4,1,1)[int(model.jnt_type[joint])];values[name]=probe['initial_qpos'][address:address+size]
    frames=[];end=probe['rows'][-1]['time_s'];dt=probe['physics_timestep_s']
    for index,row in enumerate(actions):
        stop=actions[index+1]['time_s'] if index+1<len(actions) else end
        count=round((stop-row['time_s'])/dt);require(count>0,'actual local probe control interval missing')
        frame=dict(joint_values=values if index==0 else {},action=row['action'],physics_steps=count,reset_velocities=False)
        if index==0:
            frame['native_qvel']=probe['initial_qvel']
            if result.get('candidate',{}).get('gripper_target') is not None:frame['native_gripper_target']=result['candidate']['gripper_target']
        frames.append(frame)
    require(sum(frame['physics_steps'] for frame in frames)==probe['samples_checked'],'source probe replay step coverage changed')
    return frames
