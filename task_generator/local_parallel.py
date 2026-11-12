"""Independent native work items and original-order local evidence reduction.

The executor owns processes/resources. This module owns check semantics only;
no mutable native data or controller is shared between workers.
"""
from runtime_plugins.tg_generated_env.profile_binding import condition_profile
from task_proposer.contracts import require


def integration_state(context):
    import numpy as np
    import mujoco
    spec=mujoco.mjtState.mjSTATE_INTEGRATION
    state=np.empty(mujoco.mj_stateSize(context.model,spec))
    mujoco.mj_getState(context.model,context.data,state,spec)
    return state.tolist()


def stage_check_jobs(conditions,*,before_state,target_state,target,morphology,physics,search,kinematics,precision,needs_hold):
    """Static condition checks and exactly one shared, actual stage probe."""
    jobs=[dict(kind='geometry',condition=c,integration_state=target_state,morphology=morphology,kinematics=kinematics,search=search) for c in conditions]
    if needs_hold:jobs.append(dict(kind='hold',conditions=conditions,integration_state=before_state,target=target,morphology=morphology,physics=physics,search=search))
    return jobs


def stage_process_jobs(conditions,*,before_state,target,morphology,precision,protocol):
    jobs=[]
    for condition in conditions:
        kind={'joint_in_state':'mechanism','pushed_to_region':'push'}.get(condition['predicate'])
        if kind is not None:jobs.append(dict(kind=kind,condition=condition,integration_state=before_state,target=target,morphology=morphology,parameters=precision[condition['id']]['parameters'],protocol=protocol))
    return jobs


def local_candidate_jobs(context,condition,parameters,morphology,*,kind,interval=None,released=False):
    from .native_candidates import prepare_native_grasp_search
    search=prepare_native_grasp_search(context,condition['subject'].split('.')[0],joint_values={})
    state=integration_state(context)
    return [dict(kind=kind,index=index,integration_state=state,condition=condition,parameters=parameters,morphology=morphology,interval=interval,released=released,candidate=candidate) for index,candidate in enumerate(search['candidates'])]


def target_candidate_jobs(context,condition,target,parameters,morphology,*,operation_joint_values=None):
    import mujoco
    from .kinematics import clone_native_data
    from .native_candidates import install_candidate_joints
    from .native_context import temporary_native_state
    from .local_witness import functional_intervals
    from runtime_plugins.tg_generated_env.functional_geometry import collect_functional_records
    state=clone_native_data(context.model,context.data)
    install_candidate_joints(context,state,target['joint_values'] if operation_joint_values is None else operation_joint_values)
    with temporary_native_state(context,state):functional=collect_functional_records(context,condition)
    intervals=functional_intervals(context,condition,state,functional,morphology,parameters=parameters)
    released=condition['predicate'] in ('on_released','inside_released','stack_stable') or condition_profile(context.profiles,condition).get('require_released') is True
    jobs=[]
    for index,interval in enumerate(intervals['candidates']):
        local_state=clone_native_data(context.model,state)
        if released:local_state.qpos[:]=interval['start_qpos'];mujoco.mj_forward(context.model,local_state)
        with temporary_native_state(context,local_state):
            jobs.extend(dict(job,interval_index=index) for job in local_candidate_jobs(context,condition,parameters,morphology,kind='target',interval=interval,released=released))
    return dict(jobs=jobs,intervals=intervals)


def accepted_local(result,kind):
    row=result['row']
    return row is not None and row['local_path']['status']=='pass' and (kind=='source' or row['object_sweep']['status']=='pass')


def reduce_local_results(results,*,kind):
    """Fold the evaluated original-order prefix, including unsuccessful IK.

    The executor may complete jobs in any order, but must return input order.
    Only an original-order success ends the search. Independent key-pose
    evidence survives a miss of the required local segment.
    """
    require(kind in ('source','target'),'local branch kind required')
    attempts=[];direction_attempts=[];direction=None;local_attempts=[];fallback=None;best_key=None;selected=None
    for result in results:
        if result.get('interval_index',0)!=direction:
            direction=result.get('interval_index',0);direction_attempts=[]
        attempts.append(result['record']);row=result['row']
        direction_attempts.append(result['record'])
        if row is None:continue
        row['grasp']=dict(row['grasp'],attempts=direction_attempts,samples_checked=sum(len(a.get('closure_samples',[])) for a in direction_attempts))
        if best_key is None or row['key_poses']['status']=='pass':best_key=row['key_poses']
        if fallback is None:fallback=row
        if kind=='target':local_attempts.append(dict(candidate_id=row['grasp']['candidate']['candidate_id'],key_status=row['key_poses']['status'],path_status=row['local_path']['status'],sweep_status=row['object_sweep']['status']))
        if accepted_local(result,kind):selected=row;break
    return dict(selected=selected,fallback=fallback,best_key=best_key,attempts=attempts,local_attempts=local_attempts)


def handle(context,job,heartbeat):
    """Run a complete check branch/one candidate in an owned worker context."""
    import hashlib
    import json
    import numpy as np
    import mujoco
    from .kinematics import clone_native_data
    from .native_context import temporary_native_state
    from .native_candidates import prepare_native_grasp_search,evaluate_native_grasp_candidate
    from .local_witness import measure_local_approach,measure_attached_local,check_payload_interval
    state=clone_native_data(context.model,context.data)
    mujoco.mj_setState(context.model,state,np.asarray(job['integration_state']),mujoco.mjtState.mjSTATE_INTEGRATION)
    mujoco.mj_forward(context.model,state)
    with temporary_native_state(context,state):
        kind=job['kind'];condition=job.get('condition');parameters=job.get('parameters');morphology=job['morphology']
        if kind=='geometry':
            from .native_precision import measure_precision_parameters
            from runtime_plugins.tg_generated_env.functional_geometry import collect_functional_records
            return dict(records=collect_functional_records(context,condition),precision=measure_precision_parameters(context,condition,job['kinematics'],divisor=job['search'].get('precision_clearance_divisor',4)))
        if kind=='hold':
            from .local_collector import measure_target_hold
            return measure_target_hold(context,job['target'],job['conditions'],morphology,physics=job['physics'],search=job['search'],heartbeat=heartbeat)
        if kind=='mechanism':
            from .local_mechanism import measure_local_mechanism
            return measure_local_mechanism(context,condition,job['target'],parameters=parameters,morphology=morphology,heartbeat=heartbeat)
        if kind=='push':
            from .local_push import measure_local_push
            return measure_local_push(context,condition,job['target'],parameters=parameters,morphology=morphology,protocol=job['protocol'],heartbeat=heartbeat)
        require(kind in ('source','target'),'unknown independent local job')
        # Reuse immutable preparation within a worker, never native state across
        # contexts or different integration states. No per-candidate model load.
        key=hashlib.sha256(json.dumps([job['integration_state'],condition['subject']],sort_keys=True).encode()).hexdigest()
        cache=getattr(context,'_local_grasp_preparation',None)
        if cache is None or cache[0]!=key:
            cache=(key,prepare_native_grasp_search(context,condition['subject'].split('.')[0],joint_values={}))
            context._local_grasp_preparation=cache
        contact=evaluate_native_grasp_candidate(context,cache[1],job['candidate'],parameters=parameters,closure_samples=context.profile['native_measurement_plan']['search']['gripper_closure_samples'],heartbeat=heartbeat)
        grasp=contact['grasp']
        if grasp is None:return dict(record=contact['record'],row=None,interval_index=job.get('interval_index',0))
        wrapper=context.entry.sim.model;robot=context.entry.robots[0]
        site=int(wrapper.site_name2id(morphology['site_name']));arm=[int(wrapper.joint_name2id(n)) for n in robot.robot_model.joints]
        if kind=='source' or job['released']:
            row=measure_local_approach(context,grasp,site,arm,parameters=parameters,heartbeat=heartbeat)
            if kind=='target':
                joints=[int(wrapper.joint_name2id(n)) for n in [*robot.robot_model.joints,*robot.gripper.joints]]
                sweep=check_payload_interval(context,job['interval'],parameters=parameters,heartbeat=heartbeat,reference_qpos=row['retreat_qpos'],robot_joint_ids=joints) if row['local_path']['status']=='pass' else dict(status='unknown',reason='local_release_entry_robot_miss',samples_checked=0)
                row=dict(row,object_sweep=sweep,object_interval=sweep.get('operation_interval'))
        else:
            row=measure_attached_local(context,grasp,job['interval'],morphology,parameters=parameters,heartbeat=heartbeat)
            row['object_interval']=row['operation_interval']
        return dict(record=contact['record'],row=dict(row,grasp=grasp),interval_index=job.get('interval_index',0))


def evaluate_local_candidates(context,pool,jobs,*,kind,heartbeat):
    measured=pool.evaluate(jobs,handler='task_generator.local_parallel:handle',serial=lambda job:handle(context,job,heartbeat),accept=lambda result:accepted_local(result,kind))
    return reduce_local_results(measured['results'],kind=kind)


def evaluate_local_groups(context,pool,groups,*,heartbeat):
    """Schedule all independent condition branches through the one shared pool."""
    measured=pool.evaluate_groups({name:branch['jobs'] for name,branch in groups.items()},handler='task_generator.local_parallel:handle',serial=lambda job:handle(context,job,heartbeat),accept=lambda name,row:accepted_local(row,groups[name]['kind']))
    return {name:reduce_local_results(row['results'],kind=groups[name]['kind']) for name,row in measured.items()}
