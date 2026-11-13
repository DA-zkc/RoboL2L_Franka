"""Calibration-only bad native inputs measured by the production checkers."""
from runtime_plugins.tg_generated_env.profile_binding import condition_profile
from task_proposer.contracts import require

SEED_FAULT_KINDS=frozenset(('negative_mass','nonfinite_state','joint_limit','collision_disabled','workspace_exit','deep_penetration','rgb_frame_drop','initial_relation_displaced','initial_hold_velocity','oracle_scene_workspace_exit','oracle_joint_axis_invalid','oracle_path_blocked','oracle_mechanism_blocked','oracle_object_corridor_blocked','initial_fixed_attachment','goal_initialized'))


def translate_source_scene(context, offset):
    import mujoco
    import numpy as np
    model=context.model;data=context.data;roots={b['body_id'] for b in context.bindings.values()}
    for body in sorted(roots):
        parent=int(model.body_parentid[body]);ancestor=parent;covered=False
        while ancestor:
            if ancestor in roots:covered=True;break
            ancestor=int(model.body_parentid[ancestor])
        if covered:continue
        joints=range(int(model.body_jntadr[body]),int(model.body_jntadr[body]+model.body_jntnum[body]))
        free=next((j for j in joints if int(model.jnt_type[j])==0),None)
        if free is not None:
            adr=int(model.jnt_qposadr[free]);data.qpos[adr:adr+3]+=np.asarray(offset)
        else:
            rotation=data.xmat[parent].reshape(3,3);model.body_pos[body]+=rotation.T@np.asarray(offset)
    mujoco.mj_forward(model,data)


def measure_seed_negative(context, fault, heartbeat, save):
    """Return actual checker facts; never assign a desired observation status."""
    import mujoco
    from task_generator.native_context import valid_rgb_frames
    from task_generator.native_verifier_child import short_probe,_joint_measurements,collect_oracles,apply_calibration_fault
    from task_generator.oracle_registry import create_registry
    from task_generator.oracle_checks import run_checks,aggregate_condition_checks,evaluate_geometry
    kind=fault['kind'];raw={};checks=[];pid=context.profile['id']
    def check(cid,status,reason):
        checks.append(dict(check_id=cid,status=status,required=True,profile_ref=pid,measurements=[],evidence_refs=[],reason=reason))
    if kind=='rgb_frame_drop':
        original={k:v for k,v in context.adapter._raw_observation.items() if k.endswith('_image')}
        # Explicit transport failure: remove actual image channels, then call
        # the identical production RGB validator. Original capture is retained.
        dropped={};raw=dict(original_camera_names=sorted(original),observed_camera_names=[],fault_scope='observation_transport_drop')
        check('reset_rgb','pass' if valid_rgb_frames(dropped) else 'fail','actual_rgb_transport_fault_measurement')
    elif kind=='initial_relation_displaced':
        apply_calibration_fault(context,dict(kind='workspace_exit',entity=fault['entity'],excess_m=fault['excess_m']))
        rows=context.entry.observe_generated_initial_relations();raw=dict(initial_relations=rows)
        check('initial_conditions','pass' if all(row['satisfied'] for row in rows) else 'fail','actual_displaced_initial_relation_measurement')
    elif kind=='goal_initialized':
        from task_generator.native_auto import generate_goal_controls,stage_groups
        from task_generator.native_global import replay_goal_frames
        from task_generator.native_context import initial_goal_false
        source=generate_goal_controls(context,create_registry().plan(context),heartbeat)
        if source.get('generation_status')=='unknown':
            raw=dict(source_controls=source);check('goal_false_at_reset','unknown','source_positive_goal_fixture_search_miss')
        else:
            positive={case['condition_id']:case for case in source['cases'] if case['expected']}
            order=[condition['id'] for _,conditions in stage_groups(context.config) for condition in conditions]
            replays=[replay_goal_frames(context,positive[cid]['frames'],heartbeat) for cid in order]
            goal=context.entry._tg_bridge.query();raw=dict(source_controls=source,replays=replays,goal=goal)
            check('goal_false_at_reset','pass' if initial_goal_false(context,goal) else 'fail','actual_source_positive_fixture_at_entry')
    elif kind=='initial_fixed_attachment':
        body=context.bindings[fault['entity']]['body_id'];model=context.model
        parents=[]
        for candidate in range(1,model.nbody):
            current=candidate
            while current and current!=body:current=int(model.body_parentid[current])
            if current!=body:parents.append(candidate)
        require(parents,'fixed attachment control needs an actual independent parent body')
        before=int(model.body_parentid[body]);model.body_parentid[body]=parents[0]
        rows=context.entry.observe_generated_initial_relations();raw=dict(initial_relations=rows,body_id=body,original_parent=before,injected_parent=parents[0],scope='calibration_only_bad_native_attachment_input_no_dynamics')
        check('initial_conditions','pass' if all(row['satisfied'] for row in rows) else 'fail','actual_invalid_native_attachment_measurement')
    elif kind=='initial_hold_velocity':
        joint=int(context.entry.sim.model.joint_name2id(fault['joint']));context.data.qvel[int(context.model.jnt_dofadr[joint])]=float(fault['velocity'])
        mujoco.mj_forward(context.model,context.data)
        raw=short_probe(context,context.profile['initial_hold_probe'],kind='short_stability',heartbeat=heartbeat,preserve_initial=True)
        check('initial_hold_stability',raw['status'],raw['reason'])
    elif kind=='oracle_joint_axis_invalid':
        condition=next(c for c in context.config['definition']['goal']['conditions'] if c['id']==fault['condition_id'])
        profile=condition_profile(context.profiles,condition);joint=int(context.entry.sim.model.joint_name2id(profile['joint_ref']));context.model.jnt_axis[joint]=[0.,0.,0.]
        raw=_joint_measurements(context,condition,dict(joint=profile['joint_ref']));actual=evaluate_geometry('joint',raw)
        check('oracle.joint',actual['status'],actual['reason'])
    elif kind in ('oracle_path_blocked','oracle_mechanism_blocked','oracle_object_corridor_blocked'):
        import numpy as np
        from task_generator.kinematics import check_local_sweep
        model=context.model;data=context.data;g=int(context.entry.sim.model.geom_name2id(fault['obstacle_geom']))
        require(int(model.geom_type[g])==6,'source calibration blocker must be an actual box collider')
        local_v2=context.profile.get('oracle_protocol')=='necessary_local_v2';baseline=None;positive_interval=None
        def interval_for(target,kind):return dict(kind=kind,source_qpos=data.qpos.tolist(),target=target.tolist(),parameters=context.profile['kinematics'])
        if local_v2:
            if kind=='oracle_object_corridor_blocked':
                from task_generator.kinematics import check_free_body_sweep
                binding=context.bindings[fault['entity']];free=[int(j) for j in binding['joint_ids'] if int(model.jnt_type[j])==0]
                require(len(free)==1,'object corridor negative requires one actual free body')
                base_joint=free[0];address=int(model.jnt_qposadr[base_joint]);base_goal=data.qpos[address:address+7].copy();base_goal[0]+=.01
                baseline=check_free_body_sweep(model,data,base_joint,base_goal,parameters=context.profile['kinematics']);check_id='oracle.object_sweep'
                positive_interval=interval_for(base_goal,'free_body_local_sweep')
            elif kind=='oracle_mechanism_blocked':
                from task_generator.kinematics import check_joint_sweep
                condition=next(c for c in context.config['definition']['goal']['conditions'] if c['id']==fault['condition_id']);p=condition_profile(context.profiles,condition)
                base_joint=int(context.entry.sim.model.joint_name2id(p['joint_ref']));base_goal=np.asarray(p['target_interval'])
                baseline=check_joint_sweep(model,data,base_joint,p['target_interval'],parameters=context.profile['kinematics']);check_id='oracle.mechanism_sweep'
                positive_interval=interval_for(base_goal,'mechanism_local_sweep')
            else:
                binding=context.profile['robot_binding'];base_site=int(context.entry.sim.model.site_name2id(binding['site_name']));base_joints=[int(context.entry.sim.model.joint_name2id(name)) for name in binding['joint_names']]
                base_goal=data.qpos.copy()
                for joint in base_joints:
                    address=int(model.jnt_qposadr[joint]);lo,hi=model.jnt_range[joint];base_goal[address]=min(float(hi),max(float(lo),float(base_goal[address])+.01))
                heartbeat();baseline=check_local_sweep(model,data,base_site,base_joints,base_goal,parameters=context.profile['kinematics']);check_id='oracle.local_path'
                positive_interval=interval_for(base_goal,'robot_local_sweep')
            if baseline['status']!='pass':
                raw=dict(status='unknown',reason='negative_control_base_not_pass',samples_checked=0,baseline=baseline,fault_injected=False,positive_interval=positive_interval,negative_interval=None)
                check(check_id,'unknown','negative_control_base_not_pass');return checks,raw
        def paired(measured,target):
            if not local_v2:return measured
            return dict(measured,baseline=baseline,fault_injected=True,positive_interval=positive_interval,negative_interval=interval_for(target,positive_interval['kind']))
        bounds=np.asarray(context.profile['physics']['workspace_bounds_m']);center=bounds.mean(axis=0);half=(bounds[1]-bounds[0])/2
        parent=int(model.geom_bodyid[g]);rotation=data.xmat[parent].reshape(3,3)
        model.geom_pos[g]=rotation.T@(center-data.xpos[parent]);model.geom_size[g]=half
        model.geom_aabb[g,:3]=0;model.geom_aabb[g,3:]=half;model.geom_rbound[g]=float(np.linalg.norm(half))
        mujoco.mj_forward(model,data)
        if kind=='oracle_object_corridor_blocked':
            from task_generator.kinematics import check_free_body_sweep
            binding=context.bindings[fault['entity']];joints=[int(j) for j in binding['joint_ids'] if int(model.jnt_type[j])==0]
            require(len(joints)==1,'object corridor negative requires one actual free body')
            joint=joints[0];adr=int(model.jnt_qposadr[joint]);target=data.qpos[adr:adr+7].copy();target[0]+=.01
            raw=paired(check_free_body_sweep(model,data,joint,target,parameters=context.profile['kinematics']),target)
            check('oracle.object_sweep',raw['status'],raw['reason'])
            return checks,raw
        binding=context.profile['robot_binding'];site=int(context.entry.sim.model.site_name2id(binding['site_name']));joints=[int(context.entry.sim.model.joint_name2id(name)) for name in binding['joint_names']]
        goal=data.qpos.copy()
        for joint in joints:
            adr=int(model.jnt_qposadr[joint]);lo,hi=model.jnt_range[joint];goal[adr]=min(float(hi),max(float(lo),float(goal[adr])+.01))
        if kind=='oracle_mechanism_blocked':
            from task_generator.kinematics import check_joint_sweep
            condition=next(c for c in context.config['definition']['goal']['conditions'] if c['id']==fault['condition_id']);p=condition_profile(context.profiles,condition)
            joint=int(context.entry.sim.model.joint_name2id(p['joint_ref']));raw=paired(check_joint_sweep(model,data,joint,p['target_interval'],parameters=context.profile['kinematics']),np.asarray(p['target_interval']));cid='oracle.mechanism_sweep'
        else:
            from task_generator.path_search import find_local_path
            if context.profile.get('oracle_protocol')=='necessary_local_v2':
                heartbeat();raw=paired(check_local_sweep(model,data,site,joints,goal,parameters=context.profile['kinematics']),goal)
            else:raw=find_local_path(model,data,site,joints,goal,parameters=context.profile['kinematics'],seed=context.seed,heartbeat=heartbeat)
            cid='oracle.local_path'
        check(cid,raw['status'],raw['reason'])
    elif kind=='oracle_scene_workspace_exit':
        bounds=context.profile['physics']['workspace_bounds_m'];offset=[2*(bounds[1][0]-bounds[0][0])+1.,0.,0.]
        translate_source_scene(context,offset)
        plan=create_registry().plan(context);measurements=collect_oracles(context,plan,heartbeat)
        for check_id,value in measurements.items():
            eid,_=save(dict(check_id=check_id,measurement=value,fault=fault,seed=context.seed,config=context.build['config']))
            context.evidence[check_id]=[eid]
        context.measurements=measurements
        individual=run_checks(context,plan,heartbeat)
        checks,coverage=aggregate_condition_checks(context,plan,individual,config_hash=context.build['config']['sha256'],seed=context.seed)
        raw=dict(offset_m=offset,measurements=measurements,coverage=coverage)
    else:raise ValueError('seed negative collector kind not implemented: '+kind)
    return checks,raw


def seed_negative_control_plan(context, profile):
    """Definitions only: each scheduler job must still observe its expected result."""
    config=context.config;required=set(profile['required_checks']['global_checks']+profile['required_checks']['seed_checks'])
    entities=list(context.bindings);entity=entities[0];rows=[]
    def add(check_id,kind,expected='fail',control_kind=None,**fault):
        row=dict(check_id=check_id,expected_status=expected,fault=dict(kind=kind,**fault))
        if control_kind:row['kind']=control_kind
        rows.append(row)
    for cid,kind,fields in [('mass_inertia_valid','negative_mass',dict(entity=entity,mass_kg=1.)),('native_state_finite','nonfinite_state',{}),('collision_geometry','collision_disabled',dict(entity=entity)),('target_workspace','workspace_exit',dict(entity=entity,excess_m=.1)),('penetration','deep_penetration',dict(entity=entity,independent_moving_target=True))]:add(cid,kind,**fields)
    arm=profile['robot_binding']['joint_names']
    if arm:add('joint_limits','joint_limit',joint=arm[0],excess=.1)
    add('reset_rgb','rgb_frame_drop')
    add('goal_false_at_reset','goal_initialized')
    relations=config['definition']['scene'].get('relations',[])
    relation=next((row for row in relations if row['kind'] in ('on','inside')),None)
    if relation:add('initial_conditions','initial_relation_displaced',entity=relation['subject'],excess_m=.1)
    else:
        fixed=next((row for row in relations if row['kind']=='fixed_to'),None)
        if fixed:add('initial_conditions','initial_fixed_attachment',entity=fixed['subject'])
    free=[name for binding in context.bindings.values() for name,j in zip(binding['joint_names'],binding['joint_ids']) if int(context.model.jnt_type[j])==0]
    if free or arm:add('initial_hold_stability','initial_hold_velocity',expected='unknown',joint=(free or arm)[0],velocity=10.)
    for cid in sorted(required):
        if cid.startswith('oracle.') and cid not in ('oracle.joint','oracle.mechanism_sweep'):
            push=next((c for c in config['definition']['goal']['conditions'] if c['predicate']=='pushed_to_region'),None)
            if cid=='oracle.object_sweep' and push:
                add(cid,'oracle_object_corridor_blocked',expected='unknown',entity=push['subject'].split('.')[0],obstacle_geom='table_collision')
            else:add(cid,'oracle_scene_workspace_exit',expected='unknown')
    if profile.get('oracle_protocol')=='necessary_local_v2' and 'oracle.object_sweep' in required:
        subject=next((c['subject'].split('.')[0] for c in config['definition']['goal']['conditions'] if c['subject'].split('.')[0] in context.bindings and any(int(context.model.jnt_type[j])==0 for j in context.bindings[c['subject'].split('.')[0]]['joint_ids'])),None)
        require(subject is not None,'local object-sweep calibration needs an actual free payload')
        if not any(row['fault']['kind']=='oracle_object_corridor_blocked' for row in rows):add('oracle.object_sweep','oracle_object_corridor_blocked',expected='unknown',entity=subject,obstacle_geom='table_collision')
    joint_condition=next((c for c in config['definition']['goal']['conditions'] if c['predicate']=='joint_in_state'),None)
    if joint_condition and 'oracle.joint' in required:add('oracle.joint','oracle_joint_axis_invalid',condition_id=joint_condition['id'])
    if 'oracle.key_poses' in required:add('oracle.key_poses','oracle_scene_workspace_exit',expected='unknown',control_kind='ik_search_miss')
    if 'oracle.local_path' in required:add('oracle.local_path','oracle_path_blocked',expected='unknown',control_kind='path_search_miss',obstacle_geom='table_collision')
    if joint_condition and 'oracle.mechanism_sweep' in required:add('oracle.mechanism_sweep','oracle_mechanism_blocked',expected='unknown',control_kind='path_search_miss',obstacle_geom='table_collision',condition_id=joint_condition['id'])
    return dict(controls=rows,missing_checks=sorted(required-{'native_model_fidelity'}-{row['check_id'] for row in rows}),missing_search_controls=sorted({'ik_search_miss','path_search_miss'}-{row.get('kind') for row in rows}),scope='negative_input_definitions_not_measured_detection')
