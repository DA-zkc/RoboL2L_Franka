"""One frozen native collector/registration child for every generated family.

Private necessary-condition probes, not an expert policy or Player episode.
Source certificates and candidate probe data are scope-bound and required;
missing implementation/data is a global failure, not a candidate search miss.
"""
from runtime_plugins.tg_generated_env.profile_binding import condition_profile
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys
from task_proposer.artifacts import read_ref,file_ref,seal,publish
from task_proposer.contracts import require
from task_proposer.identity import canonical


def _eid(ref):return 'native:'+hashlib.sha256(canonical(ref).encode()).hexdigest()



def load_registration_tool(policy,lock):
    """Load the unchanged original registration API from its runtime inventory."""
    import importlib.util
    if policy.get('registration_closure'):
        from task_generator.native_registration import load_registration
        return load_registration(policy['registration_closure'])
    ref=policy['registration_tool'];read_ref(ref,json_value=False)
    path=Path(ref['path']).resolve();runtime=Path(lock['runtime_root']).resolve()
    require(path.is_relative_to(runtime),'original registration tool outside locked runtime')
    relative=path.relative_to(runtime).as_posix();inventory=read_ref(lock['isolation_manifest'])['source_hashes']
    require(inventory.get(relative)==ref['sha256'],'original registration tool is not locked')
    spec=importlib.util.spec_from_file_location('_tg_original_registration',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    require(all(callable(getattr(module,name,None)) for name in ('capture_snapshot','register','verify_reopen')),'original registration API missing')
    return module

def scope_facts(context):
    controller=context.entry.robots[0].controller
    import inspect
    assets=context.entry._tg['assets']
    hashes=sorted({digest for a in assets for digest in a['source_hashes'].values()})
    # Assets carry their physical scale in source bytes unless a versioned
    # scaling adapter declares otherwise. Missing scale evidence never guesses.
    scales={}
    for asset in assets:scales.setdefault(asset['asset_ref'],set()).add(float(asset.get('scale',1.)))
    scales={key:sorted(values) for key,values in scales.items()}
    def value(x):
        if x is None or type(x) in (str,bool,int,float):return x
        if isinstance(x,dict):return {key:value(v) for key,v in x.items()}
        if isinstance(x,(list,tuple)):return [value(v) for v in x]
        if hasattr(x,'tolist'):return value(x.tolist())
        raise ValueError('unbound native controller configuration value: '+type(x).__name__)
    configuration=value({key:v for key,v in context.entry.robots[0].controller_config.items() if key!='sim'})
    identity=dict(source=file_ref(inspect.getfile(type(controller))),configuration=configuration)
    return dict(asset_hashes=hashes,scales=scales,controller_hash=hashlib.sha256(canonical(identity).encode()).hexdigest(),controller_definition=identity)


def _geometry(context,row,kind):
    certificate=read_ref(row['geometry_ref'])
    require(certificate.get('schema_version')=='native_functional_geometry_v1','source functional geometry certificate required')
    facts=scope_facts(context)
    require(certificate.get('asset_hashes')==facts['asset_hashes'] and certificate.get('scales')==facts['scales'],'functional geometry certificate outside actual asset/scale scope')
    require(certificate.get('source_refs'),'functional geometry has no source evidence')
    for ref in certificate['source_refs']:read_ref(ref,json_value=False)
    measurements=dict(certificate['measurements'][kind])
    measurements['source_certificate']=row['geometry_ref']['sha256']
    return measurements


def _pose(context,pose):
    import numpy as np
    local=np.asarray(pose['position_m'],dtype=float)
    require(local.shape==(3,) and np.isfinite(local).all(),'invalid necessary pose')
    if pose['frame']=='world':return local,pose.get('rotation')
    body=context.bindings[pose['frame']]['body_id'];rotation=context.data.xmat[body].reshape(3,3)
    target=context.data.xpos[body]+rotation@local
    orientation=None if pose.get('rotation') is None else rotation@np.asarray(pose['rotation'])
    return target,orientation


def _robot_binding(context):
    source=context.profile['robot_binding'];model=context.entry.sim.model
    return int(model.site_name2id(source['site_name'])),[int(model.joint_name2id(n)) for n in source['joint_names']]


def _joint_measurements(context,condition,row):
    profile=condition_profile(context.profiles,condition);binding=context.bindings[condition['subject'].split('.')[0]]
    names=binding['joint_names'];name=row['joint'];require(name in names,'mechanism probe bound to another entity')
    j=binding['joint_ids'][names.index(name)];model=context.model
    return dict(native_joint_type={2:'slide',3:'hinge'}.get(int(model.jnt_type[j]),'other'),expected_joint_type=profile['joint_type'],
        axis_norm=math.sqrt(sum(float(x)**2 for x in model.jnt_axis[j])),target_interval=profile['target_interval'],
        native_limits=model.jnt_range[j].tolist(),mechanism=profile['mechanism'],expected_mechanism=profile['mechanism'],
        unreleased_latch=bool(row.get('unreleased_latch',False)))


def collect_oracles(context,plan,heartbeat):
    """Collect measured local evidence, sharing native primitives across goals."""
    import mujoco
    import numpy as np
    from task_generator.kinematics import find_pose_witness,check_joint_sweep,check_free_body_sweep
    from task_generator.path_search import find_local_path as check_local_sweep
    from task_generator.native_verifier import validate_measurement_plan
    inputs=context.profile['native_measurement_plan'];validate_measurement_plan(plan,inputs)
    if inputs.get('schema_version') in ('automatic_native_v1','automatic_native_v2'):
        from task_generator.native_auto import measure
        return measure(context,plan,heartbeat)
    conditions={c['id']:c for c in context.config['definition']['goal']['conditions']}
    measurements={};cache={}
    for spec in plan:
        heartbeat();row=inputs[spec.condition_id if spec.condition_id is not None else 'shared_scene']
        if spec.kind in ('grasp','support','cavity','fit','thread','hang','push','clearance'):
            measurements[spec.check_id]=_geometry(context,row,spec.kind)
        elif spec.kind=='joint':measurements[spec.check_id]=_joint_measurements(context,conditions[spec.condition_id],row)
        elif spec.kind=='mechanism_sweep':
            condition=conditions[spec.condition_id];profile=condition_profile(context.profiles,condition)
            joint=int(context.entry.sim.model.joint_name2id(row['joint']))
            measurements[spec.check_id]=check_joint_sweep(context.model,context.data,joint,profile['target_interval'],parameters=context.profile['kinematics'])
        elif spec.kind in ('key_poses','local_path'):
            if spec.condition_id not in cache:
                from task_generator.native_candidates import measure_pose_groups
                site,joints=_robot_binding(context)
                def measure(pose):
                    heartbeat();position,rotation=_pose(context,pose)
                    witness=find_pose_witness(context.model,context.data,site,joints,position,parameters=context.profile['kinematics'],seed=context.seed,target_rotation=rotation)
                    path=check_local_sweep(context.model,context.data,site,joints,witness['qpos'],parameters=context.profile['kinematics'],seed=context.seed,heartbeat=heartbeat) if witness['status']=='pass' else dict(status='unknown',reason='necessary_pose_search_miss',samples_checked=0)
                    return witness,path
                groups=measure_pose_groups(row['poses'],measure)
                def summarize(group,key):
                    attempts=group['attempts'];value=dict(group[key]) if group['status']=='pass' else dict(status='unknown',reason='finite_necessary_pose_group_search_miss',samples_checked=sum(a[key].get('samples_checked',a[key].get('iterations',0)) for a in attempts))
                    value['candidate_attempts']=attempts;value['selected_index']=group['selected_index'];return value
                cache[spec.condition_id]=([summarize(g,'witness') for g in groups],[summarize(g,'path') for g in groups])
            values=cache[spec.condition_id][0 if spec.kind=='key_poses' else 1]
            passed=all(v['status']=='pass' for v in values)
            measurements[spec.check_id]=dict(status='pass' if passed else 'unknown',reason='all_necessary_local_witnesses_measured' if passed else 'finite_local_search_miss',samples_checked=sum(v.get('samples_checked',v.get('iterations',0)) for v in values),witnesses=values)
        elif spec.kind=='object_sweep':
            values=[]
            for path in row['object_paths']:
                joint=int(context.entry.sim.model.joint_name2id(path['joint']))
                require(joint in context.bindings[conditions[spec.condition_id]['subject'].split('.')[0]]['joint_ids'],'object sweep belongs to another goal entity')
                require(path.get('source_refs'),'candidate transport attachment/pose source required')
                for ref in path['source_refs']:read_ref(ref,json_value=False)
                values.append(check_free_body_sweep(context.model,context.data,joint,path['target_pose'],parameters=context.profile['kinematics']))
            require(values,'nonempty object transport witness required')
            passed=all(v['status']=='pass' for v in values)
            measurements[spec.check_id]=dict(status='pass' if passed else 'unknown',reason='all_candidate_object_sweeps_measured' if passed else 'finite_object_sweep_miss',samples_checked=sum(v['samples_checked'] for v in values),witnesses=values)
        elif spec.kind in ('short_stability','push_process'):
            measurements[spec.check_id]=short_probe(context,row[spec.kind],kind=spec.kind,heartbeat=heartbeat)
        elif spec.kind=='shared_scene':
            # Source-derived dependencies and explicit shared-state/terminal
            # constraints are data, never inferred from a successful rollout.
            measurements[spec.check_id]=collect_shared_scene(context,row,heartbeat)
        else:raise ValueError('native collector implementation missing: '+spec.kind)
    return measurements



def collect_shared_scene(context,row,heartbeat):
    """Measure every configured stage in one shared candidate scene.

    Candidate scene assembly is a local witness, not a successful sequence.
    Re-solve required key poses *after* the stage's fixture/object changes.
    """
    import mujoco
    import numpy as np
    from task_generator.kinematics import find_pose_witness,clone_native_data
    from task_generator.path_search import find_local_path as check_local_sweep
    from task_generator.physics import measure_native,judge_native
    source=read_ref(row['shared_scene'])
    require(source.get('schema_version')=='native_shared_scene_plan_v1' and source.get('config_hash')==context.build['config']['sha256'],'shared scene plan/config mismatch')
    require(source.get('source_refs'),'shared scene source evidence required')
    for ref in source['source_refs']:read_ref(ref,json_value=False)
    goal=context.config['definition']['goal'];conditions={c['id']:c for c in goal['conditions']}
    stages=source['stages'];covered=[cid for stage in stages for cid in stage['condition_ids']]
    require(len(covered)==len(set(covered)) and set(covered)==set(conditions),'exact shared-stage condition coverage required')
    if goal['mode']=='simultaneous_terminal':require(len(stages)==1,'simultaneous goals require a common terminal scene')
    composition=context.config['definition'].get('composition')
    if composition:
        expected={s['stage_id']:set(s['condition_ids']) for s in composition['stages']}
        require({s['stage_id']:set(s['condition_ids']) for s in stages}==expected,'source shared stages differ from approved composition')
    actual=[];complete=True;state_requirements=[];site,joints=_robot_binding(context)
    original=context.data
    try:
        for stage in stages:
            heartbeat();data=clone_native_data(context.model,original)
            for name,values in stage['joint_values'].items():
                j=int(context.entry.sim.model.joint_name2id(name));adr=int(context.model.jnt_qposadr[j]);size=(7,4,1,1)[int(context.model.jnt_type[j])]
                array=np.asarray(values,dtype=float).reshape(-1);require(len(array)==size and np.isfinite(array).all(),'invalid shared candidate joint values');data.qpos[adr:adr+size]=array
            data.qvel[:]=0;mujoco.mj_forward(context.model,data);context.data=data
            physical=measure_native(context.model,data,[b['body_id'] for b in context.bindings.values()])
            good=all(c['status']=='pass' for c in judge_native(physical,dict(context.profile['physics'],profile_ref=context.profile['id'])))
            witnesses=[]
            for cid in stage['condition_ids']:
                condition=conditions[cid];inputs=context.profile['native_measurement_plan'][cid]
                if condition['predicate']=='joint_in_state':
                    p=condition_profile(context.profiles,condition);name=inputs['joint'];j=int(context.entry.sim.model.joint_name2id(name));value=float(data.qpos[context.model.jnt_qposadr[j]])
                    good=good and p['target_interval'][0]<=value<=p['target_interval'][1]
                    state_requirements.append(dict(stage=stage['stage_id'],joint=name,interval=p['target_interval']))
                if inputs.get('poses'):
                    from task_generator.native_candidates import measure_pose_groups
                    def measure(pose):
                        heartbeat();target,rotation=_pose(context,pose)
                        witness=find_pose_witness(context.model,data,site,joints,target,parameters=context.profile['kinematics'],seed=context.seed,target_rotation=rotation)
                        path=check_local_sweep(context.model,data,site,joints,witness['qpos'],parameters=context.profile['kinematics'],seed=context.seed,heartbeat=heartbeat) if witness['status']=='pass' else dict(status='unknown',reason='necessary_pose_search_miss',samples_checked=0)
                        return witness,path
                    groups=measure_pose_groups(inputs['poses'],measure)
                    good=good and all(g['status']=='pass' for g in groups);witnesses.extend(groups)
            from task_generator.native_context import observe_candidate_state
            goal_candidates=observe_candidate_state(context,data)
            good=good and all(goal_candidates['candidate_values'].get(cid) is True for cid in stage['condition_ids'])
            complete=complete and good;actual.append(dict(stage_id=stage['stage_id'],condition_ids=stage['condition_ids'],physics=physical,goal_candidates=goal_candidates,witnesses=witnesses,qpos=data.qpos.tolist()))
    finally:context.data=original
    return dict(condition_ids=list(conditions),edges=goal.get('order_edges',[]),terminal_boxes=[],state_requirements=state_requirements,
                geometry_complete=bool(complete),stage_measurements=actual,scope='shared_candidate_native_scene_and_post_stage_local_space')

def short_probe(context,probe,*,kind,heartbeat,preserve_initial=False):
    """A bounded independent native local dynamics probe, never a full task."""
    import mujoco
    import numpy as np
    from task_generator.physics import measure_native,judge_native,judge_stability_samples
    from task_generator.kinematics import clone_native_data
    model=context.model
    if preserve_initial:
        from task_generator.native_control import controller_probe
        require(not probe.get('joint_values') and not probe.get('controls'),'initial hold cannot replace state or inject controls')
        body_ids=[context.bindings[entity]['body_id'] for entity in context.profile.get('static_entities',context.bindings)]
        start_time=float(context.data.time)
        initial={str(b):context.data.xpos[b].copy() for b in body_ids};quaternions={str(b):context.data.xquat[b].copy() for b in body_ids}
        actual=controller_probe(context,joint_values={},action=[0.]*context.entry.action_dim,duration_s=probe['duration_s'],max_duration_s=context.profile['max_local_probe_duration_s'],heartbeat=heartbeat)
        stable=True;samples=[]
        for row in actual['rows']:
            stable=stable and all(c['status']=='pass' for c in judge_native(row['physics'],dict(context.profile['physics'],profile_ref=context.profile['id'])))
            for b in initial:
                velocity=np.asarray(row['velocities'][b]);dot=abs(float(np.asarray(row['quaternions'][b])@quaternions[b]))
                samples.append(dict(elapsed_s=row['time_s']-start_time,displacement_m=float(np.linalg.norm(np.asarray(row['positions'][b])-initial[b])),rotation_rad=2*math.acos(min(1.,max(0.,dot))),linear_speed_m_s=float(np.linalg.norm(velocity[3:])),angular_speed_rad_s=float(np.linalg.norm(velocity[:3]))))
        stable=stable and (not body_ids or judge_stability_samples(samples,probe))
        return dict(actual,status='pass' if stable else 'unknown',reason='actual_original_zero_action_initial_hold' if stable else 'actual_original_initial_hold_unstable',stability_samples=samples)
    data=clone_native_data(model,context.data)
    duration=probe['duration_s'];limit=context.profile['max_local_probe_duration_s']
    require(0<duration<=limit and math.isfinite(duration),'local probe duration outside frozen calibrated protocol')
    # Candidate qpos is a private local construction, explicitly not an executed
    # trajectory. It must preserve all undeclared coordinates.
    if preserve_initial:require(not probe.get('joint_values') and not probe.get('controls'),'initial hold cannot replace state or inject a candidate control sequence')
    for joint_name,value in probe.get('joint_values',{}).items():
        joint=int(context.entry.sim.model.joint_name2id(joint_name));adr=int(model.jnt_qposadr[joint]);size=7 if model.jnt_type[joint]==0 else 4 if model.jnt_type[joint]==1 else 1
        array=np.asarray(value,dtype=float).reshape(-1);require(len(array)==size and np.isfinite(array).all(),'invalid local candidate joint value');data.qpos[adr:adr+size]=array
    if not preserve_initial:data.qvel[:]=0
    mujoco.mj_forward(model,data)
    body_ids=[b['body_id'] for b in context.bindings.values()];initial={b:data.xpos[b].copy() for b in body_ids};initial_quat={b:data.xquat[b].copy() for b in body_ids};rows=[];stability=[]
    controls=probe.get('controls',[]);steps=math.ceil(duration/model.opt.timestep)
    require(not controls or len(controls)==steps,'one actual actuator control per local physics step required')
    stable=True
    monitor=None
    if kind=='push_process':
        from task_generator.goals import PushMonitor
        process=probe['process'];monitor=PushMonitor(support_height_m=process['support_height_m'],max_lift_m=process['max_lift_m'])
        subject=context.bindings[process['subject']]['body_id']
        from task_generator.geometry import body_collision_bounds
        pushers={int(context.entry.sim.model.geom_name2id(n)) for n in process['pusher_geoms']}
        pad_groups=[{int(context.entry.sim.model.geom_name2id(n)) for n in group} for group in process['pad_geom_groups']]
        require(len(pad_groups)==2 and all(pad_groups),'source-bound bilateral gripper pad groups required')
    for i in range(steps):
        heartbeat()
        if controls:
            action=np.asarray(controls[i]);require(action.shape==data.ctrl.shape and np.isfinite(action).all(),'invalid local actuator control');data.ctrl[:]=action
        mujoco.mj_step(model,data)
        physics=measure_native(model,data,body_ids);checks=judge_native(physics,dict(context.profile['physics'],profile_ref=context.profile['id']))
        stable=stable and all(c['status']=='pass' for c in checks)
        if monitor is not None:
            bounds=body_collision_bounds(model,data,subject);geoms=set(bounds['geom_ids']);pad_contact=[False,False];contact_push=False
            for index,c in enumerate(data.contact[:data.ncon]):
                pair={int(c.geom1),int(c.geom2)}
                if not pair.intersection(geoms):continue
                for group_index,group in enumerate(pad_groups):
                    if pair.intersection(group):pad_contact[group_index]=True
                if pair.intersection(pushers):
                    force=np.zeros(6);mujoco.mj_contactForce(model,data,index,force)
                    contact_push=contact_push or float(force[0])>process.get('min_push_force_n',0.)
            monitor.observe(bottom_height_m=float(bounds['lower_m'][2]),grasped=all(pad_contact),contact_push=contact_push)
        for body in body_ids:
            dot=abs(float(data.xquat[body]@initial_quat[body]))
            stability.append(dict(elapsed_s=float(data.time-context.data.time),displacement_m=float(np.linalg.norm(data.xpos[body]-initial[body])),rotation_rad=2*math.acos(min(1.,max(0.,dot))),linear_speed_m_s=float(np.linalg.norm(data.cvel[body][3:])),angular_speed_rad_s=float(np.linalg.norm(data.cvel[body][:3]))))
        rows.append(dict(time_s=float(data.time),physics=physics,positions={str(b):data.xpos[b].tolist() for b in body_ids}))
    if kind=='short_stability':
        stable=stable and judge_stability_samples(stability,probe)
        return dict(status='pass' if stable else 'unknown',reason='native_short_stability_witness' if stable else 'candidate_short_probe_unstable',samples_checked=len(rows),rows=rows,stability_samples=stability)
    # Contact-push process needs the same production monitor applied at every
    # physics step; absent source process binding is a global data fault.
    passed=stable and monitor.valid
    return dict(status='pass' if passed else 'unknown',reason='native_physics_step_non_grasp_push_witness' if passed else 'finite_local_push_probe_miss',samples_checked=len(rows),process_valid=monitor.valid,rows=rows)



def validate_fault_request(request):
    fault=request.get('fault')
    if fault is None:return None
    require(request.get('collection_mode')=='calibration','fault injection is calibration-only')
    from task_generator.native_negative import SEED_FAULT_KINDS
    require(fault.get('kind') in SEED_FAULT_KINDS,'unknown common native fault kind')
    return fault


def apply_calibration_fault(context,fault):
    """Explicit in-memory negative control; never edits assets or source files."""
    import mujoco
    kind=fault['kind'];model=context.model;data=context.data
    if kind=='nonfinite_state':data.qpos[0]=float('nan');return
    if kind=='joint_limit':
        name=fault['joint'];joint=int(context.entry.sim.model.joint_name2id(name))
        require(model.jnt_limited[joint] and model.jnt_type[joint] in (2,3),'fault requires actual limited scalar joint')
        data.qpos[model.jnt_qposadr[joint]]=float(model.jnt_range[joint][1])+float(fault['excess']);mujoco.mj_forward(model,data);return
    binding=context.bindings[fault['entity']];body=binding['body_id']
    if kind=='negative_mass':model.body_mass[body]=-abs(float(fault['mass_kg']));return
    if kind=='collision_disabled':
        for geom in binding['geom_ids'].values():model.geom_contype[geom]=0;model.geom_conaffinity[geom]=0
        mujoco.mj_forward(model,data);return
    import numpy as np
    free=[j for j in binding['joint_ids'] if model.jnt_type[j]==0];require(len(free)<=1,'ambiguous source free body')
    if kind=='workspace_exit':
        desired=data.xpos[body].copy();desired[0]=context.profile['physics']['workspace_bounds_m'][1][0]+float(fault['excess_m'])
    else:
        if fault.get('independent_moving_target'):
            source_geoms=list(binding['geom_ids'].values());pairs=[]
            for a in source_geoms:
                for b in range(model.ngeom):
                    target_body=int(model.geom_bodyid[b]);ancestor=target_body
                    while ancestor and ancestor!=body:ancestor=int(model.body_parentid[ancestor])
                    if ancestor==body or int(model.body_weldid[target_body])==0:continue
                    if not ((int(model.geom_contype[a])&int(model.geom_conaffinity[b])) or (int(model.geom_contype[b])&int(model.geom_conaffinity[a]))):continue
                    pairs.append((int(a),b))
            require(pairs,'penetration control needs an independent moving collision target')
            a,target=pairs[0];desired=data.xpos[body]+data.geom_xpos[target]-data.geom_xpos[a]
            if free:
                adr=int(model.jnt_qposadr[free[0]]);data.qpos[adr:adr+3]+=desired-data.xpos[body]
            else:
                require(int(model.body_parentid[body])==0,'static source root fault requires actual world attachment');model.body_pos[body]+=desired-data.xpos[body]
            mujoco.mj_forward(model,data);return
        if fault.get('target_geom'):
            target=int(context.entry.sim.model.geom_name2id(fault['target_geom']));point=data.geom_xpos[target]
        else:point=data.xpos[context.bindings[fault['target_entity']]['body_id']]
        from task_generator.geometry import body_collision_bounds
        bounds=body_collision_bounds(model,data,body);center=(np.asarray(bounds['lower_m'])+np.asarray(bounds['upper_m']))/2
        desired=data.xpos[body]+point-center
    if free:
        adr=int(model.jnt_qposadr[free[0]]);data.qpos[adr:adr+3]+=desired-data.xpos[body]
    else:
        require(int(model.body_parentid[body])==0,'static source root fault requires actual world attachment');model.body_pos[body]+=desired-data.xpos[body]
    mujoco.mj_forward(model,data)


def collect_fault_report(context,request,output,save,evidence,heartbeat=lambda:None):
    import numpy as np
    from task_generator.physics import measure_native,judge_native
    from task_generator.verifier import combine_checks
    fault=validate_fault_request(request);profile=context.profile
    if fault['kind'] in ('negative_mass','nonfinite_state','joint_limit','collision_disabled','workspace_exit','deep_penetration'):
        apply_calibration_fault(context,fault)
        measurement=measure_native(context.model,context.data,[b['body_id'] for b in context.bindings.values()])
        checks=judge_native(measurement,dict(profile['physics'],profile_ref=profile['id']))
    else:
        from task_generator.native_negative import measure_seed_negative
        checks,measurement=measure_seed_negative(context,fault,heartbeat,save)
    path=output/'injected-native-state.npz'
    np.savez_compressed(path,qpos=context.data.qpos,qvel=context.data.qvel,body_mass=context.model.body_mass,geom_contype=context.model.geom_contype,geom_conaffinity=context.model.geom_conaffinity,body_pos=context.model.body_pos,jnt_axis=context.model.jnt_axis,geom_pos=context.model.geom_pos,geom_size=context.model.geom_size,body_parentid=context.model.body_parentid,geom_aabb=context.model.geom_aabb,geom_rbound=context.model.geom_rbound)
    raw=file_ref(path);evidence[_eid(raw)]=raw
    injected=dict(schema_version='native_injected_fault_v1',fault=fault,raw_native_state=raw,measurement=measurement,
                   build_manifest=request['build_manifest'],seed=request['seed'],scope='calibration_only_in_memory_negative_control')
    if profile.get('oracle_protocol')=='necessary_local_v2':
        injected.update(schema_version='native_injected_fault_v2',oracle_protocol='necessary_local_v2',full_solution_validated=False,
            profile_sha256=read_ref(request['policy'],request['artifact_root'])['profile']['sha256'],config_hash=context.build['config']['sha256'])
    eid,_=save(injected)
    for c in checks:c['evidence_refs']=[*c.get('evidence_refs',[]),eid]
    report=combine_checks(request['task_id'],context.build['config']['sha256'],request['seed'],profile['id'],profile['required_checks']['seed_checks'],checks)
    _,report_ref=save(report);return dict(report=report_ref,evidence_registry=evidence,fault=fault)

def deferred_oracle_checks(plan,initial_checks,profile_ref):
    """A rejected initial seed needs resampling, not an expensive target search.

    Keep every Oracle required and explicitly unmeasured. This does not waive
    any positive evidence requirement or affect calibration negative controls.
    """
    blocked=[row for row in initial_checks if row['required'] and row['status']!='pass']
    if not blocked:return None
    refs=sorted({ref for row in blocked for ref in row.get('evidence_refs',[])})
    reason='not_executed_initial_prerequisite_not_passed:'+','.join(sorted(row['check_id'] for row in blocked))
    return [dict(check_id='oracle.'+kind,status='unknown',required=True,profile_ref=profile_ref,
                 measurements=[],evidence_refs=refs,reason=reason) for kind in sorted({spec.kind for spec in plan})]


def collect_seed(request,output,heartbeat):
    from task_generator.native_context import open_native_context
    from task_generator.calibration import profile_scope_match,bind_contact_allowances
    from task_generator.oracle_registry import create_registry
    from task_generator.oracle_checks import run_checks,aggregate_condition_checks
    from task_generator.physics import judge_native,PHYSICS_CHECKS
    from task_generator.verifier import combine_checks
    root=Path(request['artifact_root']);policy=read_ref(request['policy'],root);profile=read_ref(policy['profile'],root);build=read_ref(request['build_manifest'],root)
    tool=load_registration_tool(policy,read_ref(request['runtime_lock'],root))
    evidence={}
    def save(value):
        ref=seal(output/'evidence',value);eid=_eid(ref);evidence[eid]=ref;return eid,ref
    with open_native_context(request['build_manifest'],request['runtime_lock'],request['seed'],policy['profile'],artifact_root=root) as context:
        match=profile_scope_match(profile,scope_facts(context))
        if not match.applicable:return dict(status='awaiting_calibration' if request.get('collection_mode')=='calibration' else 'awaiting_verification',reason=match.reason)
        registry=next(r for r in build['native_files'] if r['path'].endswith('/registry-native.json'));suite=read_ref(registry)['suites'][0]['name']
        # capture_snapshot resets via the original adapter; collect all evidence
        # after this exact same seeded entry, before any independent probe.
        snapshot=tool.capture_snapshot(context.adapter,suite+':0',request['seed'])
        context.entry=context.adapter.native_env.env
        context.model=context.entry.sim.model._model;context.data=context.entry.sim.data._data
        from task_generator.native_context import bind_entities,bind_semantic_parts,valid_rgb_frames,initial_goal_false
        context.bindings=bind_entities(context.entry,build['binding_map'])
        context.semantic_parts=bind_semantic_parts(context.entry,context.entry._tg['assets'])
        import numpy as np
        images={k:v for k,v in context.adapter._raw_observation.items() if k.endswith('_image')}
        context.observations['rgb_valid']=valid_rgb_frames(images)
        rgb_path=output/'reset-rgb.npz';np.savez_compressed(rgb_path,**images);rgb_ref=file_ref(rgb_path);evidence[_eid(rgb_ref)]=rgb_ref
        if validate_fault_request(request) is not None:return collect_fault_report(context,request,output,save,evidence,heartbeat)
        initial=context.snapshot();relations=context.entry.observe_generated_initial_relations()
        eid,entry_ref=save(snapshot);raw_id,_=save(dict(provenance=context.provenance,initial=initial,initial_relations=relations,rgb_valid=context.observations['rgb_valid']))
        physics=dict(context.profile['physics'],profile_ref=profile['id'])
        names={context.entry.sim.model.geom_id2name(g):g for g in range(context.model.ngeom)}
        physics['allowed_contact_depth_m']=dict(context.profile['physics'].get('allowed_contact_depth_m',bind_contact_allowances(profile,names)))
        context.profile=dict(context.profile,physics=physics,kinematics=dict(context.profile['kinematics'],allowed_contact_depth_m=physics['allowed_contact_depth_m']))
        checks=judge_native(initial['physics'],physics)
        for c in checks:c['evidence_refs']=[raw_id]
        def check(cid,ok,reason):return dict(check_id=cid,status='pass' if ok else 'fail',required=True,profile_ref=profile['id'],measurements=[],evidence_refs=[raw_id],reason=reason)
        checks.append(check('reset_rgb',context.observations['rgb_valid'],'actual_original_entry_rgb'));checks[-1]['evidence_refs'].append(_eid(rgb_ref))
        checks.append(check('goal_false_at_reset',initial_goal_false(context,initial['goal']),'actual_initial_goal_query'))
        checks.append(check('initial_conditions',all(r['satisfied'] for r in relations),'actual_initial_relations'))
        initial_hold=short_probe(context,profile['initial_hold_probe'],kind='short_stability',heartbeat=heartbeat,preserve_initial=True)
        hold_id,_=save(dict(provenance=context.provenance,initial_hold=initial_hold))
        checks.append(dict(check_id='initial_hold_stability',status=initial_hold['status'],required=True,profile_ref=profile['id'],measurements=[],evidence_refs=[hold_id],reason=initial_hold['reason']))
        plan=create_registry().plan(context)
        required=[*PHYSICS_CHECKS,'reset_rgb','goal_false_at_reset','initial_conditions','initial_hold_stability',*['oracle.'+spec.kind for spec in plan]]
        require(set(required)<=set(profile['required_checks']['seed_checks']),'profile omits actual necessary checks')
        deferred=deferred_oracle_checks(plan,checks,profile['id'])
        if deferred is not None:
            report=combine_checks(request['task_id'],build['config']['sha256'],request['seed'],profile['id'],profile['required_checks']['seed_checks'],checks+deferred)
            _,report_ref=save(report)
            return dict(report=report_ref,evidence_registry=evidence,entry_snapshot=entry_ref)
        measurements=collect_oracles(context,plan,heartbeat)
        for cid,value in measurements.items():
            mid,_=save(dict(check_id=cid,config_hash=build['config']['sha256'],seed=request['seed'],measurement=value,provenance=context.provenance));context.evidence[cid]=[mid]
        context.measurements=measurements
        individual=run_checks(context,plan,heartbeat)
        grouped,coverage=aggregate_condition_checks(context,plan,individual,config_hash=build['config']['sha256'],seed=request['seed'])
        coverage_id,_=save(coverage)
        for c in grouped:c['evidence_refs'].append(coverage_id)
        checks+=grouped
        report=combine_checks(request['task_id'],build['config']['sha256'],request['seed'],profile['id'],profile['required_checks']['seed_checks'],checks)
        _,report_ref=save(report)
    return dict(report=report_ref,evidence_registry=evidence,entry_snapshot=entry_ref)



def validate_goal_control_plan(config,controls):
    ids={c['id'] for c in config['definition']['goal']['conditions']};counts={cid:[0,0] for cid in ids}
    cases=controls.get('cases',[])
    require(cases,'source-backed checker control cases required')
    for case in cases:
        require(case.get('condition_id') in ids and type(case.get('expected')) is bool and case.get('frames') and case.get('source_refs'),'complete native checker control case required')
        counts[case['condition_id']][0 if case['expected'] else 1]+=1
    require(all(pos>=1 and neg>=3 for pos,neg in counts.values()),'each goal needs a positive and three negative native controls')
    return True


def prepare_inputs(request,output,heartbeat):
    from task_generator.native_context import open_native_context
    from task_generator.native_candidates import measure_gripper_geometry
    from task_generator.oracle_registry import create_registry
    from task_generator.physics import PHYSICS_CHECKS
    from task_generator.native_verifier import GLOBAL_CHECKS
    root=Path(request['artifact_root']);protocol=read_ref(request['protocol'],root);config=read_ref(request['config'],root)
    require(protocol.get('schema_version')=='native_verifier_protocol_v1','explicit common native protocol required')
    for key in ('runtime_options','physics','kinematics','initial_hold_probe','max_local_probe_duration_s','max_checker_control_steps','automatic_search','preflight_seed'):
        require(key in protocol,'common native protocol missing '+key)
    require(protocol['runtime_options'].get('init_mode')=='seeded','original seeded entry required')
    seed=protocol['preflight_seed'];require(type(seed) is int and seed>=0,'explicit preparatory seed required')
    bootstrap=seal(output/'inputs',dict(id=config['verification_profile'],artifact_root=str(root),runtime_options=protocol['runtime_options']))
    with open_native_context(request['build_manifest'],request['runtime_lock'],seed,bootstrap,artifact_root=root) as context:
        heartbeat();facts=scope_facts(context);plan=create_registry().plan(context);morphology=measure_gripper_geometry(context)
        from task_generator.native_protocol import derive_workspace_bounds,derive_named_pair_caps
        physics=dict(protocol['physics']);workspace_preview=derive_workspace_bounds(context);physics['pair_cap_policy']='actual_source_geometry_v1'
        if physics.get('workspace_policy')=='source_scene_and_conservative_robot_reach':physics.pop('workspace_bounds_m',None)
        static_entities=[entity for entity,binding in context.bindings.items() if any(context.model.jnt_type[j]==0 for j in binding['joint_ids'])]
        profile=dict(id=config['verification_profile'],enabled=True,oracle_protocol='necessary_local_v2',
            artifact_root=str(root),runtime_options=protocol['runtime_options'],physics=physics,kinematics=protocol['kinematics'],static_entity_policy='source_free_bodies',
            initial_hold_probe=protocol['initial_hold_probe'],max_local_probe_duration_s=protocol['max_local_probe_duration_s'],max_checker_control_steps=protocol['max_checker_control_steps'],
            named_contact_allowances=protocol.get('named_contact_allowances',[]),
            robot_binding=dict(site_name=morphology['site_name'],joint_names=list(context.entry.robots[0].robot_model.joints)),
            calibration_scope=dict(asset_hashes=facts['asset_hashes'],controller_hash=facts['controller_hash'],scale_intervals={key:[min(values),max(values)] for key,values in facts['scales'].items()}),
            native_measurement_plan=dict(schema_version='automatic_native_v2',generator='source_functional_v1',search=protocol['automatic_search']),
            required_checks=dict(global_checks=list(GLOBAL_CHECKS),seed_checks=[*PHYSICS_CHECKS,'reset_rgb','goal_false_at_reset','initial_conditions','initial_hold_stability',*sorted({'oracle.'+s.kind for s in plan})]))
        negatives=None
        if request.get('collection_mode')=='calibration':
            from task_generator.native_negative import seed_negative_control_plan
            negatives=seed_negative_control_plan(context,profile)
            from task_generator.native_global import global_negative_controls
            negatives['controls'].extend(global_negative_controls(config))
            negatives['missing_checks']=sorted(set(profile['required_checks']['global_checks']+profile['required_checks']['seed_checks'])-{'native_model_fidelity'}-{row['check_id'] for row in negatives['controls']})
        evidence=seal(output/'evidence',dict(schema_version='native_input_derivation_v1',build_manifest=request['build_manifest'],protocol=request['protocol'],source_scope=facts,workspace_preview=workspace_preview,gripper_geometry=morphology,required_condition_checks=[dict(check_id=s.check_id,kind=s.kind,condition_id=s.condition_id) for s in plan],provenance=context.provenance,qualified=False))
    profile_ref=seal(output/'inputs',profile)
    controls=seal(output/'inputs',dict(schema_version='automatic_goal_controls_v1',generator='source_functional_v1',config_hash=request['config']['sha256'],profile=profile_ref,protocol=request['protocol'],source_derivation=evidence))
    return dict(status='input_definitions_prepared',profile=profile_ref,goal_controls=controls,preflight_seed=seed,source_derivation=evidence,
                calibration_required=(request.get('collection_mode')=='calibration'),verification_required=True,negative_control_plan=negatives,scope='actual_native_input_definition_not_calibration_or_implementation_readiness')


def collect_global(request,output,heartbeat):
    """Measure the same source bindings, fixtures and reopens for all modes."""
    from task_generator.native_context import open_native_context
    from task_generator.verifier import combine_checks
    from task_generator.native_comparison import bind_native_comparison
    from task_generator.native_verifier import GLOBAL_CHECKS
    from task_generator.native_global import validate_global_fault,measure_config_bindings,measure_reopen,replay_goal_frames,displaced_positive_frames,process_control_coverage
    root=Path(request['artifact_root']);policy=read_ref(request['policy'],root);profile=read_ref(policy['profile'],root);build=read_ref(request['build_manifest'],root);config=read_ref(build['config'],root)
    fault=validate_global_fault(request);controls=read_ref(policy['goal_controls'],root);controls_ref=policy['goal_controls']
    seed=policy['preflight_seed'];require(type(seed) is int and seed>=0,'explicit native global control seed required')
    if controls.get('schema_version')=='automatic_goal_controls_v1':
        require(controls['profile']==policy['profile'],'automatic controls/profile changed')
        from task_generator.native_auto import generate_goal_controls
        from task_generator.oracle_registry import create_registry
        with open_native_context(request['build_manifest'],request['runtime_lock'],seed,policy['profile'],artifact_root=root) as context:
            controls=generate_goal_controls(context,create_registry().plan(context),heartbeat)
        controls_ref=seal(output/'generated-inputs',controls)
    if controls.get('generation_status')!='unknown':validate_goal_control_plan(config,controls)
    require(controls.get('config_hash')==build['config']['sha256'],'checker controls belong to another config')
    evidence={};rows=[]
    def save(value):
        ref=seal(output/'evidence',value);eid=_eid(ref);evidence[eid]=ref;return eid,ref
    with open_native_context(request['build_manifest'],request['runtime_lock'],seed,policy['profile'],artifact_root=root) as context:
        if fault and fault['kind']=='source_binding_missing':
            assets=context.entry._tg['assets'];require(any(a['entity']==fault['entity'] for a in assets),'global source fault entity missing before injection')
            context.entry._tg['assets']=[a for a in assets if a['entity']!=fault['entity']]
        binding=measure_config_bindings(context,build)
        binding_id,_=save(dict(schema_version='native_global_bindings_v1',build_manifest=request['build_manifest'],config=build['config'],measurement=binding,provenance=context.provenance,fault=fault if fault and fault['kind']=='source_binding_missing' else None))
    for case in controls['cases']:
        heartbeat()
        for ref in case['source_refs']:read_ref(ref,json_value=False)
        with open_native_context(request['build_manifest'],request['runtime_lock'],seed,policy['profile'],artifact_root=root) as context:
            from task_generator.calibration import profile_scope_match
            match=profile_scope_match(profile,scope_facts(context))
            if not match.applicable:return dict(status='awaiting_calibration' if request.get('collection_mode')=='calibration' else 'awaiting_verification',reason=match.reason)
            frames=case['frames'];injected=None
            if fault and fault['kind']=='positive_goal_displaced' and case['condition_id']==fault['condition_id'] and case['expected']:
                condition=next(c for c in config['definition']['goal']['conditions'] if c['id']==case['condition_id'])
                frames=displaced_positive_frames(context,condition,frames);injected=fault
            observed=replay_goal_frames(context,frames,heartbeat,stop_condition_id=case['condition_id'] if case['expected'] else None);actual=observed['goal']['condition_values'][case['condition_id']]
            rows.append(dict(condition_id=case['condition_id'],expected=case['expected'],actual=actual,passed=bool(actual==case['expected'] and (not case['expected'] or observed['physical'])),observations=observed['observations'],applied_actions=observed['applied_actions'],input_frames=frames,source_frames=case['frames'],fault=injected,provenance=context.provenance))
    process_rows=[]
    for case in controls.get('process_cases',[]):
        heartbeat()
        for ref in case['source_refs']:read_ref(ref,json_value=False)
        with open_native_context(request['build_manifest'],request['runtime_lock'],seed,policy['profile'],artifact_root=root) as context:
            condition=next(c for c in config['definition']['goal']['conditions'] if c['id']==case['condition_id'])
            require(condition_profile(context.profiles,condition).get('process_profile')==case['process_ref'],'process control source binding mismatch')
            observed=replay_goal_frames(context,case['frames'],heartbeat)
            measured=observed['processes'].get(case['process_ref'])
            condition_rows=[] if measured is None else [row for row in measured['conditions'] if row['condition_id']==case['condition_id']]
            actual=condition_rows[0]['valid'] if len(condition_rows)==1 else None
            process_rows.append(dict(process_ref=case['process_ref'],condition_id=case['condition_id'],expected=case['expected'],actual=actual,passed=bool(actual is not None and actual==case['expected'] and (not case['expected'] or observed['physical'])),measurement=measured,observations=observed['observations'],applied_actions=observed['applied_actions'],input_frames=case['frames'],provenance=context.provenance))
    process_coverage=process_control_coverage(config,process_rows)
    control_id,_=save(dict(schema_version='native_goal_controls_v1',config_hash=build['config']['sha256'],cases=rows,process_cases=process_rows,process_coverage=process_coverage,source_plan=controls_ref,generation_status=controls.get('generation_status','supplied')))
    lock=read_ref(request['runtime_lock']);tool=load_registration_tool(policy,lock)
    registry=next(r for r in build['native_files'] if r['path'].endswith('/registry-native.json'));suite=read_ref(registry)['suites'][0]['name'];snapshots=[]
    seeds=[seed,seed]
    if fault and fault['kind']=='reopen_seed_changed':
        other=fault.get('seed');require(type(other) is int and other>=0 and other!=seed,'explicit different native reopen seed required');seeds[1]=other
    for actual_seed in seeds:
        with open_native_context(request['build_manifest'],request['runtime_lock'],actual_seed,policy['profile'],artifact_root=root) as context:
            snapshots.append(tool.capture_snapshot(context.adapter,suite+':0',actual_seed))
    reopening=measure_reopen(*snapshots,tool.verify_reopen)
    reopen_id,_=save(dict(schema_version='native_global_reopen_v1',samples=snapshots,measurement=reopening,registry=registry,fault=fault if fault and fault['kind']=='reopen_seed_changed' else None))
    fidelity=bind_native_comparison(request['build_manifest'],root);evidence[_eid(fidelity)]=fidelity
    xmls=[r for r in build['native_files'] if r['path'].endswith('.xml')]
    for ref in xmls:evidence[_eid(ref)]=ref
    control_status='unknown' if controls.get('generation_status')=='unknown' else 'pass' if rows and all(row['passed'] for row in rows) else 'fail'
    if process_coverage['status']!='pass' and control_status=='pass':control_status=process_coverage['status']
    measured=[('config_bindings',binding['status'],[binding_id]),('native_model_fidelity',read_ref(fidelity,root)['status'],[_eid(fidelity),*[_eid(r) for r in xmls]]),('goal_checker_controls',control_status,[control_id]),('runtime_reopen',reopening['status'],[reopen_id])]
    checks=[dict(check_id=cid,status=status,required=True,profile_ref=profile['id'],measurements=[],evidence_refs=refs,reason='actual_common_native_global_control') for cid,status,refs in measured]
    require(set(GLOBAL_CHECKS)<=set(profile['required_checks']['global_checks']),'profile omits global controls')
    report=combine_checks(request['task_id'],build['config']['sha256'],None,profile['id'],profile['required_checks']['global_checks'],checks)
    _,ref=save(report);return dict(report=ref,evidence_registry=evidence,fault=fault)


class CapturedRegistrationRuntime:
    """Original register API consumes already measured snapshots; no new run."""
    def __init__(self,provenance,snapshots,task_ref):
        self.source=provenance;self.snapshots=snapshots;self.task_ref=task_ref;self.calls={}
    def provenance(self):return self.source
    def collect(self,task_ref,seed):
        require(task_ref==self.task_ref,'capture requested for another registered task')
        count=self.calls.get(seed,0);require(count<2,'capture replay exhausted')
        role='initial' if count==0 else 'reopen';require((seed,role) in self.snapshots,'exact independently measured capture missing')
        self.calls[seed]=count+1;return self.snapshots[(seed,role)]


def registration_runtime(request,lock,tool,options):
    """Configure the original runtime with the verified adapter's options."""
    import copy
    import inspect
    from task_generator.native_device import request_execution_device
    device=request_execution_device(request,lock)
    runtime=tool.LiberoRuntime(lock['runtime_root'],int(device['gpu']),max_steps=options['horizon'],camera_width=options['camera_width'],camera_height=options['camera_height'])
    # The original CLI supplies defaults, whereas a generated profile locks the
    # complete adapter entry. Bind to the actual adapter API before configuring
    # this instance; collect() and provenance() then share the same full options.
    # No original source, default, method, or module global is rewritten.
    inspect.signature(runtime.adapter_class).bind(**options)
    runtime.options=copy.deepcopy(options)
    # The byte-identical original tool sets EGL to its GPU argument. Restore the
    # explicit allocation before any scene opens (only in this isolated child).
    os.environ['MUJOCO_EGL_DEVICE_ID']=device['egl_device_id']
    return runtime


def capture_entry(request,output,heartbeat):
    from task_generator.native_context import open_native_context
    policy=read_ref(request['policy']);lock=read_ref(request['runtime_lock']);profile=read_ref(policy['profile']);build=read_ref(request['build_manifest'])
    require(request['capture_role'] in ('initial','reopen'),'explicit independent capture role required')
    tool=load_registration_tool(policy,lock);options=profile['runtime_options']
    runtime=registration_runtime(request,lock,tool,options)
    require(runtime.options==options,'original capture options differ from verification')
    registry=next(r for r in build['native_files'] if r['path'].endswith('/registry-native.json'));suite=read_ref(registry)['suites'][0]['name']
    heartbeat()
    with open_native_context(request['build_manifest'],request['runtime_lock'],request['seed'],policy['profile'],artifact_root=request['artifact_root']) as context:
        snapshot=tool.capture_snapshot(context.adapter,suite+':0',request['seed'])
    heartbeat();ref=seal(output/'evidence',snapshot);provenance=seal(output/'evidence',runtime.provenance())
    return dict(entry_snapshot=ref,runtime_provenance=provenance,evidence_registry={_eid(ref):ref,_eid(provenance):provenance},
                collection_scope='one_real_original_adapter_capture_in_its_own_native_child')


def assemble_registration(request,output,heartbeat):
    from task_generator.native_verifier import validate_execution_origins
    policy=read_ref(request['policy']);lock=read_ref(request['runtime_lock']);build=read_ref(request['build_manifest']);tool=load_registration_tool(policy,lock)
    seeds=request['seeds'];require(len(seeds)==len(set(seeds))==15 and seeds==sorted(seeds),'fifteen sorted selected seeds required')
    registry=next(r for r in build['native_files'] if r['path'].endswith('/registry-native.json'));suite=read_ref(registry)['suites'][0]['name'];snapshots={};provenance=None;evidence={}
    require(len(request['captures'])==30,'thirty independent native captures required')
    for ref in request['captures']:
        heartbeat();value=read_ref(ref,request['artifact_root']);source=value['request'];execution=value['execution']
        require(source['operation']=='capture' and source['build_manifest']==request['build_manifest'] and source['runtime_lock']==request['runtime_lock'] and source['policy']==request['policy'],'capture task/build/runtime/policy changed')
        require(execution['runtime_lock']==request['runtime_lock'] and execution['script']==file_ref(__file__) and execution['python']==file_ref(lock['python']),'capture frozen native child identity changed')
        from task_generator.native_device import validate_execution_device_record
        validate_execution_device_record(source,execution,lock)
        validate_execution_origins(execution['origins'],lock)
        key=(source['seed'],source['capture_role']);require(key[0] in seeds and key[1] in ('initial','reopen') and key not in snapshots,'duplicate or foreign registration capture')
        sample=read_ref(value['entry_snapshot']);require(sample['seed']==key[0] and sample['task']==dict(benchmark='libero-pro',suite=suite,task_id=0),'capture actual seed/task mismatch')
        actual_provenance=read_ref(value['runtime_provenance'])
        if provenance is None:provenance=actual_provenance
        require(actual_provenance==provenance,'capture source provenance changed')
        snapshots[key]=sample;evidence.update(value['evidence_registry']);evidence[_eid(ref)]=ref
    require(set(snapshots)=={(seed,role) for seed in seeds for role in ('initial','reopen')},'missing independently reopened capture')
    folder=output/'registration';runtime=CapturedRegistrationRuntime(provenance,snapshots,suite+':0')
    tool.register(runtime,folder,suite,0,seeds,'generated-'+request['task_id'])
    receipt_ref=file_ref(folder/'registration.json');receipt=read_ref(receipt_ref);evidence[_eid(receipt_ref)]=receipt_ref
    # This attachment states explicitly that the original registration algorithm
    # assembled prior native captures; it does not claim new simulator execution.
    assembly=seal(output/'evidence',dict(schema_version='native_registration_assembly_v1',captures=request['captures'],registration=receipt_ref,
        scope='original_register_algorithm_over_verified_prior_native_captures_no_new_scene'))
    evidence[_eid(assembly)]=assembly
    rows=[dict(seed=seed,initial_state=initial,reopen_evidence=reopened) for seed,initial,reopened in zip(seeds,receipt['initial_samples'],receipt['reopened_samples'])]
    return dict(family=file_ref(folder/'family.json'),seed_evidence=rows,evidence_registry=evidence,assembly=assembly)

def register_selected(request,output,heartbeat):
    from runtime_plugins.tg_generated_env import register_suites
    policy=read_ref(request['policy']);build=read_ref(request['build_manifest']);lock=read_ref(request['runtime_lock'])
    registry=next(r for r in build['native_files'] if r['path'].endswith('/registry-native.json'));register_suites(registry['path']);suite=read_ref(registry)['suites'][0]['name']
    tool=load_registration_tool(policy,lock)
    profile=read_ref(policy['profile']);options=profile['runtime_options']
    runtime=registration_runtime(request,lock,tool,options)
    require(runtime.options==options,'original registration options differ from verification entry')
    heartbeat();folder=output/'registration';tool.register(runtime,folder,suite,0,request['seeds'],'generated-'+request['task_id'])
    receipt_ref=file_ref(folder/'registration.json');receipt=read_ref(receipt_ref);heartbeat()
    rows=[dict(seed=seed,initial_state=initial,reopen_evidence=reopened) for seed,initial,reopened in zip(request['seeds'],receipt['initial_samples'],receipt['reopened_samples'])]
    return dict(family=file_ref(folder/'family.json'),seed_evidence=rows,evidence_registry={_eid(receipt_ref):receipt_ref})


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--request',required=True,type=Path);parser.add_argument('--output',required=True,type=Path);args=parser.parse_args()
    request=read_ref(file_ref(args.request));parent_pid=request.pop('parent_pid')
    if sys.platform=='linux':
        import ctypes,signal
        require(ctypes.CDLL(None).prctl(1,signal.SIGTERM)==0,'cannot arm native collector parent-death signal')
    require(os.getppid()==parent_pid,'native collector parent exited')
    require(request['schema_version']=='native_verifier_request_v1','invalid common native request')
    from task_generator.native_worker import verify_runtime
    lock=verify_runtime(request['runtime_lock'],request['artifact_root']);require(file_ref(sys.executable)==file_ref(lock['python']),'actual native interpreter changed')
    from task_generator.native_device import validate_child_device
    device=validate_child_device(request,lock)
    folder=args.output.parent/'measurements';folder.mkdir(mode=0o700)
    if request['operation']=='prepare_inputs':result=prepare_inputs(request,folder,lambda:None)
    elif request['operation']=='global':result=collect_global(request,folder,lambda:None)
    elif request['operation']=='seed':result=collect_seed(request,folder,lambda:None)
    elif request['operation']=='capture':result=capture_entry(request,folder,lambda:None)
    elif request['operation']=='assemble_registration':result=assemble_registration(request,folder,lambda:None)
    elif request['operation']=='register':result=register_selected(request,folder,lambda:None)
    else:raise ValueError('unknown common native operation')
    verify_runtime(request['runtime_lock'],request['artifact_root'])
    sdk=read_ref(lock['sdk_lock']);prefixes=('task_generator','task_proposer','runtime_plugins',*sdk['module_roots'])
    origins={name:file_ref(module.__file__) for name,module in list(sys.modules.items()) if getattr(module,'__file__',None) and any(name==prefix or name.startswith(prefix+'.') for prefix in prefixes)}
    origins['task_generator.native_verifier_child']=file_ref(__file__)
    from task_generator.native_verifier import validate_execution_origins
    validate_execution_origins(origins,lock)
    result.update(request=request,calibration_only=request.get('collection_mode')=='calibration',qualified=False,execution=dict(script=file_ref(__file__),python=file_ref(sys.executable),runtime_lock=request['runtime_lock'],origins=origins))
    if 'execution_device' in request:result['execution']['execution_device']=device
    validate_child_device(request,lock)
    publish(args.output,canonical(result).encode())


if __name__=='__main__':main()
