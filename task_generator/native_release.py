"""Source-geometry release alternatives with actual transport and controller physics."""
from runtime_plugins.tg_generated_env.profile_binding import condition_profile
import math
from task_proposer.contracts import require


def release_semantics(condition):
    return condition['predicate'] in ('inside_released','on_released','stack_stable')



def joint_values_match(kind,first,second,parameters):
    """Compare actual joint coordinates using the existing pose tolerances."""
    def rotation(a,b):
        norm=math.sqrt(sum(v*v for v in a)*sum(v*v for v in b))
        if norm<=0:return False
        cosine=abs(sum(x*y for x,y in zip(a,b)))/norm
        return 2*math.acos(min(1.,cosine))<=parameters['rotation_tolerance_rad']
    if kind==0:return math.sqrt(sum((a-b)**2 for a,b in zip(first[:3],second[:3])))<=parameters['position_tolerance_m'] and rotation(first[3:],second[3:])
    if kind==1:return rotation(first,second)
    return bool(abs(first[0]-second[0])<=parameters['position_tolerance_m' if kind==2 else 'rotation_tolerance_rad'])

def release_candidates(context,condition,grasp,target,morphology,parameters):
    """Lift the measured carried envelope clear of an actual entry/support plane."""
    import numpy as np
    import mujoco
    from .kinematics import clone_native_data
    from .native_candidates import install_candidate_joints
    from .native_context import temporary_native_state
    from runtime_plugins.tg_generated_env.functional_geometry import collect_functional_records
    if not release_semantics(condition):return []
    model=context.model;subject=condition['subject'].split('.')[0];binding=context.bindings[subject];body=binding['body_id']
    free=[j for j in binding['joint_ids'] if model.jnt_type[j]==0]
    require(len(free)==1,'release requires one actual free payload')
    held=clone_native_data(model,context.data);held.qpos[:]=grasp['qpos'];mujoco.mj_forward(model,held)
    proposed=clone_native_data(model,context.data);install_candidate_joints(context,proposed,target['joint_values'])
    with temporary_native_state(context,proposed):records=collect_functional_records(context,condition)
    gripper=int(context.entry.sim.model.body_name2id(context.entry.robots[0].gripper.root_body));descendants={gripper};payload={body}
    for b in range(model.nbody):
        if int(model.body_parentid[b]) in descendants:descendants.add(b)
        if int(model.body_parentid[b]) in payload:payload.add(b)
    gripper_bodies=set(descendants);descendants|=payload
    geoms=[g for g in range(model.ngeom) if int(model.geom_bodyid[g]) in descendants and (model.geom_contype[g] or model.geom_conaffinity[g])]
    delta=proposed.xmat[body].reshape(3,3)@held.xmat[body].reshape(3,3).T
    result=[];joint_name=context.entry.sim.model.joint_id2name(free[0]);address=int(model.jnt_qposadr[free[0]])
    for record in records['records']:
        kind='cavity' if condition['predicate']=='inside_released' else 'support'
        if record['kind']!=kind or record['entity']==subject:continue
        frame=np.asarray(record['frame']['rotation']);normal=frame[:,2];origin=np.asarray(record['frame']['position_m'])
        # Gravity must lead back through the source opening, not away from it.
        if float(normal@np.asarray(model.opt.gravity))>=0:continue
        plane=float(record['dimensions']['entry_upper_m'][2]) if kind=='cavity' else 0.
        lower=math.inf;gripper_lower=math.inf
        for geom in geoms:
            rotation=delta@held.geom_xmat[geom].reshape(3,3)
            center=proposed.xpos[body]+delta@(held.geom_xpos[geom]-held.xpos[body])+rotation@model.geom_aabb[geom,:3]
            half=float(np.abs(normal@rotation)@model.geom_aabb[geom,3:])
            extent=float(normal@(center-origin))-half;lower=min(lower,extent)
            if int(model.geom_bodyid[geom]) in gripper_bodies:gripper_lower=min(gripper_lower,extent)
        seen=set()
        for basis,envelope_lower in (('gripper_clear_of_source_plane',gripper_lower),('whole_carried_envelope_clear_of_source_plane',lower)):
            if not math.isfinite(envelope_lower):continue
            shift=max(0.,plane-envelope_lower)+parameters['position_tolerance_m']
            if shift in seen:continue
            seen.add(shift);value=proposed.qpos[address:address+7].copy();value[:3]+=normal*shift
            result.append(dict(status='pass',joint_values={joint_name:value.tolist()},release_geometry=dict(record=record,normal=normal.tolist(),translation_m=shift,carried_lower_in_frame_m=envelope_lower,plane_in_frame_m=plane,collision_geom_ids=geoms,basis=basis),scope='source_geometry_release_candidate_not_success'))
    return result


def measure_release_transport(context,condition,grasp,target,morphology,*,parameters,physics,search,heartbeat):
    """Actual attached endpoint -> original opening -> settle -> stable released leaf.

    Actual settled subject joints require shared-stage revalidation. The old
    arbitrary resting pose is not treated as proven by this local witness.
    """
    import numpy as np
    import mujoco
    from .attached_path import measure_attached_transport
    from .kinematics import clone_native_data,_rotation_error
    from .native_candidates import install_candidate_joints
    from .native_context import temporary_native_state,observe_candidate_state
    from .native_control import controller_probe,source_gripper_openings,synchronize_gripper_target,joint_position_action
    from .physics import judge_native,judge_stability_samples
    if not release_semantics(condition):return dict(status='unknown',reason='release_semantics_not_selected',samples_checked=0)
    before=context.data;model=context.model;subject=condition['subject'].split('.')[0];body=context.bindings[subject]['body_id'];cid=condition['id']
    proposed=clone_native_data(model,before);install_candidate_joints(context,proposed,target['joint_values'])
    initial=observe_candidate_state(context,before)['candidate_values'];preserved={key for key,value in initial.items() if value and key!=cid}
    limits=search['target_stability'];profile=condition_profile(context.profiles,condition);attempts=[];total=0
    for candidate in release_candidates(context,condition,grasp,target,morphology,parameters):
        heartbeat();transport=measure_attached_transport(context,condition,grasp,candidate,morphology,parameters=parameters,heartbeat=heartbeat)
        record=dict(candidate=candidate,transport=transport);attempts.append(record)
        total+=transport.get('samples_checked',0)
        if transport['status']!='pass':continue
        released=clone_native_data(model,before);released.qpos[:]=transport['path']['qpos'];mujoco.mj_forward(model,released)
        with temporary_native_state(context,released):openings=source_gripper_openings(context)
        # Source aperture deduplication may label an init/max endpoint as the
        # actual aperture. Preserve every source value; real release is checked.
        record['opening_attempts']=[]
        for opening in openings:
            state=clone_native_data(model,released);arm_target=state.qpos.copy();probes=[];valid=True
            def action(ctx):
                synchronize_gripper_target(ctx,opening['normalized_target'])
                return joint_position_action(ctx,arm_target,gripper_action=0.)
            def observe(ctx):return observe_candidate_state(ctx,ctx.data)
            def run(duration):
                nonlocal state,total,valid
                with temporary_native_state(context,state):probe=controller_probe(context,joint_values={},action=action,duration_s=duration,max_duration_s=context.profile['max_local_probe_duration_s'],heartbeat=heartbeat,observe=observe)
                probes.append(probe);total+=probe['samples_checked']
                for row in probe['rows']:
                    valid=valid and all(c['status']=='pass' for c in judge_native(row['physics'],physics)) and all(row['observation']['candidate_values'].get(key) is True for key in preserved)
                mujoco.mj_setState(model,state,np.asarray(probe['final_integration_state']),mujoco.mjtState.mjSTATE_INTEGRATION);mujoco.mj_forward(model,state)
                return probe
            # Each probe obeys the original maximum. No teleport to resting pose.
            settle=run(limits['duration_s'])
            settled=clone_native_data(model,state);samples=[];remaining=max(limits['duration_s'],float(profile.get('stable_duration_s',0.)))
            start=float(state.time);observed_goal=True
            while valid and remaining>1e-12:
                duration=min(remaining,context.profile['max_local_probe_duration_s']);probe=run(duration);remaining-=duration
                for row in probe['rows']:
                    observed_goal=observed_goal and row['observation']['candidate_values'].get(cid) is True
                    for entity,binding in context.bindings.items():
                        b=binding['body_id'];key=str(b);velocity=np.asarray(row['velocities'][key]);dot=abs(float(np.asarray(row['quaternions'][key])@settled.xquat[b]))
                        samples.append(dict(elapsed_s=row['time_s']-start,displacement_m=float(np.linalg.norm(np.asarray(row['positions'][key])-settled.xpos[b])),rotation_rad=2*math.acos(min(1.,max(0.,dot))),linear_speed_m_s=float(np.linalg.norm(velocity[3:])),angular_speed_rad_s=float(np.linalg.norm(velocity[:3]))))
            duration=max(limits['duration_s'],float(profile.get('stable_duration_s',0.)))
            stability=dict(limits,duration_s=duration)
            position_error=float(np.linalg.norm(state.xpos[body]-proposed.xpos[body]));_,rotation_error=_rotation_error(state.xmat[body].reshape(3,3),proposed.xmat[body].reshape(3,3))
            requested_pose_match=position_error<=parameters['position_tolerance_m'] and rotation_error<=parameters['rotation_tolerance_rad'];matched=True
            scene_errors={}
            for entity,binding in context.bindings.items():
                if entity==subject:continue
                b=binding['body_id'];distance=float(np.linalg.norm(state.xpos[b]-before.xpos[b]));_,angle=_rotation_error(state.xmat[b].reshape(3,3),before.xmat[b].reshape(3,3))
                scene_errors[entity]=dict(position_error_m=distance,rotation_error_rad=angle)
                matched=matched and distance<=parameters['position_tolerance_m'] and angle<=parameters['rotation_tolerance_rad']
                joint_errors={}
                for joint in binding['joint_ids']:
                    kind=int(model.jnt_type[joint]);address=int(model.jnt_qposadr[joint]);size=(7,4,1,1)[kind]
                    unchanged=joint_values_match(kind,state.qpos[address:address+size],before.qpos[address:address+size],parameters)
                    joint_errors[context.entry.sim.model.joint_id2name(joint)]=dict(before=before.qpos[address:address+size].tolist(),actual=state.qpos[address:address+size].tolist(),within_original_tolerance=unchanged)
                    matched=matched and unchanged
                scene_errors[entity]['joints']=joint_errors
            passed=valid and observed_goal and bool(samples) and judge_stability_samples(samples,stability) and matched
            evidence=dict(scene_pose_errors=scene_errors,opening=opening,probes=probes,stability_samples=samples,final_observation=observe_candidate_state(context,state),position_error_m=position_error,rotation_error_rad=rotation_error,status='pass' if passed else 'unknown')
            record['opening_attempts'].append(evidence)
            if passed:return dict(status='pass',requires_stage_materialization=True,requested_pose_match=requested_pose_match,realized_joint_values={context.entry.sim.model.joint_id2name(j):state.qpos[int(model.jnt_qposadr[j]):int(model.jnt_qposadr[j])+(7,4,1,1)[int(model.jnt_type[j])]].tolist() for j in context.bindings[subject]['joint_ids']},reason='actual_attached_release_and_stable_goal',samples_checked=total,ik=transport['ik'],path=transport['path'],release=evidence,attempts=attempts,scope='local_release_witness_matching_shared_stage_not_complete_task_strategy')
    return dict(status='unknown',reason='finite_source_geometry_release_search_miss',samples_checked=total,attempts=attempts)
