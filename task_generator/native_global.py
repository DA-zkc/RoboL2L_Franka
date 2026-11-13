"""Shared observed global controls and private source-state adversaries."""
from runtime_plugins.tg_generated_env.profile_binding import condition_profile
import copy
from task_proposer.contracts import require

GLOBAL_FAULT_KINDS={'source_binding_missing','reopen_seed_changed','positive_goal_displaced'}


def validate_global_fault(request):
    fault=request.get('fault')
    if fault is None:return None
    require(request.get('collection_mode')=='calibration' and request.get('operation')=='global','global faults are calibration-only')
    require(fault.get('kind') in GLOBAL_FAULT_KINDS,'unknown native global fault')
    return fault


def global_negative_controls(config):
    task=config['definition'];require(task['entities'] and task['goal']['conditions'],'source entities/goals required for global controls')
    definitions=[('config_bindings',dict(kind='source_binding_missing',entity=task['entities'][0]['id'])),('runtime_reopen',dict(kind='reopen_seed_changed')),('goal_checker_controls',dict(kind='positive_goal_displaced',condition_id=task['goal']['conditions'][0]['id']))]
    return [dict(check_id=check,stage='global',expected_status='fail',fault=fault) for check,fault in definitions]


def measure_config_bindings(context,build):
    """Compare declared entities with actual source rows and native named IDs."""
    expected={entity['id'] for entity in context.config['definition']['entities']};rows=build['binding_map'];failures=[]
    assets=context.entry._tg['assets'];asset_ids=[row['entity'] for row in assets]
    def check(ok,reason):
        if not ok:failures.append(reason)
    check(len(asset_ids)==len(set(asset_ids)) and set(asset_ids)==expected,'source_asset_coverage')
    check({row['entity'] for row in rows}==expected and len(rows)==len(expected),'build_binding_coverage')
    check(set(context.bindings)==expected,'actual_binding_coverage')
    check(context.entry._tg['config']==context.config,'native_config_identity')
    observed=[];wrapper=context.entry.sim.model
    for row in rows:
        entity=row['entity'];binding=context.bindings.get(entity)
        if binding is None:continue
        actual=dict(entity=entity)
        try:
            actual['body_id']=int(wrapper.body_name2id(row['body']));check(actual['body_id']>=0 and actual['body_id']==binding['body_id'],'native_body_binding:'+entity)
            for kind,field in [('joint','joints'),('geom','geoms'),('site','sites')]:
                ids=[int(getattr(wrapper,kind+'_name2id')(name)) for name in row[field]];actual[field]=dict(zip(row[field],ids))
                bound=binding['joint_ids'] if kind=='joint' else list(binding[kind+'_ids'].values())
                check(all(value>=0 for value in ids) and set(ids)==set(bound) and len(ids)==len(set(ids)),'native_'+kind+'_binding:'+entity)
        except (ValueError,KeyError) as exc:failures.append('native_name_lookup:'+entity+':'+str(exc))
        observed.append(actual)
    return dict(status='fail' if failures else 'pass',reason='actual_source_native_binding_comparison',failures=failures,expected_entities=sorted(expected),actual_source_assets=[dict(entity=a['entity'],asset_ref=a.get('asset_ref')) for a in assets],observed_bindings=observed)


def measure_reopen(first,reopened,verify_reopen):
    """Use the unchanged original comparator for positives and adversaries."""
    try:comparison=verify_reopen(first,reopened)
    except ValueError as exc:return dict(status='fail',reason=str(exc),comparison=None)
    require(isinstance(comparison,dict),'original reopen comparison must return measured errors')
    return dict(status='pass',reason='actual_original_same_seed_reopen_comparison',comparison=comparison)


def replay_goal_frames(context,frames,heartbeat,*,stop_condition_id=None):
    """Replay source qpos/action frames and query the actual checker.

    Mutates only this private collector entry. Callers use a fresh context or
    temporary_native_state when they need restoration; no goal value is set.
    """
    import mujoco
    import numpy as np
    from task_generator.physics import judge_native
    observations=[];applied_actions=[];physical=True;profile=context.profile;source_action=None
    def observe():
        nonlocal physical
        context.entry._observe_push_monitors();goal=context.entry.observe_generated_goal();snapshot=context.snapshot()
        physical=physical and all(row['status']=='pass' for row in judge_native(snapshot['physics'],dict(profile['physics'],profile_ref=profile['id'])))
        observations.append(dict(goal=goal,state=snapshot))
        return bool(stop_condition_id is not None and goal.get('condition_values',{}).get(stop_condition_id) is True)
    require(frames,'source checker frames required')
    for frame in frames:
        for name,values in frame['joint_values'].items():
            joint=int(context.entry.sim.model.joint_name2id(name));require(0<=joint<context.model.njnt,'source frame joint missing')
            address=int(context.model.jnt_qposadr[joint]);size=(7,4,1,1)[int(context.model.jnt_type[joint])]
            array=np.asarray(values,dtype=float).reshape(-1);require(len(array)==size and np.isfinite(array).all(),'invalid checker control native joint frame');context.data.qpos[address:address+size]=array
        if 'native_qvel' in frame:
            velocity=np.asarray(frame['native_qvel'],dtype=float)
            require(velocity.shape==context.data.qvel.shape and np.isfinite(velocity).all(),'invalid source native velocity frame')
            context.data.qvel[:]=velocity
        elif frame.get('reset_velocities',True):context.data.qvel[:]=0
        mujoco.mj_forward(context.model,context.data)
        if frame['joint_values']:
            for robot in getattr(context.entry,'robots',[]):robot.controller.update(force=True)
        reached=observe()
        steps=frame.get('physics_steps',0);require(type(steps) is int and 0<=steps<=profile['max_checker_control_steps'],'bounded native checker control steps required')
        if frame.get('controller_condition_ids'):
            from task_generator.native_control import target_hold_action
            source_ids=frame['controller_condition_ids'];conditions={c['id']:c for c in context.config['definition']['goal']['conditions']}
            require(source_ids and len(set(source_ids))==len(source_ids) and set(source_ids)<=set(conditions),'invalid source controller condition binding')
            source_action=target_hold_action(context,[conditions[cid] for cid in source_ids])
        action=np.asarray(source_action if source_action is not None else frame.get('action',[0.]*context.entry.action_dim),dtype=float);require(action.shape==(context.entry.action_dim,) and np.isfinite(action).all(),'actual original control action required')
        if 'native_gripper_target' in frame:
            from task_generator.native_control import synchronize_gripper_target
            require(not frame.get('controller_condition_ids'),'ambiguous source gripper replay intent')
            require(action[-1]==0.,'interior aperture replay must hold original gripper target')
            synchronize_gripper_target(context,frame['native_gripper_target'])
        period=max(1,round(context.entry.control_timestep/context.model.opt.timestep))
        if reached:break
        applied_actions.append(dict(time_s=float(context.data.time),action=action.tolist(),physics_steps=0,controller_condition_ids=frame.get('controller_condition_ids',[]),native_gripper_target=frame.get('native_gripper_target')))
        for index in range(steps):
            heartbeat();context.entry._pre_action(action,policy_step=index%period==0);mujoco.mj_step(context.model,context.data);applied_actions[-1]['physics_steps']+=1;reached=observe()
            if reached:break
        if reached:break
    return dict(observations=observations,physical=physical,goal=context.entry._tg_bridge.query(),processes=observe_processes(context),applied_actions=applied_actions)


def displaced_positive_frames(context,condition,frames):
    """Move native coordinates away from a source positive; retain expectation."""
    model=context.model;profile=condition_profile(context.profiles,condition);subject=condition['subject'].split('.')[0];result=copy.deepcopy(frames)
    if condition['predicate']=='joint_in_state':
        name=profile['joint_ref'];joint=int(context.entry.sim.model.joint_name2id(name));low,high=map(float,model.jnt_range[joint]);a,b=profile['target_interval']
        options=[(low,min(high,a)),(max(low,b),high)];outside=max(options,key=lambda pair:pair[1]-pair[0]);require(outside[1]>outside[0],'source mechanism has no false target interval')
        for frame in result:frame['joint_values'][name]=[(outside[0]+outside[1])/2]
    else:
        free=[j for j in context.bindings[subject]['joint_ids'] if model.jnt_type[j]==0];require(len(free)==1,'source positive displacement needs free subject')
        joint=free[0];name=context.entry.sim.model.joint_id2name(joint);address=int(model.jnt_qposadr[joint]);distance=2*max(float(model.stat.extent),.01)
        for frame in result:
            pose=list(frame['joint_values'].get(name,context.data.qpos[address:address+7].tolist()));pose[0]+=distance;frame['joint_values'][name]=pose
    return result


def observe_processes(context):
    """Read production monitors, retaining condition-specific source bindings."""
    rows={}
    for condition in context.config['definition'].get('goal',{}).get('conditions',[]):
        profile=condition_profile(context.profiles,condition);ref=profile.get('process_profile')
        if ref is None:continue
        monitor=getattr(context.entry,'_tg_push',{}).get(condition['id'])
        if monitor is None:continue
        rows.setdefault(ref,[]).append(dict(condition_id=condition['id'],valid=bool(monitor.valid),contact_seen=bool(monitor.contact_seen),violated=bool(monitor.violated)))
    return {ref:dict(valid=all(row['valid'] for row in values),conditions=values) for ref,values in rows.items()}


def process_control_coverage(config,rows):
    required=set(config['definition']['goal'].get('process_constraints',[]))
    require(all(row['process_ref'] in required and type(row['expected']) is bool for row in rows),'undeclared process checker control')
    missing=[dict(process_ref=ref,expected=value) for ref in sorted(required) for value in (True,False) if not any(row['process_ref']==ref and row['expected']==value for row in rows)]
    for condition in config['definition']['goal'].get('conditions',[]):
        if condition['predicate']=='pushed_to_region':
            for value in (True,False):
                if not any(row.get('condition_id')==condition['id'] and row['expected']==value for row in rows):missing.append(dict(condition_id=condition['id'],expected=value))
    status='fail' if any(not row['passed'] for row in rows) else 'unknown' if missing else 'pass'
    return dict(status=status,missing=missing,scope='actual_process_monitor_positive_and_negative_controls')


def source_positive_frames(joint_values,*,action_dim,timestep,settling_s,stable_duration_s,max_steps):
    """Observe a bounded source settling interval plus its full temporal goal."""
    import math
    require(all(type(v) in (int,float) and math.isfinite(v) and v>=0 for v in (settling_s,stable_duration_s)) and math.isfinite(timestep) and timestep>0,'finite source fixture observation durations required')
    require(type(max_steps) is int and max_steps>0,'positive per-frame physics budget required')
    remaining=math.ceil(settling_s/timestep)+math.ceil(stable_duration_s/timestep)+1;frames=[]
    while remaining:
        count=min(remaining,max_steps)
        frames.append(dict(joint_values=copy.deepcopy(joint_values) if not frames else {},physics_steps=count,action=[0.]*action_dim,reset_velocities=not frames))
        remaining-=count
    return frames
