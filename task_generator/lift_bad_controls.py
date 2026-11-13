"""Explicit private entry fault measurements, never normal seed eligibility."""
import math
import hashlib
from task_proposer.artifacts import read_ref
from task_proposer.identity import canonical
from task_proposer.contracts import require
from . import lift_measurements as measures
from .lift_verifier import SEED_CHECKS,_check,_measurement,_bilateral_force,_same_numeric,register,validate_evaluation,unknown_report
from .verifier import combine_checks

FAULTS={
    'unsupported_initial_pose':('initial_conditions','fail'),
    'target_velocity_kick':('initial_hold_stability','fail'),
    'goal_already_true':('goal_false_at_reset','fail'),
    'blank_rgb_copy':('reset_rgb','fail'),
    'missing_grasp_hold':('oracle.grasp_hold','unknown'),
}


def validate_fresh_fault_binding(fault,baseline,expected_helper):
    require({'fresh_binding','execution','baseline_execution'}<=set(fault),'actual fresh fault process binding required; baseline execution alone is insufficient')
    fresh=fault['fresh_binding'];base=baseline['binding']
    require(fresh.get('schema_version')=='private_lift_binding_v4' and fresh.get('helper')==fault['producer']==expected_helper,'fresh source-identity capture helper changed')
    require(fault['execution']==fresh['execution']==base['execution'] and fault['baseline_execution']==base['execution'],'fault actual import/runtime execution differs from baseline')
    for key in ('config','build_manifest','profile','contract_helper','seed'):
        require(fresh[key]==base[key],'fresh fault actual binding changed: '+key)
    require(fault['config']==base['config'] and fault['build_manifest']==base['build_manifest'] and fault['source_entry_binding']==baseline['entry_binding'],'fault baseline config/build/entry source changed')
    native=fresh['native_binding'];old=base['native_binding']
    for key in ('model_fields_sha256','initial_qpos_sha256','target_velocity_binding','native_bindings','pad_names','object_geom_ids','geom_names'):
        require(native[key]==old[key],'fault actual reset/model/address identity changed: '+key)
    require(fault['model_fields_sha256']==native['model_fields_sha256'] and fault['baseline_qpos_sha256']==native['initial_qpos_sha256'],'fault actual41-field model/initial state hash changed')
    require(fault['actual_control']=={key:baseline['entry_binding']['control'][key] for key in ('controller_class','control_dim','action_dim')},'fault actual controller/native action dimensions changed')
    return True


def _validate_patch(fault,baseline,dynamic,supplement,dynamic_ref):
    kind=fault['kind'];patch=fault['fault_injection'];target=supplement['target'];expected=list(baseline['rows'][0]['qpos'])
    if kind=='unsupported_initial_pose':
        require(patch==dict(kind='explicit_private_free_pose_offset',qpos_index=target['qpos_indices'][2],offset_m=.05),'explicit actual five-centimeter private suspension patch required')
        expected[target['qpos_indices'][2]]+=.05
    elif kind in ('goal_already_true','missing_grasp_hold'):
        index=patch['source_row_index'];require(type(index) is int and 0<=index<len(dynamic['rows']),'actual source held row index required')
        source=dynamic['rows'][index]
        require(patch['kind']=='explicit_private_recorded_held_pose' and patch['source_dynamic']==dynamic_ref and patch['source_phase']==source['phase']=='grasp_hold' and patch['forward_only_before_observation'] is True and patch['source_qpos_sha256']==hashlib.sha256(canonical(source['qpos']).encode()).hexdigest(),'fault held pose source/state/forward-only binding changed')
        expected=list(source['qpos'])
        if kind=='missing_grasp_hold':
            require(patch['target_qpos_index']==target['qpos_indices'][0] and patch['additional_offset_m']==.2,'explicit actual twenty-centimeter unheld control required');expected[target['qpos_indices'][0]]+=.2
    elif kind=='blank_rgb_copy':
        require(patch==dict(kind='explicit_private_observation_corruption',operation='zeros_like_each_original_reset_image',source_rgb=baseline['reset_rgb']['raw_npz']),'explicit private RGB observation corruption required')
    else:
        require(patch['kind']=='explicit_private_velocity_impulse_before_first_hold_step' and patch['dof_index']==baseline['binding']['native_binding']['target_velocity_binding']['linear_dof_indices'][0] and patch['velocity_m_s']==1. and patch['baseline_qvel_m_s']==fault['rows'][0]['target_freebody_velocity']['linear_qvel_m_s'],'explicit actual target dof velocity injection required')
    require(fault['rows'][0]['qpos']==expected,'recorded actual fault initial qpos differs from declared exact patch')


def _validate_fault_rows(fault,baseline,sample,evaluation):
    from .lift_entry import validate_entry_physics
    from .physics import judge_native
    rows=fault['rows'];control=baseline['entry_binding']['control'];hz=fault['control_freq_hz'];dim=control['action_dim'];fields=sample['supplement']['model_fields']
    require(hz==baseline['control_freq_hz'] and len(rows)==math.ceil(hz)+1 and rows[0]['phase']=='fault_initial_state' and all(row['phase']=='fault_hold' for row in rows[1:]),'complete original-rate twenty-step typed fault hold required')
    require(fault['baseline_time_s']==baseline['rows'][0]['time']==rows[0]['time'] and math.isclose(fault['duration_s'],1.,rel_tol=1e-6,abs_tol=1e-8),'fault changed unadvanced baseline time or hold duration')
    plan=baseline['binding']['native_binding']['initial_hold_plan'];preflight=fault['gripper_preflight'];indices=plan['joint_qpos_indices']
    actual=rows[0]['gripper_qpos'];latent=sample['contract'].initial_gripper_latent_targets(actual,plan['actuator_ctrlrange'])
    require(preflight['actual_sdk_gripper_action']==[0.] and preflight['qpos_unchanged'] is True and preflight['time_unchanged'] is True and preflight['actual_initial_gripper_qpos']==preflight['desired_position_ctrl']==preflight['actual_position_ctrl']==actual and _same_numeric(preflight['latent_targets'],latent) and _same_numeric(preflight['actual_current_action'],latent),'actual fault private gripper SDK preflight changed or retained old targets')
    conditions={condition['id'] for condition in sample['config']['definition']['goal']['conditions']};profile=sample['config']['definition']['goal']['checker_profile'];qids=sample['supplement']['target']['qpos_indices']
    for index,row in enumerate(rows):
        require(isinstance(row['qpos'],list) and len(row['qpos'])==fields['nq'] and all(measures.finite(v) for v in row['qpos']),'complete finite actual fault native qpos required')
        require(measures.finite(row['time']) and (row['action'] is None if index==0 else isinstance(row['action'],list) and len(row['action'])==dim and all(measures.finite(v) and v==0 for v in row['action'])),'complete actual native8D numeric fault action required')
        if index:require(row['time']>rows[index-1]['time'] and math.isclose(row['time']-rows[index-1]['time'],1/hz,rel_tol=1e-6,abs_tol=1e-8),'strict actual fault chronology required')
        require(row['gripper_qpos']==[row['qpos'][i] for i in indices] and _same_numeric(row['gripper_current_action'],latent) and _same_numeric(row['gripper_actuator_ctrl'],actual),'fault actual held gripper targets differ from patch-state SDK mapping')
        measures.quat([row['qpos'][i] for i in qids[3:]]);measures.quat(row['object_quaternion'])
        goal=row['goal'];require(type(goal['success']) is bool and set(goal['condition_values'])==conditions and all(type(v) is bool for v in goal['condition_values'].values()) and goal['success']==all(goal['condition_values'].values()) and goal['checker_profile']==profile and type(row['grasped']) is bool and type(row['gripper_contact']) is bool,'complete actual fault native goal/grasp observations required')
        require(row['selected_profile_physical_checks']==judge_native(row['physics'],evaluation),'fault raw physical diagnostics differ from independently selected-profile evaluation')
    validate_entry_physics(fault,fields['ngeom'])
    fault_hold_measurements(rows,qids)


def entry_fault_reports(producer,sample,fault_index_ref,*,entry_run_ref,expected_fault_helper_ref,evaluation_profile_ref):
    """Separate known-fault path. Ordinary entry loader only validates baseline."""
    from .lift_entry import load_player_entry
    index=read_ref(fault_index_ref)
    require(index.get('schema_version')=='private_player_entry_fault_index_v2' and index.get('normal_entry_eligible') is False and index.get('qualified') is False,'fresh separate known-fault index v2 required')
    require(index['producer']==expected_fault_helper_ref and index['evaluation_profile']==evaluation_profile_ref,'externally trusted fault producer/selected profile changed')
    kinds=[case['kind'] for case in index['cases']];require(len(kinds)==len(set(kinds))==len(FAULTS) and set(kinds)==set(FAULTS),'complete unique five known-fault controls required')
    baseline=load_player_entry(producer,sample,index['baseline_entry'],entry_run_ref,evaluation_profile_ref)
    evaluation=read_ref(evaluation_profile_ref);validate_evaluation(evaluation,sample['cap_profile']);sample['contract']=producer.helper
    registry=dict(sample['registry']);register(registry,fault_index_ref);register(registry,expected_fault_helper_ref);register(registry,evaluation_profile_ref)
    reports=[];bad_cases=[];diagnostics=[]
    for case in index['cases']:
        kind=case['kind'];cid,expected=FAULTS[kind];ref=case['evidence'];register(registry,ref)
        try:
            fault=read_ref(ref);validate_fault_kind(fault)
            require(case['check_id']==cid and case['expected_status']==expected and fault['kind']==kind and fault['baseline_entry']==index['baseline_entry'] and fault['source_dynamic']==sample['dynamic_ref'] and fault['evaluation_profile']==evaluation_profile_ref,'fault case kind/baseline/dynamic/evaluation identity changed')
            producer.helper.verify_binding_files(fault);validate_fresh_fault_binding(fault,baseline,expected_fault_helper_ref)
            _validate_patch(fault,baseline,sample['dynamic'],sample['supplement'],sample['dynamic_ref'])
            _validate_fault_rows(fault,baseline,sample,evaluation)
            rgb_valid=producer.helper.verify_reset_rgb(fault['reset_rgb'])
            register(registry,fault['reset_rgb']['raw_npz'])
            outcome=evaluate_fault(fault,sample['supplement'],evaluation,baseline['binding']['native_binding'],rgb_valid=rgb_valid)
        except (ValueError,KeyError,OSError,ImportError,TypeError,IndexError) as error:
            outcome=dict(check_id=cid,status='unknown',expected_status=expected,measurements=[],facts={},reason='actual fault evidence invalid or unavailable: '+str(error));diagnostics.append(dict(kind=kind,error=str(error)))
        report=control_report(sample['entry']['task_id'],sample['build']['config']['sha256'],sample['config']['verification_profile'],sample['seed'],cid,outcome['status'],list(registry),outcome['measurements'],outcome['reason'])
        reports.append(dict(label=sample['label'],kind=kind,report=report,facts=outcome['facts']))
        bad_cases.append(dict(kind=kind,check_id=cid,task_id=sample['entry']['task_id'],seed=sample['seed'],config=sample['build']['config'],build_manifest=sample['entry']['build'],expected_status=expected,observed_status=outcome['status'],status='detected' if outcome['status']==expected else 'not_detected',raw_evidence=ref))
    return dict(schema_version='lift_entry_bad_control_reports_v1',reports=reports,bad_cases=bad_cases,evidence_registry=registry,diagnostics=diagnostics,qualified=False,normal_entry_eligible=False)


def validate_fault_kind(value):
    require(value.get('schema_version')=='private_player_entry_fault_v2' and value.get('normal_entry_eligible') is False and value.get('qualified') is False,'fresh explicit fault v2 required; never a normal entry')
    kind=value.get('kind');require(kind in FAULTS,'unsupported known fault kind')
    cid,expected=FAULTS[kind]
    require(value.get('check_id')==cid and value.get('expected_status')==expected,'fault cannot select its own required ID or expected status')
    return cid,expected


def control_report(task_id,config_hash,profile_id,seed,check_id,status,evidence,measurements,reason):
    require(check_id in SEED_CHECKS and status in ('pass','fail','unknown'),'explicit observed seed control check required')
    checks=unknown_report(task_id,config_hash,profile_id,seed,'not measured by this specific known-fault control')['checks']
    checks=[_check(check_id,status,profile_id,evidence,reason,measurements) if c['check_id']==check_id else c for c in checks]
    return combine_checks(task_id,config_hash,seed,profile_id,SEED_CHECKS,checks)


def fault_hold_measurements(rows,qpos_indices):
    require(len(rows)>1 and rows[0]['phase']=='fault_initial_state' and all(row['phase']=='fault_hold' for row in rows[1:]),'complete separately typed fault hold phases required')
    require(all(measures.finite(row['time']) for row in rows),'finite actual fault timestamps required')
    dt=rows[1]['time']-rows[0]['time'];require(dt>0 and all(math.isclose(b['time']-a['time'],dt,rel_tol=1e-6,abs_tol=1e-8) for a,b in zip(rows,rows[1:])),'strict native fault chronology required')
    end=rows[-1]['time'];tail=[row for row in rows[1:] if row['time']>=end-.2-1e-9]
    require(end-rows[0]['time']+1e-8>=1. and tail[-1]['time']-tail[0]['time']+1e-8>=.2,'full second and final0.2s fault observations required')
    for row in rows:
        velocity=row['target_freebody_velocity']
        require(all(isinstance(velocity[key],list) and len(velocity[key])==3 and all(measures.finite(v) for v in velocity[key]) for key in ('linear_qvel_m_s','angular_qvel_rad_s')),'actual finite fault native velocities required')
        require(isinstance(row['object_position'],list) and len(row['object_position'])==3 and all(measures.finite(v) for v in row['object_position']),'actual finite fault target position required')
    return dict(translation_drift_m=max(measures.norm(measures.subtract(row['object_position'],rows[0]['object_position'])) for row in rows[1:]),rotation_drift_rad=measures.rotation_drift(rows,qpos_indices),tail_linear_speed_m_s=max(measures.norm(row['target_freebody_velocity']['linear_qvel_m_s']) for row in tail),tail_angular_speed_rad_s=max(measures.norm(row['target_freebody_velocity']['angular_qvel_rad_s']) for row in tail),duration_s=end-rows[0]['time'],tail_span_s=tail[-1]['time']-tail[0]['time'])


def evaluate_fault(fault,supplement,evaluation,native_binding,*,rgb_valid):
    """Evaluate a caller-validated typed fault; never inherit diagnostic status."""
    cid,expected=validate_fault_kind(fault);kind=fault['kind'];rows=fault['rows'];measurements=[];facts={}
    if kind=='unsupported_initial_pose':
        from .lift_entry import entry_support_measurements
        support=entry_support_measurements(rows,supplement,evaluation);status='pass' if support['valid_states'][0] else 'fail';facts=support
        measurements=[_measurement('max_bottom_plane_gap',support['max_bottom_plane_gap_m'],'m'),_measurement('min_com_height',support['min_com_height_m'],'m')]
    elif kind=='target_velocity_kick':
        facts=fault_hold_measurements(rows,supplement['target']['qpos_indices'])
        okay=all(facts[key]<=measures.SPEC_CAPS[key] for key in ('translation_drift_m','rotation_drift_rad','tail_linear_speed_m_s','tail_angular_speed_rad_s'))
        status='pass' if okay else 'fail'
        measurements=[_measurement(key,value,'rad' if key.endswith('rad') else 'rad/s' if key.endswith('rad_s') else 'm/s' if key.endswith('m_s') else 's' if key.endswith('_s') else 'm') for key,value in facts.items()]
    elif kind=='goal_already_true':
        goal=rows[0]['goal'];okay=goal['success'] is False and bool(goal['condition_values']) and all(v is False for v in goal['condition_values'].values());status='pass' if okay else 'fail';facts=dict(actual_initial_success=goal['success'])
        measurements=[_measurement('actual_initial_goal_success',int(goal['success']),'boolean')]
    elif kind=='blank_rgb_copy':
        require(type(rgb_valid) is bool,'independently decoded raw RGB outcome required');status='pass' if rgb_valid else 'fail';facts=dict(actual_raw_rgb_valid=rgb_valid)
        measurements=[_measurement('actual_decoded_rgb_valid',int(rgb_valid),'boolean')]
    else:
        def held(row):
            contacts=[dict(pair=c['geom_pair'],signed_distance_m=c['signed_distance_m'],normal_force_n=c['normal_force_n']) for c in row['contacts']]
            return row['goal']['success'] is True and row['grasped'] is True and all(v is True for v in row['goal']['condition_values'].values()) and _bilateral_force(dict(object_contacts=contacts),dict(native_binding=native_binding))
        good=[held(row) for row in rows[1:]];status='pass' if good and all(good) else 'unknown';facts=dict(actual_goal_grasp_and_bilateral_force_hold_samples=sum(good),actual_hold_samples=len(good),scope='one_actual_finite_grasp_candidate_not_global_unsolvability')
        measurements=[_measurement(key,value,'count') for key,value in facts.items() if type(value) is int]
    return dict(check_id=cid,status=status,expected_status=expected,measurements=measurements,facts=facts,reason='independent raw observation of explicit private '+kind+' control; not normal entry eligibility')
