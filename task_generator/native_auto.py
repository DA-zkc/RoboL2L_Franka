"""Automatic per-entry necessary measurements from actual source geometry.

Candidate world frames are generated after the original seeded reset. Finite
search misses stay unknown; unavailable measurement implementations are global
MissingChecker errors, never unknown placeholder family support.
"""
from runtime_plugins.tg_generated_env.profile_binding import condition_profile
import math
from task_proposer.contracts import require
from task_generator.oracle_checks import MissingChecker

IMPLEMENTED_KINDS={'grasp','support','cavity','fit','thread','hang','joint','key_poses','local_path','object_sweep','mechanism_sweep','short_stability','shared_scene','push','push_process'}


def validate_automatic_plan(plan,definition):
    require(definition.get('schema_version') in ('automatic_native_v1','automatic_native_v2') and definition.get('generator')=='source_functional_v1','unknown automatic native generator')
    missing={spec.kind for spec in plan}-IMPLEMENTED_KINDS
    if missing:raise MissingChecker('automatic native measurement implementation missing: '+','.join(sorted(missing)))
    search=definition.get('search',{})
    require(type(search.get('gripper_closure_samples')) is int and search['gripper_closure_samples']>=2,'explicit common gripper candidate search budget required')
    if any(s.kind in ('support','cavity','fit','hang','short_stability') for s in plan):require('target_stability' in search,'common bounded target stability protocol required')
    if any(s.kind in ('push','push_process') for s in plan):
        protocol=search.get('push_probe',{})
        require(all(type(protocol.get(key)) in (int,float) and math.isfinite(protocol[key]) and protocol[key]>0 for key in ('duration_s','translation_per_control_m')),'explicit common bounded push probe required')
    return True


def stage_groups(config):
    from task_generator.stage_context import stage_plan
    conditions={c['id']:c for c in config['definition']['goal']['conditions']}
    return [(row['stage_id'],[conditions[cid] for cid in row['condition_ids']]) for row in stage_plan(config)]


def transfer_interaction_poses(context,condition,proposed,pool):
    """Move the contact frame with its actual source interaction body."""
    import numpy as np
    subject=condition['subject'].split('.')[0]
    if condition['predicate']=='joint_in_state':
        joint=int(context.entry.sim.model.joint_name2id(condition_profile(context.profiles,condition)['joint_ref']))
        body=int(context.model.jnt_bodyid[joint])
    else:body=context.bindings[subject]['body_id']
    r0=np.asarray(context.data.xmat[body]).reshape(3,3);r1=np.asarray(proposed.xmat[body]).reshape(3,3);delta=r1@r0.T
    result=[]
    for candidate in pool:
        pose=candidate['pose'];rotation=delta@np.asarray(pose['rotation']);position=proposed.xpos[body]+delta@(np.asarray(pose['position_m'])-context.data.xpos[body])
        result.append(dict(pose,frame='world',position_m=position.tolist(),rotation=rotation.tolist()))
    return result


def carried_target_group(transport):
    """Keep endpoint IK and actual attached access as one measured witness."""
    ik=transport.get('ik',dict(status='unknown',reason=transport['reason']))
    attempt=dict(witness=ik,path=transport)
    passed=transport['status']=='pass' and ik['status']=='pass'
    row=dict(status='pass' if passed else 'unknown',selected_index=0 if passed else None,attempts=[attempt],scope='same_grasp_attached_target_access')
    if passed:row.update(attempt)
    return row


def stage_hold_action(context,condition_id):
    """Hold the actual simultaneous target, without importing future goals."""
    from task_generator.stage_context import stage_plan
    from task_generator.native_control import target_hold_action
    conditions={c['id']:c for c in context.config['definition']['goal']['conditions']}
    owners=[row for row in stage_plan(context.config) if condition_id in row['condition_ids']]
    require(len(owners)==1,'stability condition must have one actual stage')
    return target_hold_action(context,[conditions[cid] for cid in owners[0]['condition_ids']])


def measure(context,plan,heartbeat):
    if context.profile['native_measurement_plan'].get('schema_version')=='automatic_native_v2':
        from .local_collector import measure as measure_local
        return measure_local(context,plan,heartbeat)
    import math
    import mujoco
    import numpy as np
    from task_generator.native_candidates import construct_native_target_scene,native_grasp_candidates,find_native_grasp_candidate,measure_gripper_geometry,install_candidate_joints,measure_pose_groups
    from task_generator.native_context import temporary_native_state
    from task_generator.kinematics import clone_native_data,find_pose_witness,check_free_body_sweep,check_joint_sweep
    from task_generator.path_search import find_local_path
    from task_generator.physics import judge_native,judge_stability_samples
    from task_generator.native_control import controller_probe
    from task_generator.native_verifier_child import _joint_measurements
    from runtime_plugins.tg_generated_env.functional_geometry import collect_functional_records
    from runtime_plugins.tg_generated_env.native_domain import native_physical_geoms
    definition=context.profile['native_measurement_plan'];validate_automatic_plan(plan,definition);search=definition['search']
    physics=dict(context.profile['physics'],profile_ref=context.profile['id']);kinematics=context.profile['kinematics'];model=context.model
    conditions={c['id']:c for c in context.config['definition']['goal']['conditions']};results={};targets={};records={};stages=[]
    from task_generator.stage_context import stage_plan,predecessor_values,changed_joint_values
    graph=stage_plan(context.config);changes={};before_states={};stage_states={};stage_status={}
    morphology=measure_gripper_geometry(context);stage_access={}
    from task_generator.target_continuation import stage_access_continuation
    for row in graph:
        stage_id=row['stage_id'];stage_conditions=[conditions[cid] for cid in row['condition_ids']]
        access=predecessor_values(stage_id,graph,changes);before=clone_native_data(model,context.data)
        install_candidate_joints(context,before,access['joint_values'])
        with temporary_native_state(context,before):
            continuation=stage_access_continuation(context,before,stage_conditions,morphology=morphology,kinematics=kinematics,search=search,heartbeat=heartbeat)
            stage=construct_native_target_scene(context,stage_conditions,physics=physics,kinematics=kinematics,closure_samples=search['gripper_closure_samples'],heartbeat=heartbeat,**({'continuation':continuation} if continuation is not None else {}))
            stage_access.update(stage.get('continuation',{}).get('conditions',{}))
            for condition in stage_conditions:
                cid=condition['id'];targets[cid]=stage;records[cid]=stage['source_functional_records'][cid];before_states[cid]=clone_native_data(model,context.data)
        state=clone_native_data(model,before);install_candidate_joints(context,state,stage['joint_values'])
        changes[stage_id]=changed_joint_values(context,before,state)
        if access['status']!='pass' or any(stage_status[parent]!='pass' for parent in access['predecessor_stages']):
            stage=dict(stage,status='unknown',reason='predecessor_candidate_state_unresolved')
            for cid in row['condition_ids']:targets[cid]=stage
        stage_status[stage_id]=stage['status'];stage_states[stage_id]=state
        stages.append(dict(stage_id=stage_id,condition_ids=row['condition_ids'],access=access,measurement=stage))
    morphology=measure_gripper_geometry(context);site=int(context.entry.sim.model.site_name2id(morphology['site_name']))
    arm_names=list(context.entry.robots[0].robot_model.joints);arm=[int(context.entry.sim.model.joint_name2id(n)) for n in arm_names]
    from task_generator.native_precision import measure_precision_parameters
    from task_generator.kinematics import _collision_free
    precision={}
    for cid,condition in conditions.items():
        if cid in stage_access:
            precision[cid]=stage_access[cid]['precision'];continue
        proposed=clone_native_data(model,before_states[cid]);install_candidate_joints(context,proposed,targets[cid]['joint_values'])
        with temporary_native_state(context,proposed):
            value=measure_precision_parameters(context,condition,kinematics,divisor=search.get('precision_clearance_divisor',4))
            if value['status']=='pass' and not _collision_free(context.data,value['parameters']):value=dict(value,status='unknown',reason='actual_target_exceeds_source_precision_contact_cap')
            precision[cid]=value
    interactions={};pose_groups={};transports={}
    for cid,condition in conditions.items():
        if cid in stage_access:
            access=stage_access[cid];interactions[cid]=access['interaction'];transports[cid]=access['transport']
            pose_groups[cid]=[access['initial_group'],carried_target_group(access['transport'])]
            continue
        with temporary_native_state(context,before_states[cid]):
            heartbeat();subject=condition['subject'].split('.')[0];p=condition_profile(context.profiles,condition);local_parameters=precision[cid]['parameters']
            if precision[cid]['status']=='unknown':
                interactions[cid]=dict(status='unknown',reason='unresolved_source_precision_channel');pose_groups[cid]=[dict(status='unknown',selected_index=None,attempts=[])];continue
            if condition['predicate']=='joint_in_state':
                joint=int(context.entry.sim.model.joint_name2id(p['joint_ref']));moving=int(model.jnt_bodyid[joint]);geoms=native_physical_geoms(model,moving)
                from task_generator.native_mechanism_contact import contact_candidates
                from task_generator.mechanism_candidate_order import interleave_mechanism_candidates
                pool=interleave_mechanism_candidates(contact_candidates(context,subject,geoms,parameters=local_parameters),native_grasp_candidates(context,subject,geom_ids=geoms)['candidates']);interaction=dict(status='candidate_pool',candidates=pool)
            elif condition['predicate']=='pushed_to_region':
                from task_generator.native_push import find_native_push_candidate
                interaction=find_native_push_candidate(context,condition,parameters=local_parameters,protocol=search['push_probe'],heartbeat=heartbeat)
                pool=[interaction['candidate']] if interaction['status']=='pass' else []
            else:
                def continue_grasp(grasp):
                    # Both access and transport belong to this SAME measured
                    # source contact frame. A source-only success cannot stop
                    # the search when its destination is inaccessible.
                    from task_generator.attached_path import measure_attached_transport
                    approach=find_local_path(model,context.data,site,arm,grasp['approach_qpos'],parameters=local_parameters,seed=context.seed,heartbeat=heartbeat)
                    attempt=dict(pose=grasp['pose'],witness=grasp['approach_ik'],path=approach)
                    initial=dict(status=approach['status'],selected_index=0 if approach['status']=='pass' else None,attempts=[attempt])
                    if approach['status']=='pass':initial.update(attempt)
                    transport=measure_attached_transport(context,condition,grasp,targets[cid],morphology,parameters=local_parameters,heartbeat=heartbeat) if approach['status']=='pass' else dict(status='unknown',reason='source_grasp_approach_blocked',samples_checked=0)
                    return dict(status='pass' if initial['status']=='pass' and transport['status']=='pass' else 'unknown',reason='same_source_grasp_access_and_attached_target',initial_group=initial,transport=transport)
                interaction=find_native_grasp_candidate(context,subject,joint_values={},parameters=local_parameters,closure_samples=search['gripper_closure_samples'],heartbeat=heartbeat,continuation=continue_grasp if targets[cid]['status']=='pass' else None)
                if 'continuation' in interaction:
                    continued=interaction['continuation'];interactions[cid]=interaction;transports[cid]=continued['transport']
                    pose_groups[cid]=[continued['initial_group'],carried_target_group(continued['transport'])]
                    continue
                pool=[interaction['candidate']] if interaction['status']=='pass' else native_grasp_candidates(context,subject)['candidates']
            interactions[cid]=interaction
            if not pool:
                pose_groups[cid]=[dict(status='unknown',selected_index=None,attempts=[])];continue
            groups=[{'candidates':[c['pose'] for c in pool]}]
            # Transfer the actual candidate contact frame rigidly with the subject.
            # It is re-solved in the constructed target scene, not presumed reachable.
            proposed=clone_native_data(model,context.data);install_candidate_joints(context,proposed,targets[cid]['joint_values'])
            transferred=transfer_interaction_poses(context,condition,proposed,pool)
            def measure_pose(pose):
                heartbeat();opened=clone_native_data(model,context.data)
                openings=pose.get('gripper_joint_values',{})
                require(set(openings)<=set(context.entry.robots[0].gripper.joints),'candidate aperture may only bind source gripper joints')
                install_candidate_joints(context,opened,openings)
                witness=find_pose_witness(model,opened,site,arm,pose['position_m'],parameters=local_parameters,seed=context.seed,target_rotation=pose['rotation'])
                if witness['status']=='pass' and pose.get('native_contact'):
                    from task_generator.native_mechanism_contact import measure_contact
                    contacted=clone_native_data(model,opened);contacted.qpos[:]=witness['qpos'];mujoco.mj_forward(model,contacted)
                    contact=measure_contact(model,contacted,pose['native_contact']);witness=dict(witness,contact=contact,status=contact['status'])
                    if contact['status']!='pass':witness['reason']=contact['reason']
                if witness['status']=='pass':
                    from task_generator.target_continuation import measure_source_approach
                    path=measure_source_approach(context,context.data,site,arm,dict(approach_qpos=witness['qpos']),parameters=local_parameters,heartbeat=heartbeat)
                else:path=dict(status='unknown',reason='finite_pose_search_miss',samples_checked=0)
                return witness,path
            initial_groups=measure_pose_groups(groups,measure_pose)
            free_subject=any(model.jnt_type[j]==0 for j in context.bindings[subject]['joint_ids'])
            if free_subject and condition['predicate']!='pushed_to_region':
                # Target access begins at the measured source grasp. An extra
                # empty-hand home-to-target sweep in an already-held target
                # scene is neither this transport nor a necessary approach.
                from task_generator.attached_path import measure_attached_transport
                transport=measure_attached_transport(context,condition,interaction,targets[cid],morphology,parameters=local_parameters,heartbeat=heartbeat)
                transports[cid]=transport;target_groups=[carried_target_group(transport)]
            else:
                with temporary_native_state(context,proposed):target_groups=measure_pose_groups([{'candidates':transferred}],measure_pose)
            pose_groups[cid]=initial_groups+target_groups
    def witness(status,reason,**raw):return dict(status=status,reason=reason,samples_checked=raw.pop('samples_checked',1 if status=='pass' else 0),**raw)
    for spec in plan:
        heartbeat();cid=spec.condition_id;kind=spec.kind
        if cid is None:continue
        with temporary_native_state(context,before_states[cid]):
            condition=conditions[cid];p=condition_profile(context.profiles,condition);target=targets[cid];local_parameters=precision[cid]['parameters']
            if kind in ('grasp','support','cavity','fit','thread','hang','push'):
                raw=interactions[cid] if kind in ('grasp','push') else target['condition_results'][cid]
                status='pass' if raw['status']=='pass' and precision[cid]['status']!='unknown' else 'unknown'
                results[spec.check_id]=dict(native_geometry_witness=witness(status,'actual_source_native_geometry_witness' if status=='pass' else 'finite_source_geometry_candidate_search_miss',candidate_measurement=raw),source_functional_records=records[cid])
            elif kind=='joint':results[spec.check_id]=_joint_measurements(context,condition,dict(joint=p['joint_ref']))
            elif kind=='mechanism_sweep':
                joint=int(context.entry.sim.model.joint_name2id(p['joint_ref']));results[spec.check_id]=check_joint_sweep(model,context.data,joint,p['target_interval'],parameters=local_parameters)
            elif kind in ('key_poses','local_path'):
                groups=pose_groups[cid];status='pass' if all(g['status']=='pass' for g in groups) else 'unknown'
                results[spec.check_id]=witness(status,'actual_necessary_pose_and_path_groups' if status=='pass' else 'finite_pose_group_search_miss',groups=groups)
            elif kind=='object_sweep':
                if condition['predicate']=='pushed_to_region':
                    binding=context.bindings[condition['subject'].split('.')[0]];paths=[]
                    for name in binding['joint_names']:
                        joint=int(context.entry.sim.model.joint_name2id(name))
                        if model.jnt_type[joint]==0 and name in target['joint_values']:paths.append(check_free_body_sweep(model,context.data,joint,target['joint_values'][name],parameters=local_parameters))
                    status='pass' if paths and target['status']=='pass' and all(path['status']=='pass' for path in paths) else 'unknown'
                    results[spec.check_id]=witness(status,'actual_non_grasp_object_corridor' if status=='pass' else 'finite_non_grasp_corridor_miss',paths=paths)
                else:
                    results[spec.check_id]=transports.get(cid,dict(status='unknown',reason='actual_carried_target_access_unresolved',samples_checked=0))
            elif kind=='push_process':results[spec.check_id]=interactions[cid]
            elif kind=='short_stability':
                if target['status']!='pass':results[spec.check_id]=witness('unknown','finite_target_construction_miss_precludes_stability_probe',target=target);continue
                limits=search['target_stability'];probe=controller_probe(context,joint_values=target['joint_values'],action=lambda ctx:stage_hold_action(ctx,cid),duration_s=limits['duration_s'],max_duration_s=context.profile['max_local_probe_duration_s'],heartbeat=heartbeat)
                proposed=clone_native_data(model,context.data);install_candidate_joints(context,proposed,target['joint_values']);samples=[];stable=True
                for row in probe['rows']:
                    stable=stable and all(c['status']=='pass' for c in judge_native(row['physics'],physics))
                    for entity in context.profile.get('static_entities',context.bindings):
                        binding=context.bindings[entity];body=binding['body_id'];key=str(body);velocity=np.asarray(row['velocities'][key]);dot=abs(float(np.asarray(row['quaternions'][key])@proposed.xquat[body]))
                        samples.append(dict(elapsed_s=row['time_s']-float(context.data.time),displacement_m=float(np.linalg.norm(np.asarray(row['positions'][key])-proposed.xpos[body])),rotation_rad=2*math.acos(min(1.,max(0.,dot))),linear_speed_m_s=float(np.linalg.norm(velocity[3:])),angular_speed_rad_s=float(np.linalg.norm(velocity[:3]))))
                stable=stable and (not samples or judge_stability_samples(samples,limits));results[spec.check_id]=witness('pass' if stable else 'unknown','actual_bounded_original_controller_stability_probe',probe=probe,stability_samples=samples)
            else:raise MissingChecker('automatic collector lacks '+kind)
    for spec in plan:
        if spec.kind!='shared_scene':continue
        complete=all(s['measurement']['status']=='pass' for s in stages) and all(g['status']=='pass' for groups in pose_groups.values() for g in groups)
        results[spec.check_id]=dict(condition_ids=list(conditions),edges=context.config['definition']['goal'].get('order_edges',[]),terminal_boxes=[],state_requirements=[],geometry_complete=complete,stage_measurements=stages,scope='actual_source_stage_candidates_and_local_space_not_strategy')
    for spec in plan:
        if spec.condition_id is not None:results[spec.check_id]['precision_sampling']=precision[spec.condition_id]
    require(set(results)=={s.check_id for s in plan},'automatic native measurement coverage incomplete')
    return results


def coordinate_adversaries(base,profile,span):
    """Perturb only source-constrained coordinates for planar region goals."""
    axes=((0,1),(1,-1),(0,-1)) if 'region_xy_lower_m' in profile and 'region_xy_upper_m' in profile else ((0,1),(1,-1),(2,-1))
    result=[]
    for axis,sign in axes:
        pose=list(base);pose[axis]+=sign*span*2;result.append(pose)
    return result


def generate_goal_controls(context,plan,heartbeat):
    """Derive checker fixtures from native source targets, never set booleans.

    Positive fixtures are candidate configurations measured in a private entry;
    the global collector reopens the original entry for every actual check.
    Negatives perturb real native coordinates away from those source targets.
    """
    import math
    from task_generator.kinematics import clone_native_data
    from task_generator.native_context import temporary_native_state
    from task_generator.native_candidates import construct_native_target_scene,install_candidate_joints
    definition=context.profile['native_measurement_plan'];validate_automatic_plan(plan,definition);search=definition['search']
    physics=dict(context.profile['physics'],profile_ref=context.profile['id']);model=context.model;cases=[];process_cases=[];stages=[];combined={}
    from task_generator.stage_context import stage_plan,predecessor_values,changed_joint_values
    graph=stage_plan(context.config);changes={};by_id={c['id']:c for c in context.config['definition']['goal']['conditions']}
    for row in graph:
        stage_id=row['stage_id'];conditions=[by_id[cid] for cid in row['condition_ids']]
        access=predecessor_values(stage_id,graph,changes);state=clone_native_data(model,context.data);install_candidate_joints(context,state,access['joint_values'])
        before=clone_native_data(model,state)
        with temporary_native_state(context,state):
            stage=construct_native_target_scene(context,conditions,physics=physics,kinematics=context.profile['kinematics'],closure_samples=search['gripper_closure_samples'],heartbeat=heartbeat)
        install_candidate_joints(context,state,stage['joint_values']);changes[stage_id]=changed_joint_values(context,before,state)
        combined=dict(access['joint_values'],**stage['joint_values']);stages.append(dict(stage_id=stage_id,access=access,measurement=stage))
        if access['status']!='pass':stage=dict(stage,status='unknown')
        if stage['status']!='pass':
            return dict(schema_version='native_goal_control_plan_v1',config_hash=context.build['config']['sha256'],generation_status='unknown',reason='finite_source_target_fixture_search_miss',cases=[],stages=stages)
        for condition in conditions:
            cid=condition['id'];p=condition_profile(context.profiles,condition);subject=condition['subject'].split('.')[0]
            from task_generator.native_global import source_positive_frames
            stable=float(p.get('stable_duration_s',0.))
            settling=float(search['target_stability']['duration_s']) if stable>0 else 0.
            positive_frames=source_positive_frames(combined,action_dim=context.entry.action_dim,timestep=float(model.opt.timestep),settling_s=settling,stable_duration_s=stable,max_steps=context.profile['max_checker_control_steps'])
            positive_frames[0]['controller_condition_ids']=[c['id'] for c in conditions]
            refs=[context.build['config'],*{(r['path'],r['sha256']):r for record in stage['source_functional_records'][cid]['records'] for r in record['source_refs']}.values()]
            cases.append(dict(condition_id=cid,expected=True,source_refs=refs,frames=positive_frames,basis='source_native_target_configuration_settling_and_original_temporal_observation'))
            if p.get('process_profile'):
                from task_generator.native_push import find_native_push_candidate,push_probe_frames
                with temporary_native_state(context,state):
                    witness=find_native_push_candidate(context,condition,parameters=context.profile['kinematics'],protocol=search['push_probe'],heartbeat=heartbeat)
                    if witness['status']=='pass':
                        process_cases.append(dict(condition_id=cid,process_ref=p['process_profile'],expected=True,source_refs=refs,frames=push_probe_frames(context,witness),basis='actual_native_short_contact_push_probe'))
                process_cases.append(dict(condition_id=cid,process_ref=p['process_profile'],expected=False,source_refs=refs,frames=[dict(joint_values=dict(combined),physics_steps=0)],basis='source_target_without_contact_history'))
            binding=context.bindings[subject]
            if condition['predicate']=='joint_in_state':
                name=p['joint_ref'];joint=int(context.entry.sim.model.joint_name2id(name));low,high=map(float,model.jnt_range[joint]);a,b=p['target_interval']
                intervals=[(low,min(high,a)),(max(low,b),high)];outside=max(intervals,key=lambda pair:pair[1]-pair[0])
                require(outside[1]>outside[0],'source target interval has no native false-state control interval')
                alternatives=[{name:[outside[0]+fraction*(outside[1]-outside[0])]} for fraction in (.2,.5,.8)]
            else:
                free=[j for j in binding['joint_ids'] if model.jnt_type[j]==0];require(len(free)==1,'source control needs actual free subject')
                name=context.entry.sim.model.joint_id2name(free[0]);base=list(combined[name]);span=max(float(model.stat.extent),.01);alternatives=[]
                alternatives=[{name:pose} for pose in coordinate_adversaries(base,p,span)]
            for index,changed in enumerate(alternatives):
                values=dict(combined);values.update(changed)
                cases.append(dict(condition_id=cid,expected=False,source_refs=refs,frames=[dict(joint_values=values,physics_steps=0)],basis='source_native_coordinate_adversary_'+str(index)))
    return dict(schema_version='native_goal_control_plan_v1',config_hash=context.build['config']['sha256'],generation_status='pass',cases=cases,process_cases=process_cases,stages=stages,scope='constructed_source_checker_fixtures_not_expert_rollouts')
