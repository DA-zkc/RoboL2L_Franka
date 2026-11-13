"""Read-only original LiberoAdapter entry proof, separate from v4 rollout."""
import math
import hashlib
import importlib.util
from pathlib import Path
from task_proposer.artifacts import read_ref,file_ref
from task_proposer.identity import canonical
from task_proposer.contracts import require
from . import lift_measurements as measures

ORIGINAL_REGISTRATION_SHA='072e66dd1cb04a0e8b8f66ba4c091a3cf7b7f910a8fdbb92bf4d3e786465db57'


def _module(ref,name):
    read_ref(ref,json_value=False);spec=importlib.util.spec_from_file_location(name,ref['path']);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module


def load_player_entry(producer,sample,player_entry_ref,entry_run_ref,evaluation_profile_ref):
    """Validate explicit v2 entry input without relabelling the old v4 rollout."""
    from .lift_verifier import register,_same_numeric,validate_measurement_execution
    require(entry_run_ref is not None and sample['supplement'] is not None,'external entry run and actual native sidecar required')
    run=read_ref(entry_run_ref);source_index=read_ref(run['source_index'])
    require(run['schema_version']=='private_player_entry_run_v1' and run['source_run']==producer.run_ref and source_index['run_binding']==producer.run_ref and run['qualified'] is False,'actual entry run/source binding changed')
    planned=[tuple(item) for item in run['planned']]
    require(len(planned)==len(set(planned)) and set(planned)=={tuple(item) for item in producer.run['planned']} and (sample['label'],sample['seed']) in planned,'entry planned seed coverage changed')
    require(run['profile']==producer.run['profile'] and run['contract_helper']==producer.run['helpers']['audit_lift_oracle.py'] and run['evaluation_profile']==evaluation_profile_ref,'entry raw cap/helper/chosen evaluation binding changed')
    entry=read_ref(player_entry_ref);binding=entry['binding'];old=sample['dynamic']['binding'];native=binding['native_binding'];old_native=old['native_binding']
    require(entry['schema_version']=='private_player_entry_hold_v2' and entry['qualified'] is False and entry['profile_enabled'] is False,'v1 or diagnostic entry cannot promote')
    require(entry['helper']==binding['helper']==run['helper'] and entry['contract_helper']==binding['contract_helper']==run['contract_helper'],'entry externally pinned helper closure changed')
    for key in ('config','build_manifest','profile','seed'):
        require(binding[key]==old[key],'entry actual task/build/cap/seed changed: '+key)
    require(entry['seed']==sample['seed'] and binding['schema_version']=='private_player_entry_native_binding_v1','entry native binding/schema changed')
    producer.helper.verify_binding_files(entry)
    execution=binding['execution'];old_execution=old['execution']
    validate_measurement_execution(execution,producer._runtime_locks[sample['label']])
    require(all(execution[key]==old_execution[key] for key in ('code_manifest','isolation_manifest','python')),'entry actual code/runtime/python changed')
    controller=entry['entry_binding']['control'];controller_module=controller['controller_module']
    common={'task_generator.kinematics','task_generator.physics','task_generator.geometry','task_proposer.contracts','runtime_plugins.tg_generated_env.native_domain','cap_harness','libero','robosuite','mujoco','numpy'}
    require(common<=set(execution['origins']) and all(execution['origins'][key]==old_execution['origins'][key] for key in common),'entry actual checker/SDK origins changed')
    require(execution['origins'][controller_module]==controller['controller_source']==controller['set_goal_source'],'entry actual native controller source changed')
    for key in ('target_velocity_binding','model_fields_sha256','native_bindings','pad_names','object_geom_ids','geom_names'):
        require(native[key]==old_native[key],'entry actual model/address/geometry binding changed: '+key)
    require(_same_numeric(entry['applied_physics_profile'],sample['cap_profile']),'entry raw physics profile differs from independently recomputed actual caps')
    helper=_module(run['helper'],'actual_player_entry_contract');helper.validate_entry_rows(entry['rows'],entry['control_freq_hz'],entry['duration_s'],action_dim=controller['action_dim'])
    validate_entry_controls(entry,producer.helper.hold_observations)
    plan=native['initial_hold_plan'];old_plan=old_native['initial_hold_plan']
    for key in ('joint_names','joint_ids','joint_qpos_indices','actuator_names','actuator_ids','actuator_joint_ids','actuator_ctrlrange','gripper_policy'):
        require(plan[key]==old_plan[key],'entry actual gripper model binding changed: '+key)
    require(controller['control_dim']==sample['supplement']['model_fields']['nu']-len(plan['actuator_ids']),'native controller dimension inconsistent with actual model actuators')
    require(plan['source_refs']['native_controller']==controller['controller_source'] and all(plan['source_refs'][key]==ref for key,ref in old_plan['source_refs'].items() if key!='osc_controller'),'entry actual SDK gripper/control source changed')
    require(plan['desired_position_ctrl']==plan['initial_gripper_qpos'] and _same_numeric(plan['latent_targets'],producer.helper.initial_gripper_latent_targets(plan['initial_gripper_qpos'],plan['actuator_ctrlrange'])),'entry target not derived from actual initial native qpos/SDK mapping')
    identity=entry['entry_binding'];target=sample['supplement']['target'];rows=entry['rows']
    require(identity['schema_version']=='player_entry_binding_v2' and identity['kind']=='original_LiberoAdapter_seeded_reset' and identity['native_state_scope']=='after_actual_adapter_reset_and_original_post_settle' and identity['seed']==sample['seed'] and identity['task_id']==0,'actual original entry identity/scope required')
    require(identity['target_qpos_indices']==target['qpos_indices'] and identity['initial_qpos_sha256']==native['initial_qpos_sha256']==hashlib.sha256(canonical(rows[0]['qpos']).encode()).hexdigest(),'entry native initial qpos/address hash changed')
    require(identity['registration_tool']==run['registration_tool'] and run['registration_tool']['sha256']==ORIGINAL_REGISTRATION_SHA,'original registration tool provenance required')
    provenance=read_ref(identity['source_provenance']);options=identity['runtime_options']
    require(options==provenance['runtime_options'] and options.get('init_mode')=='seeded' and options.get('post_settle_steps')==10,'actual original seeded post-settle entry required')
    adapter=identity['actual_adapter_source'];isolated=read_ref(execution['isolation_manifest']);runtime=Path(isolated['isolated_root'])
    require(Path(adapter['path']).resolve().is_relative_to(runtime/'src') and provenance['source_files'].get(adapter['path'])==adapter['sha256'] and isolated['source_hashes'].get(str(Path(adapter['path']).relative_to(runtime)))==adapter['sha256'],'actual adapter import absent from frozen runtime/source provenance')
    for path,sha in provenance['source_files'].items():require(file_ref(path)['sha256']==sha,'original entry provenance source changed')
    registry_ref=file_ref(Path(sample['entry']['bundle'])/'registry-native.json');require(identity['registry']==registry_ref,'entry borrowed another native registry')
    registry=read_ref(registry_ref);require(len(registry['suites'])==1 and registry['suites'][0]['name']==identity['suite'],'entry registered suite changed')
    row=registry['suites'][0]
    for pathkey,hashkey in [('native_task_path','native_task_sha256'),('bddl_path','bddl_sha256'),('init_states_path','init_states_sha256')]:
        path=Path(row[pathkey]);require(not path.is_absolute() and (Path(registry_ref['path']).parent/path).resolve().is_relative_to(Path(registry_ref['path']).parent),'entry registry dependency escapes build')
        ref=file_ref(Path(registry_ref['path']).parent/path);require(ref['sha256']==row[hashkey],'entry registry native dependency changed')
        if pathkey!='init_states_path':require(ref in sample['build']['native_files'],'entry registry descriptor/BDDL not in actual build')
    snapshot=read_ref(identity['initial_snapshot']);joint=target['joint_name'];subject=target['subject']
    require(snapshot['seed']==sample['seed'] and snapshot['task']==dict(benchmark='libero-pro',suite=identity['suite'],task_id=0) and snapshot['init_mode']=='seeded' and snapshot['joints'][joint]['qpos']==[rows[0]['qpos'][i] for i in target['qpos_indices']],'original tool snapshot/native initial state binding changed')
    require(snapshot['poses'][subject]['position_m']==rows[0]['object_position'],'actual entry position differs from original captured snapshot')
    tool=_module(run['registration_tool'],'unchanged_original_entry_reopen_tool')
    reopened=read_ref(entry['actual_entry_reopen']['snapshot']);require(tool.verify_reopen(snapshot,reopened)==entry['actual_entry_reopen']['comparison'],'entry fresh reopen comparison changed')
    if identity['registered_initial_sample'] is not None:require(tool.verify_reopen(read_ref(identity['registered_initial_sample']),snapshot)==identity['registered_initial_comparison'],'entry differs from original registration seed')
    fields=sample['supplement']['model_fields'];ids=target['qpos_indices'];floor=measures.geometry_floor(measures.native_feature(sample['supplement']));conditions={c['id'] for c in sample['config']['definition']['goal']['conditions']}
    validate_entry_physics(entry,fields['ngeom'])
    for row in rows:
        require(len(row['qpos'])==fields['nq'] and set(row['goal']['condition_values'])==conditions and type(row['goal']['success']) is bool and all(type(v) is bool for v in row['goal']['condition_values'].values()),'complete actual entry qpos/goal required')
        require(measures.norm(measures.subtract(row['object_position'],[row['qpos'][i] for i in ids[:3]]))<=floor and _same_numeric(measures.quat(row['object_quaternion']),measures.quat([row['qpos'][i] for i in ids[3:]])),'entry measured pose differs from actual free qpos address')
        require(row['collision_bounds']['geom_ids']==native['object_geom_ids'],'entry actual collision geometry changed')
    producer.helper.verify_reset_rgb(entry['reset_rgb'])
    refs=[player_entry_ref,entry_run_ref,run['helper'],run['registration_tool'],identity['source_provenance'],adapter,identity['registry'],identity['initial_snapshot'],entry['actual_entry_reopen']['snapshot'],entry['reset_rgb']['raw_npz']]
    if identity['registered_initial_sample'] is not None:refs.append(identity['registered_initial_sample'])
    for ref in refs:register(sample['registry'],ref)
    sample['evidence_ids']=list(sample['registry'])
    return entry


def validate_entry_physics(entry,ngeom):
    """No empty-target or NaN reduction may manufacture a physical pass."""
    from .lift_verifier import _same_numeric
    require(entry['rows'],'actual entry physical states required')
    measures.pair_depths(entry)
    for row in entry['rows']:
        physics=row['physics']
        require(all(type(physics[key]) is bool for key in ('finite','mass_inertia_valid','target_collision_present')),'actual native physical booleans required')
        require(all(measures.finite(physics[key]) and physics[key]>=0 for key in ('max_revolute_violation_rad','max_prismatic_violation_m')),'actual finite nonnegative joint excess required')
        positions=physics['target_positions_m'];require(isinstance(positions,list) and len(positions)==1 and isinstance(positions[0],list) and len(positions[0])==3 and all(measures.finite(v) for v in positions[0]) and positions[0]==row['object_position'],'actual complete subject position required')
        measured={};forces={}
        for contact in row['contacts']:
            pair=contact['geom_pair'];distance=contact['signed_distance_m'];force=contact['normal_force_n']
            require(len(pair)==2 and all(type(i) is int and 0<=i<ngeom for i in pair) and pair[0]<pair[1] and measures.finite(distance) and measures.finite(force),'actual bound finite native force/contact required')
            key=':'.join(map(str,pair));forces[key]=max(forces.get(key,0.),max(0.,-distance))
        for contact in physics['contacts']:
            pair=contact['geom_pair'];require(pair[-1]<ngeom,'native physical contact outside actual model')
            key=':'.join(map(str,pair));measured[key]=max(measured.get(key,0.),contact['penetration_m'])
        require(_same_numeric(measured,forces),'actual contact distance and physical depth observations disagree')
    return True


def validate_entry_controls(entry,hold_observations):
    hz=entry['control_freq_hz'];duration=entry['duration_s'];tail=entry['tail_duration_s'];rows=entry['rows']
    require(entry['schema_version']=='private_player_entry_hold_v2' and entry['binding']['schema_version']=='private_player_entry_native_binding_v1','fresh actual-action entry v2 required; v1 remains diagnostic')
    control=entry['entry_binding']['control'];protocol=entry['binding']['protocol'];dim=control['action_dim'];dof=control['control_dim']
    require(control['controller_class']=='JointPositionController' and control['controller_module']=='robosuite.controllers.joint_pos' and control['impedance_mode']=='fixed' and type(dof) is int and dof>0 and type(dim) is int and control['gripper_dof']==1 and dim==dof+1,'actual fixed joint-position control dimension required')
    require(protocol==dict(protocol_version='actual_adapter_joint_zero_hold_v2',control_freq_hz=hz,hold_duration_s=duration,tail_duration_s=tail,action_dim=dim,control=control),'actual entry native protocol/control mismatch')
    semantics='actual_original_JointPositionController_relative_joint_zero_delta_plus_gripper_zero_action'
    require(control['semantics']==semantics,'native zero joint delta semantics required')
    for low,high in [('input_min','input_max'),('output_min','output_max')]:
        require(len(control[low])==len(control[high])==dof and all(measures.finite(a) and measures.finite(b) and a<0<b and a==-b for a,b in zip(control[low],control[high])),'actual symmetric zero control mapping required')
    require(measures.finite(hz) and hz>0 and duration==1. and tail==.2,'actual one-second entry and final0.2s observation required')
    require(len(rows)==math.ceil(hz*duration)+1 and rows[0]['phase']=='player_entry_reset' and all(row['phase']=='initial_hold' for row in rows[1:]),'complete original entry/independent hold phases required')
    plan=entry['binding']['native_binding']['initial_hold_plan'];setup=entry['initial_hold_setup'];width=len(rows[0]['qpos']);indices=plan['joint_qpos_indices']
    require(plan['schema_version']=='private_player_entry_gripper_hold_plan_v1' and plan['ee_policy']==semantics,'native entry gripper plan required')
    require(plan['status']=='supported' and setup['status']=='supported' and setup['plan']==plan and setup['qpos_unchanged'] is True and setup['time_unchanged'] is True,'actual non-mutating SDK initial gripper mapping required')
    require(len(indices)==2 and len(set(indices))==2 and all(type(i) is int and 0<=i<width for i in indices),'actual two-finger qpos address binding required')
    def vector(values,length):return isinstance(values,list) and len(values)==length and all(measures.finite(v) for v in values)
    def same(a,b):return vector(a,len(b)) and all(math.isclose(x,y,rel_tol=0,abs_tol=1e-12) for x,y in zip(a,b))
    require(plan['initial_current_action_shape'] in ([1],[2]) and vector(plan['initial_current_action'],plan['initial_current_action_shape'][0]),'actual reset latent shape/value required')
    require(vector(plan['latent_targets'],2) and vector(plan['desired_position_ctrl'],2) and same(setup['actual_current_action'],plan['latent_targets']) and same(setup['actual_position_ctrl'],plan['desired_position_ctrl']),'actual SDK latent/control target mismatch')
    require(same(plan['hold_action'],[0.]*dim) and same(setup['actual_native_hold_action'],[0.]*dim) and same(setup['actual_sdk_gripper_action'],[0.]),'actual native hold and independent gripper-only SDK action required')
    require(same(plan['initial_gripper_qpos'],rows[0]['gripper_qpos']) and same(rows[0]['gripper_actuator_ctrl'],plan['initial_actuator_ctrl']) and same(rows[0]['gripper_current_action'],plan['initial_current_action']),'actual initial gripper observations changed')
    for index,row in enumerate(rows):
        require(measures.finite(row['time']) and vector(row['qpos'],width) and vector(row['gripper_qpos'],2) and row['gripper_qpos']==[row['qpos'][i] for i in indices],'complete finite entry state/gripper binding required')
        velocity=row['target_freebody_velocity'];require(velocity['finite'] is True and vector(velocity['linear_qvel_m_s'],3) and vector(velocity['angular_qvel_rad_s'],3),'actual finite bound native target velocity required')
        if index:
            require(row['time']>rows[index-1]['time'] and math.isclose(row['time']-rows[index-1]['time'],1/hz,rel_tol=1e-6,abs_tol=1e-8),'strict original entry control chronology required')
            require(same(row['action'],[0.]*dim) and same(row['gripper_current_action'],plan['latent_targets']) and same(row['gripper_actuator_ctrl'],plan['desired_position_ctrl']),'entry hold actions or actual initial control targets changed')
        else:require(row['action'] is None,'reset row cannot consume a hold action')
    require(rows[-1]['time']-rows[0]['time']+1e-8>=duration,'complete native hold duration required')
    require(entry['initial_hold_observations']==hold_observations(rows,tail_duration_s=tail,phase='initial_hold'),'raw final0.2s hold observations mismatch')
    return True


def native_group_com(fields,arrays,root):
    """Mass-weighted actual inertial offsets of the fixed target body group."""
    descendants={root}
    while True:
        expanded=descendants|{i for i,p in enumerate(arrays['body_parentid']) if i and p in descendants}
        if expanded==descendants:break
        descendants=expanded
    require(not (descendants-{root})&set(arrays['jnt_bodyid']),'articulated target COM is unsupported')
    total=0.;weighted=[0.,0.,0.]
    for body in sorted(descendants):
        mass=fields['body_mass'][body];require(measures.finite(mass) and mass>=0,'finite nonnegative native group mass required')
        point=list(fields['body_ipos'][body]);cursor=body
        while cursor!=root:
            point=[a+b for a,b in zip(fields['body_pos'][cursor],measures.rotate(fields['body_quat'][cursor],point))];cursor=arrays['body_parentid'][cursor]
        require(all(measures.finite(v) for v in point),'finite actual inertial center required')
        total+=mass;weighted=[a+mass*b for a,b in zip(weighted,point)]
    require(total>0,'positive aggregate dynamic group mass required')
    return [value/total for value in weighted]


def entry_support_measurements(rows,supplement,evaluation):
    """Raw source-model support/COM/contact measurements for typed private evidence."""
    from .physics import judge_native
    target=supplement['target'];support=supplement['support'];floor=measures.geometry_floor(measures.native_feature(supplement))
    normal=support['normal'];point=support['point_m'];center=support['center_m'];rotation=support['rotation'];half=support['half_size_m']
    com_local=native_group_com(supplement['model_fields'],supplement['native_binding_arrays'],target['body_id'])
    objects={g['geom_id'] for g in target['collision_geometry']};table=set(support['geom_ids']);geometry=[];heights=[];gaps=[];physical=[]
    for row in rows:
        pose=[row['qpos'][i] for i in target['qpos_indices']];com=[a+b for a,b in zip(pose[:3],measures.rotate(pose[3:],com_local))]
        height=measures.dot(measures.subtract(com,point),normal);corners=measures.object_world_corners(row,supplement);gap=min(measures.dot(measures.subtract(corner,point),normal) for corner in corners)
        projected=all(abs(sum(rotation[axis][i]*(com[axis]-center[axis]) for axis in range(3)))<=half[i]+floor for i in (0,1))
        supported=False
        for contact in row['contacts']:
            pair=contact['geom_pair'];distance=contact['signed_distance_m'];force=contact['normal_force_n']
            require(len(pair)==2 and all(type(i) is int and i>=0 for i in pair) and pair[0]<pair[1] and measures.finite(distance) and measures.finite(force),'finite actual entry support contact required')
            if set(pair)&objects and set(pair)&table:
                limit=evaluation['allowed_contact_depth_m'].get(':'.join(map(str,pair)),evaluation['max_penetration_m'])
                supported=supported or (force>0 and distance<=0 and -distance<=limit)
        geometry.append(height>=-floor and projected and gap<=measures.SPEC_CAPS['support_gap_m'] and gap>=-measures.SPEC_CAPS['support_gap_m'] and supported)
        heights.append(height);gaps.append(gap)
        physical.append(all(c['status']=='pass' for c in judge_native(row['physics'],evaluation)))
    return dict(valid_states=geometry,physics_pass_states=physical,min_com_height_m=min(heights),min_bottom_plane_gap_m=min(gaps),max_bottom_plane_gap_m=max(gaps))


def entry_initial_checks(entry,supplement,evaluation):
    """Necessary initialization evidence, after a caller validates native refs."""
    rows=entry['rows'];support=entry_support_measurements(rows,supplement,evaluation)
    geometry=support['valid_states'];physical=support['physics_pass_states']
    hold=measures.summarize_initial_hold(entry,supplement)
    static=all(hold[key]<=measures.SPEC_CAPS[key] for key in ('translation_drift_m','rotation_drift_rad','tail_linear_speed_m_s','tail_angular_speed_rad_s'))
    initial_goal=rows[0]['goal'];false=initial_goal['success'] is False and bool(initial_goal['condition_values']) and all(v is False for v in initial_goal['condition_values'].values())
    statuses=dict(initial_conditions='pass' if geometry[0] and physical[0] and false else 'fail',initial_hold_stability='pass' if all(geometry) and all(physical) and static else 'fail')
    return statuses,dict(scope='actual_original_adapter_entry_and_independent_hold_necessary_conditions',hold=hold,min_com_height_m=support['min_com_height_m'],min_bottom_plane_gap_m=support['min_bottom_plane_gap_m'],max_bottom_plane_gap_m=support['max_bottom_plane_gap_m'],support_observed_every_state=all(geometry),physics_pass_every_state=all(physical),stability_caps=dict(measures.SPEC_CAPS))


def merge_entry_checks(checks,entry,sample,evaluation,profile_id):
    """Conjoin all21 entry states with the separately measured v4 process."""
    from .physics import judge_native,PHYSICS_CHECKS
    from .lift_verifier import _check,_measurement
    result={check['check_id']:dict(check) for check in checks};evidence=sample['evidence_ids']
    physics=[judge_native(row['physics'],evaluation) for row in entry['rows']]
    for cid in PHYSICS_CHECKS:
        statuses=[result[cid]['status']]+[next(c['status'] for c in values if c['check_id']==cid) for values in physics]
        status='fail' if 'fail' in statuses else 'unknown' if 'unknown' in statuses else 'pass'
        result[cid]=_check(cid,status,profile_id,evidence,'all recorded v4 Oracle states AND all actual adapter entry/hold states under exact selected profile',result[cid]['measurements']+[_measurement('entry_states_checked',len(entry['rows']),'count')])
    statuses,observations=entry_initial_checks(entry,sample['supplement'],evaluation)
    for cid,status in statuses.items():
        values=[_measurement('min_com_height',observations['min_com_height_m'],'m')] if cid=='initial_conditions' else [_measurement(key,value,'rad' if key.endswith('rad') else 'rad/s' if key.endswith('rad_s') else 'm/s' if key.endswith('m_s') else 's' if key.endswith('_s') else 'm') for key,value in observations['hold'].items()]
        result[cid]=_check(cid,status,profile_id,evidence,'actual original seeded adapter post-settle entry and independent one-second zero joint-delta hold',values)
    result['reset_rgb']=_check('reset_rgb','pass' if entry['reset_rgb']['status']=='pass' else 'fail',profile_id,evidence,'actual adapter post-settle raw NPZ independently decoded and hash checked')
    goal=entry['rows'][0]['goal'];false=goal['success'] is False and bool(goal['condition_values']) and all(value is False for value in goal['condition_values'].values())
    result['goal_false_at_reset']=_check('goal_false_at_reset','pass' if false else 'fail',profile_id,evidence,'actual adapter post-settle goal and each config-bound condition observed false')
    observations['control']=entry['entry_binding']['control']
    return list(result.values()),observations
