"""D59 necessary-local collection; no source-to-terminal action solver gate."""
from runtime_plugins.tg_generated_env.profile_binding import condition_profile
from task_proposer.contracts import require


def combine_measurements(rows,reason):
    return dict(status='pass' if rows and all(r['status']=='pass' for r in rows) else 'unknown',reason=reason,samples_checked=sum(r.get('samples_checked',0) for r in rows),measurements=rows)


def direct_target_action(context,conditions):
    """Hold the reset aperture; only an actual held goal requests closing.

    Released objects need absence of hand contact, measured below. Driving the
    empty gripper into its mechanical maximum is not a necessary release claim.
    """
    if any(c['predicate']=='lifted_held' for c in conditions):
        from .native_auto import stage_hold_action
        return stage_hold_action(context,conditions[0]['id'])
    return [0.]*context.entry.action_dim


def observe_target_goal(ctx,conditions):
    """Refresh post-step native fields while retaining isolated goal timers."""
    import mujoco
    model=ctx.model;ids=[c['id'] for c in conditions]
    mujoco.mj_forward(model,ctx.data)
    observed=ctx.entry.observe_generated_goal();values=observed['condition_values'];candidates={cid:bool(ctx.entry._tg_leaf_candidates.get(cid,values.get(cid,False))) for cid in ids};released={}
    for c in conditions:
        subject=c['subject'].split('.')[0]
        requires_release=c['predicate'] in ('on_released','inside_released','stack_stable') or condition_profile(ctx.profiles,c).get('require_released') is True
        if not requires_release or not any(model.jnt_type[j]==0 for j in ctx.bindings[subject]['joint_ids']):continue
        obj=ctx.entry.get_object(subject);gripper=ctx.entry.robots[0].gripper
        released[c['id']]=bool(not ctx.entry._check_grasp(gripper,obj.contact_geoms) and not ctx.entry.check_contact(gripper,obj))
    return dict(goal=observed,candidate_values=candidates,released=released)


def measure_target_hold(context,target,conditions,morphology,*,physics,search,heartbeat):
    """Initialize one common target and observe the actual original short hold."""
    import math
    import numpy as np
    import mujoco
    from .kinematics import clone_native_data
    from .native_candidates import install_candidate_joints
    from .native_context import temporary_native_state
    from .native_control import controller_probe
    from .physics import judge_native,judge_stability_samples
    if target['status']!='pass':return dict(status='unknown',reason='common_target_configuration_unresolved',samples_checked=0)
    model=context.model;state=clone_native_data(model,context.data);install_candidate_joints(context,state,target['joint_values'])
    held=any(c['predicate']=='lifted_held' for c in conditions)
    if not held:
        # Use the actual predecessor/reset aperture and its unchanged SDK
        # formatter state, rather than teleporting fingers to a hard stop.
        for name in context.entry.robots[0].gripper.joints:
            joint=int(context.entry.sim.model.joint_name2id(name));address=int(model.jnt_qposadr[joint]);state.qpos[address]=context.data.qpos[address]
        mujoco.mj_forward(model,state)
    ids=[c['id'] for c in conditions];limits=search['target_stability'];samples=[]
    with temporary_native_state(context,state):
        probe=controller_probe(context,joint_values={},action=lambda ctx:direct_target_action(ctx,conditions),duration_s=limits['duration_s'],max_duration_s=context.profile['max_local_probe_duration_s'],heartbeat=heartbeat,observe=lambda ctx:observe_target_goal(ctx,conditions))
    valid=True
    for row in probe['rows']:
        observed=row['observation'];valid=valid and all(c['status']=='pass' for c in judge_native(row['physics'],physics)) and all(observed['candidate_values'].get(cid) is True for cid in ids) and all(observed['released'].values())
        for entity,binding in context.bindings.items():
            b=binding['body_id'];key=str(b);velocity=np.asarray(row['velocities'][key]);dot=abs(float(np.asarray(row['quaternions'][key])@state.xquat[b]))
            samples.append(dict(elapsed_s=row['time_s']-probe['initial_time_s'],displacement_m=float(np.linalg.norm(np.asarray(row['positions'][key])-state.xpos[b])),rotation_rad=2*math.acos(min(1.,max(0.,dot))),linear_speed_m_s=float(np.linalg.norm(velocity[3:])),angular_speed_rad_s=float(np.linalg.norm(velocity[:3]))))
    final_goal=probe['rows'][-1]['observation']['goal']['condition_values'] if probe['rows'] else {}
    valid=valid and all(final_goal.get(cid) is True for cid in ids) and bool(samples) and judge_stability_samples(samples,limits)
    interval=dict(kind='direct_target_short_hold',source_basis=dict(required_duration_s=limits['duration_s'],condition_ids=ids,held_exception=held,aperture_basis='actual_predecessor_aperture_with_original_zero_increment_formatter' if not held else 'actual_same_stage_held_contact_control'),start=dict(time_s=probe['initial_time_s'],qpos=state.qpos.tolist()),end=dict(time_s=probe['rows'][-1]['time_s'] if probe['rows'] else probe['initial_time_s'],integration_state=probe['final_integration_state']),complete_required_interval=bool(probe['rows']))
    return dict(status='pass' if valid else 'unknown',reason='actual_direct_target_goal_and_stability' if valid else 'actual_direct_target_goal_or_stability_miss',samples_checked=probe['samples_checked'],probe=probe,stability_samples=samples,operation_interval=interval,reference_qpos=state.qpos.tolist(),condition_ids=ids,scope='direct_target_short_probe_not_executed_placement_or_full_solution')


def _unknown(reason):return dict(status='unknown',reason=reason,samples_checked=0)


def finish_source_branch(reduced):
    if reduced['selected'] is not None:return reduced['selected']
    if reduced['fallback'] is not None:return dict(reduced['fallback'],key_poses=reduced['best_key'])
    return dict(grasp=_unknown('finite_source_contact_miss'),key_poses=_unknown('finite_source_contact_ik_miss'),local_path=_unknown('finite_source_local_approach_miss'),operation_interval=None,attempts=reduced['attempts'])


def finish_target_branch(reduced,intervals):
    if reduced['selected'] is not None:return dict(reduced['selected'],local_attempts=reduced['local_attempts'])
    if reduced['fallback'] is not None:return dict(reduced['fallback'],key_poses=reduced['best_key'],local_attempts=reduced['local_attempts'])
    return dict(key_poses=_unknown('finite_target_local_contact_ik_miss'),local_path=_unknown('finite_target_local_robot_miss'),object_sweep=_unknown(intervals['reason'] if not intervals['candidates'] else 'finite_target_local_payload_miss'),operation_interval=None,object_interval=None,local_attempts=reduced['local_attempts'])


def measure_stage_candidates(context,pool,groups,heartbeat):
    from .local_parallel import evaluate_local_groups
    return evaluate_local_groups(context,pool,groups,heartbeat=heartbeat)


def _composite(intervals):
    usable=[i for i in intervals if i is not None]
    return dict(kind='composite',source_basis=dict(required_segments=usable),start=usable[0]['start'] if usable else {},end=usable[-1]['end'] if usable else {},complete_required_interval=bool(usable) and all(i['complete_required_interval'] for i in usable))


def _grasp_approach(context,condition,parameters,morphology,heartbeat,*,pool=None):
    from .native_candidates import iter_native_grasp_candidates
    from .local_witness import measure_local_approach
    wrapper=context.entry.sim.model;site=int(wrapper.site_name2id(morphology['site_name']));arm=[int(wrapper.joint_name2id(n)) for n in context.entry.robots[0].robot_model.joints]
    if pool is not None:
        from .local_parallel import local_candidate_jobs,evaluate_local_candidates
        jobs=local_candidate_jobs(context,condition,parameters,morphology,kind='source')
        reduced=evaluate_local_candidates(context,pool,jobs,kind='source',heartbeat=heartbeat)
        if reduced['selected'] is not None:return reduced['selected']
        if reduced['fallback'] is not None:return dict(reduced['fallback'],key_poses=reduced['best_key'])
        return dict(grasp=_unknown('finite_source_contact_miss'),key_poses=_unknown('finite_source_contact_ik_miss'),local_path=_unknown('finite_source_local_approach_miss'),operation_interval=None,attempts=reduced['attempts'])
    fallback=None;attempts=[];best_key=None
    for grasp in iter_native_grasp_candidates(context,condition['subject'].split('.')[0],joint_values={},parameters=parameters,closure_samples=context.profile['native_measurement_plan']['search']['gripper_closure_samples'],heartbeat=heartbeat,attempts=attempts):
        local=measure_local_approach(context,grasp,site,arm,parameters=parameters,heartbeat=heartbeat);row=dict(grasp=grasp,**local)
        if best_key is None or local['key_poses']['status']=='pass':best_key=local['key_poses']
        if fallback is None:fallback=row
        if local['local_path']['status']=='pass':return row
    if fallback is not None:return dict(fallback,key_poses=best_key)
    return dict(grasp=_unknown('finite_source_contact_miss'),key_poses=_unknown('finite_source_contact_ik_miss'),local_path=_unknown('finite_source_local_approach_miss'),operation_interval=None,attempts=attempts)


def local_configuration_values(context,condition,conditions,target_values):
    """Only this operation and its actual support/fixture dependencies.

    The complete terminal scene is checked independently. A future upper item
    must not already occupy a lower item's approach region during that lower
    operation; these constructed local states are not an executed sequence.
    """
    by_subject={}
    for row in conditions:by_subject.setdefault(row['subject'].split('.')[0],[]).append(row)
    needed=set()
    def visit(entity):
        if not entity or entity in needed:return
        needed.add(entity)
        for row in by_subject.get(entity,[]):visit((row.get('target') or '').split('.')[0])
    visit(condition['subject'].split('.')[0]);result={}
    for entity in needed:
        binding=context.bindings.get(entity)
        if binding is None:continue
        names=binding.get('joint_names')
        if names is None:names=[context.entry.sim.model.joint_id2name(j) for j in binding['joint_ids']]
        for name in names:
            if name in target_values:result[name]=target_values[name]
    return result


def _target_local(context,condition,target,functional,parameters,morphology,heartbeat,*,operation_joint_values=None,pool=None):
    import numpy as np
    import mujoco
    from .kinematics import clone_native_data
    from .native_candidates import install_candidate_joints,iter_native_grasp_candidates
    from .native_context import temporary_native_state
    from .local_witness import functional_intervals,measure_local_approach,measure_attached_local,check_payload_interval
    from runtime_plugins.tg_generated_env.functional_geometry import collect_functional_records
    state=clone_native_data(context.model,context.data);install_candidate_joints(context,state,target['joint_values'] if operation_joint_values is None else operation_joint_values)
    with temporary_native_state(context,state):functional=collect_functional_records(context,condition)
    intervals=functional_intervals(context,condition,state,functional,morphology,parameters=parameters)
    fallback=None;best_key=None;attempts=[];released=condition['predicate'] in ('on_released','inside_released','stack_stable') or condition_profile(context.profiles,condition).get('require_released') is True
    for interval in intervals['candidates']:
        local_state=clone_native_data(context.model,state)
        if released:local_state.qpos[:]=interval['start_qpos'];mujoco.mj_forward(context.model,local_state)
        with temporary_native_state(context,local_state):
            if pool is not None:
                from .local_parallel import local_candidate_jobs,evaluate_local_candidates
                jobs=local_candidate_jobs(context,condition,parameters,morphology,kind='target',interval=interval,released=released)
                reduced=evaluate_local_candidates(context,pool,jobs,kind='target',heartbeat=heartbeat)
                attempts.extend(reduced['local_attempts'])
                key=reduced['best_key']
                if key is not None and (best_key is None or key['status']=='pass'):best_key=key
                if fallback is None:fallback=reduced['fallback']
                if reduced['selected'] is not None:return dict(reduced['selected'],local_attempts=attempts)
                continue
            source_attempts=[]
            for grasp in iter_native_grasp_candidates(context,condition['subject'].split('.')[0],joint_values={},parameters=parameters,closure_samples=context.profile['native_measurement_plan']['search']['gripper_closure_samples'],heartbeat=heartbeat,attempts=source_attempts):
                heartbeat()
                if released:
                    wrapper=context.entry.sim.model;robot=context.entry.robots[0];site=int(wrapper.site_name2id(morphology['site_name']));arm=[int(wrapper.joint_name2id(n)) for n in robot.robot_model.joints]
                    row=measure_local_approach(context,grasp,site,arm,parameters=parameters,heartbeat=heartbeat)
                    joints=[int(wrapper.joint_name2id(n)) for n in [*robot.robot_model.joints,*robot.gripper.joints]]
                    sweep=check_payload_interval(context,interval,parameters=parameters,heartbeat=heartbeat,reference_qpos=row['retreat_qpos'],robot_joint_ids=joints) if row['local_path']['status']=='pass' else _unknown('local_release_entry_robot_miss')
                    row=dict(row,object_sweep=sweep,object_interval=sweep.get('operation_interval'))
                else:
                    row=measure_attached_local(context,grasp,interval,morphology,parameters=parameters,heartbeat=heartbeat);row['object_interval']=row['operation_interval']
                row['grasp']=grasp;attempts.append(dict(candidate_id=grasp['candidate']['candidate_id'],key_status=row['key_poses']['status'],path_status=row['local_path']['status'],sweep_status=row['object_sweep']['status']))
                if best_key is None or row['key_poses']['status']=='pass':best_key=row['key_poses']
                if fallback is None:fallback=row
                if row['local_path']['status']=='pass' and row['object_sweep']['status']=='pass':return dict(row,local_attempts=attempts)
    if fallback is not None:return dict(fallback,key_poses=best_key,local_attempts=attempts)
    return dict(key_poses=_unknown('finite_target_local_contact_ik_miss'),local_path=_unknown('finite_target_local_robot_miss'),object_sweep=_unknown(intervals['reason'] if not intervals['candidates'] else 'finite_target_local_payload_miss'),operation_interval=None,object_interval=None,local_attempts=attempts)


def measure(context,plan,heartbeat):
    """Use one resource-budgeted pool for this seed, retaining serial fallback."""
    from .native_parallel import NativePool
    from .native_parallel_context import context_payload
    with NativePool(initializer='task_generator.native_parallel_context:open_worker_context',payload=context_payload(context),heartbeat=heartbeat) as pool:
        return _measure(context,plan,heartbeat,pool=pool)


def _measure(context,plan,heartbeat,*,pool=None):
    """Measure all requested local evidence on original and constructed states."""
    import numpy as np
    import mujoco
    from .kinematics import clone_native_data,check_joint_sweep
    from .native_candidates import construct_native_target_scene,install_candidate_joints,measure_gripper_geometry
    from .native_context import temporary_native_state
    from .native_precision import measure_precision_parameters
    from .stage_context import stage_plan,predecessor_values,changed_joint_values
    from .native_verifier_child import _joint_measurements
    from .oracle_scope import make_local_claim,AUTOMATIC_SCHEMA
    from runtime_plugins.tg_generated_env.functional_geometry import collect_functional_records
    definition=context.profile['native_measurement_plan'];require(definition['schema_version']==AUTOMATIC_SCHEMA,'explicit local collector version required')
    from .native_auto import validate_automatic_plan
    validate_automatic_plan(plan,definition)
    model=context.model;kinematics=context.profile['kinematics'];search=definition['search'];physics=dict(context.profile['physics'],profile_ref=context.profile['id'])
    conditions={c['id']:c for c in context.config['definition']['goal']['conditions']};graph=stage_plan(context.config)
    morphology=measure_gripper_geometry(context);changes={};stages=[];stage_status={};targets={};before_states={};stage_conditions={};records={};precision={};source={};local={};holds={};mechanisms={};pushes={}
    for entry in graph:
        heartbeat();sid=entry['stage_id'];group=[conditions[cid] for cid in entry['condition_ids']];access=predecessor_values(sid,graph,changes);before=clone_native_data(model,context.data);install_candidate_joints(context,before,access['joint_values'])
        with temporary_native_state(context,before):
            # The shared scene must be physically compatible. A complete
            # manipulation continuation is deliberately not a prerequisite.
            target=construct_native_target_scene(context,group,physics=physics,kinematics=kinematics,closure_samples=search['gripper_closure_samples'],heartbeat=heartbeat)
        if access['status']!='pass' or any(stage_status[p]!='pass' for p in access['predecessor_stages']):target=dict(target,status='unknown',reason='predecessor_local_configuration_unresolved')
        stage_status[sid]=target['status'];state=clone_native_data(model,before);install_candidate_joints(context,state,target['joint_values']);changes[sid]=changed_joint_values(context,before,state)
        stages.append(dict(stage_id=sid,condition_ids=entry['condition_ids'],access=access,measurement=target));stage_conditions[sid]=group
        stage_processes={};candidate_groups={};target_job_plans={}
        if pool is not None:
            from .local_parallel import integration_state,stage_check_jobs,stage_process_jobs,handle
            with temporary_native_state(context,before):before_integration=integration_state(context)
            with temporary_native_state(context,state):target_integration=integration_state(context)
            # Integration state does not encode SDK controller/gripper latent
            # state. Keep dynamic probes in the exact original parent context.
            jobs=stage_check_jobs(group,before_state=before_integration,target_state=target_integration,target=target,morphology=morphology,physics=physics,search=search,kinematics=kinematics,precision=precision,needs_hold=False)
            measured=pool.evaluate(jobs,handler='task_generator.local_parallel:handle',serial=lambda job:handle(context,job,heartbeat))
            for job,row in zip(jobs,measured['results']):
                if job['kind']=='geometry':
                    cid=job['condition']['id'];records[cid]=row['records'];precision[cid]=row['precision']
                else:holds[sid]=row
            jobs=[job for job in stage_process_jobs(group,before_state=before_integration,target=target,morphology=morphology,precision=precision,protocol=search['push_probe']) if job['kind']!='push']
            measured=pool.evaluate(jobs,handler='task_generator.local_parallel:handle',serial=lambda job:handle(context,job,heartbeat))
            stage_processes={job['condition']['id']:row for job,row in zip(jobs,measured['results'])}
        for c in group:
            cid=c['id'];targets[cid]=(sid,target);before_states[cid]=before
            if pool is None:
                with temporary_native_state(context,state):
                    records[cid]=collect_functional_records(context,c);precision[cid]=measure_precision_parameters(context,c,kinematics,divisor=search.get('precision_clearance_divisor',4))
            parameters=precision[cid]['parameters']
            if c['predicate']=='joint_in_state':
                from .local_mechanism import measure_local_mechanism
                if pool is None:
                    with temporary_native_state(context,before):mechanism=measure_local_mechanism(context,c,target,parameters=parameters,morphology=morphology,heartbeat=heartbeat)
                else:mechanism=stage_processes[cid]
                mechanisms[cid]=mechanism
                source[cid]=dict(grasp=_unknown('no_grasp_required_for_scalar_mechanism'),key_poses=mechanism['source_key_poses'],local_path=_unknown('no_required_grasp_path_for_scalar_mechanism'),operation_interval=mechanism['source_configuration_interval'])
                local[cid]=dict(key_poses=mechanism['target_key_poses'],local_path=_unknown('no_required_grasp_path_for_scalar_mechanism'),object_sweep=_unknown('scalar_mechanism_uses_mechanism_sweep'),operation_interval=mechanism['target_configuration_interval'],object_interval=mechanism['mechanism_interval'])
            elif c['predicate']=='pushed_to_region':
                from .local_push import measure_local_push
                with temporary_native_state(context,before):push=measure_local_push(context,c,target,parameters=parameters,morphology=morphology,protocol=search['push_probe'],heartbeat=heartbeat)
                pushes[cid]=push
                source[cid]=dict(grasp=push['grasp'],key_poses=push['source_key_poses'],local_path=push['source_local_path'],operation_interval=push['operation_interval'])
                local[cid]=dict(key_poses=push['target_key_poses'],local_path=push['target_local_path'],object_sweep=push['object_sweep'],operation_interval=push['operation_interval'],object_interval=push['process_interval'])
            elif target['status']=='pass' and precision[cid]['status']!='unknown':
                if pool is None:
                    with temporary_native_state(context,before):source[cid]=_grasp_approach(context,c,parameters,morphology,heartbeat)
                    with temporary_native_state(context,before):local[cid]=_target_local(context,c,target,records[cid],parameters,morphology,heartbeat,operation_joint_values=local_configuration_values(context,c,group,target['joint_values']))
                else:
                    from .local_parallel import local_candidate_jobs,target_candidate_jobs
                    with temporary_native_state(context,before):
                        candidate_groups[cid+':source']=dict(kind='source',jobs=local_candidate_jobs(context,c,parameters,morphology,kind='source'))
                        target_job_plans[cid]=target_candidate_jobs(context,c,target,parameters,morphology,operation_joint_values=local_configuration_values(context,c,group,target['joint_values']))
                    candidate_groups[cid+':target']=dict(kind='target',jobs=target_job_plans[cid]['jobs'])
            else:
                missing=_unknown('common_target_or_precision_configuration_unresolved');source[cid]=dict(grasp=missing,key_poses=missing,local_path=missing,operation_interval=None);local[cid]=dict(key_poses=missing,local_path=missing,object_sweep=missing,operation_interval=None,object_interval=None)
        if candidate_groups:
            measured=measure_stage_candidates(context,pool,candidate_groups,heartbeat)
            for c in group:
                cid=c['id']
                if cid+':source' not in measured:continue
                src=measured[cid+':source'];dst=measured[cid+':target']
                source[cid]=finish_source_branch(src)
                local[cid]=finish_target_branch(dst,target_job_plans[cid]['intervals'])
        if any(spec.kind=='short_stability' and spec.condition_id in entry['condition_ids'] for spec in plan):
            with temporary_native_state(context,before):holds[sid]=measure_target_hold(context,target,group,morphology,physics=physics,search=search,heartbeat=heartbeat)
    results={}
    for spec in plan:
        heartbeat();cid=spec.condition_id;kind=spec.kind;mode='source_geometry';parameters=kinematics;reference=context.data.qpos.tolist();interval=None
        if cid is None:
            complete=all(s['measurement']['status']=='pass' for s in stages) and all(row['local_path']['status']=='pass' and row['object_sweep']['status']=='pass' for c,row in local.items() if conditions[c]['predicate']!='joint_in_state')
            raw=dict(condition_ids=list(conditions),edges=context.config['definition']['goal'].get('order_edges',[]),terminal_boxes=[],state_requirements=[],geometry_complete=complete,stage_measurements=stages,status='pass' if complete else 'unknown',reason='actual_common_target_and_required_local_spaces' if complete else 'common_configuration_or_required_local_space_unresolved',samples_checked=len(stages))
            mode='shared_configuration';interval=dict(kind='common_stage_configurations',source_basis=dict(stage_plan=graph),start=dict(qpos=reference),end=dict(stages=[s['measurement']['joint_values'] for s in stages]),complete_required_interval=complete)
        else:
            c=conditions[cid];sid,target=targets[cid];parameters=precision[cid]['parameters'];reference=before_states[cid].qpos.tolist();src=source[cid];dst=local[cid]
            if kind in ('grasp','support','cavity','fit','thread','hang','push'):
                candidate=src['grasp'] if kind in ('grasp','push') else target['condition_results'][cid]
                count=candidate.get('samples_checked',len(candidate.get('attempts',[])))
                status='pass' if candidate.get('status')=='pass' and count>0 and precision[cid]['status']!='unknown' else 'unknown'
                witness=dict(status=status,reason='actual_source_local_geometry' if status=='pass' else 'finite_source_local_geometry_miss',samples_checked=count,candidate_measurement=candidate)
                raw=dict(status=status,reason=witness['reason'],samples_checked=count,native_geometry_witness=witness,source_functional_records=records[cid])
            elif kind=='joint':raw=dict(_joint_measurements(context,c,dict(joint=condition_profile(context.profiles,c)['joint_ref'])),samples_checked=1)
            elif kind=='key_poses':
                raw=combine_measurements([src['key_poses'],dst['key_poses']],'independent_source_and_target_critical_poses');mode='kinematic_configuration'
            elif kind=='local_path':
                raw=dict(pushes[cid]['local_path']) if cid in pushes else combine_measurements([src['local_path'],dst['local_path']],'actual_required_source_and_target_local_segments');mode='kinematic_segment';interval=pushes[cid]['operation_interval'] if cid in pushes else _composite([src.get('operation_interval'),dst.get('operation_interval')])
            elif kind=='object_sweep':
                raw=dict(dst['object_sweep']);mode='dynamic_probe' if cid in pushes else 'kinematic_segment';interval=dst.get('object_interval')
            elif kind=='mechanism_sweep':
                raw=dict(mechanisms[cid]['mechanism_sweep']);mode='kinematic_segment';interval=mechanisms[cid]['mechanism_interval']
            elif kind=='short_stability':
                raw=dict(holds[sid]);mode='dynamic_probe';interval=raw.get('operation_interval');reference=raw.get('reference_qpos',reference);parameters=dict(parameters,physics=physics,stability=search['target_stability'])
            elif kind=='push_process':raw=dict(pushes[cid]['push_process']);mode='dynamic_probe';interval=pushes[cid]['process_interval']
            else:raise ValueError('missing required local checker: '+kind)
            raw['precision_sampling']=precision[cid]
        if interval is None:
            interval=dict(kind='measured_local_configuration',source_basis=dict(kind=kind,condition_id=cid,source_records=records.get(cid,{})),start=dict(qpos=reference),end=dict(qpos=reference),complete_required_interval=raw.get('status')=='pass' or kind=='joint')
        raw['claim']=make_local_claim(context,spec,evidence_mode=mode,reference_qpos=reference,state_origin='constructed_local_configuration',operation_interval=interval,samples_checked=raw.get('samples_checked',0),parameters=parameters)
        results[spec.check_id]=raw
    require(set(results)=={s.check_id for s in plan},'local collector condition coverage incomplete')
    return results
