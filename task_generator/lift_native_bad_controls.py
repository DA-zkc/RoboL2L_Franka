"""Read-only source physics/search fault mapping, never normal seed eligibility."""
import copy
import hashlib
import math
import xml.etree.ElementTree as ET
from task_proposer.artifacts import read_ref
from task_proposer.contracts import require,unique
from task_proposer.identity import canonical
from .physics import PHYSICS_CHECKS,judge_native
from .importers.native_check import FIELDS
from .lift_verifier import SEED_CHECKS,_check,_measurement,_same_numeric,register,validate_evaluation,unknown_report
from .verifier import combine_checks

PHYSICS_PRODUCER_SHA='6f53982601360d2a9124a219cc5e9be8eca435b77549f845d39e400f3b4aaa2f'
SEARCH_PRODUCER_SHA='37f507b545b1082270b4422f432d019fd9bd171a6c8dd9936508f820ed1ba622'
PHYSICS_FAULTS=dict(nonfinite_target_velocity='native_state_finite',zero_dynamic_group_mass='mass_inertia_valid',out_of_source_joint_limit='joint_limits',missing_target_collision='collision_geometry',target_intersects_source_table='penetration',target_outside_workspace='target_workspace')
SEARCH_FAULTS={'ik_search_miss':('oracle.key_poses','finite_ik_search_exhausted'),'path_search_miss':('oracle.local_approach','candidate_sweep_joint_limit'),'missing_true_pad_contact':('oracle.attached_lift','bilateral_gripper_contact_missing')}


def _finite(value):return type(value) in (int,float) and math.isfinite(value)


def _measurements(value,ngeom):
    require(set(value)=={'finite','mass_inertia_valid','max_revolute_violation_rad','max_prismatic_violation_m','target_collision_present','contacts','target_positions_m'},'complete raw native measurements required')
    require(all(type(value[k]) is bool for k in ('finite','mass_inertia_valid','target_collision_present')),'actual typed native measurement flags required')
    require(all(_finite(value[k]) and value[k]>=0 for k in ('max_revolute_violation_rad','max_prismatic_violation_m')),'finite actual joint excess required')
    require(len(value['target_positions_m'])==1 and len(value['target_positions_m'][0])==3 and all(_finite(x) for x in value['target_positions_m'][0]),'actual single target position required')
    for c in value['contacts']:
        pair=c['geom_pair'];require(len(pair)==2 and pair==sorted(pair) and len(set(pair))==2 and all(type(x) is int and 0<=x<ngeom for x in pair) and _finite(c['penetration_m']) and c['penetration_m']>=0,'actual numeric source contact pairs/depths required')


def physics_fault_outcomes(sidecar,evaluation,*,joint_names,cap_profile):
    fields=sidecar['model_fields'];arrays=sidecar['native_binding_arrays'];target=sidecar['target'];support=sidecar['support'];baseline=sidecar['baseline']['measurements'];rows=sidecar['physics_fault_controls']
    require(len(rows)==len(PHYSICS_FAULTS) and {r['name'] for r in rows}==set(PHYSICS_FAULTS),'complete unique six physics faults required');unique([r['name'] for r in rows],'physics control')
    require(len(joint_names)==fields['njnt'],'actual exported joint name inventory required');_measurements(baseline,fields['ngeom'])
    require(all(c['status']=='pass' for c in judge_native(baseline,cap_profile)),'source physics baseline is not a measured positive')
    body=target['body_id'];joint_bodies=set(arrays['jnt_bodyid']);group={body}
    while True:
        more=group|{i for i,parent in enumerate(arrays['body_parentid']) if parent in group and i not in joint_bodies}
        if more==group:break
        group=more
    bounded=next(i for i in range(fields['njnt']) if fields['jnt_limited'][i] and fields['jnt_type'][i] in (2,3));value=fields['jnt_range'][bounded][1]+.1
    geoms=sorted(g['geom_id'] for g in target['collision_geometry']);require(geoms and all(fields['geom_contype'][g] or fields['geom_conaffinity'][g] for g in geoms),'actual active target collision source required')
    outcomes=[]
    for row in rows:
        kind=row['name'];cid=PHYSICS_FAULTS[kind];require(row['check_id']==cid and row['expected_status']=='fail','fault cannot choose check ID or expected status')
        m=row['measurements'];_measurements(m,fields['ngeom']);expected=copy.deepcopy(baseline)
        if kind=='nonfinite_target_velocity':
            patch=dict(field='data.qvel',index=target['qvel_indices'][0],value='NaN',solver_advanced=False);expected['finite']=False
        elif kind=='zero_dynamic_group_mass':
            patch=dict(weld_body_ids=sorted(group),body_mass=0,body_inertia=0,solver_advanced=False);expected['mass_inertia_valid']=False
        elif kind=='out_of_source_joint_limit':
            patch=dict(joint_name=joint_names[bounded],qpos_index=arrays['jnt_qposadr'][bounded],value=value,solver_advanced=False);expected['max_prismatic_violation_m' if fields['jnt_type'][bounded]==2 else 'max_revolute_violation_rad']=max(value-fields['jnt_range'][bounded][1],0.)
        elif kind=='missing_target_collision':
            patch=dict(geom_ids=geoms,contype=0,conaffinity=0,solver_advanced=False);expected['target_collision_present']=False
        elif kind=='target_intersects_source_table':
            patch=dict(qpos_index=target['qpos_indices'][2],value=support['point_m'][2],source_table_geom=support['geom_ids'][0],forward_only=True);expected['target_positions_m'][0][2]=patch['value'];expected['contacts']=m['contacts']
            require(m['contacts'] and all(support['geom_ids'][0] in c['geom_pair'] and bool(set(c['geom_pair'])&set(geoms)) and c['penetration_m']>0 for c in m['contacts']),'penetration fault lacks actual target/source-support contact')
        else:
            patch=dict(qpos_index=target['qpos_indices'][0],value=cap_profile['workspace_bounds_m'][1][0]+1,forward_only=True);expected['target_positions_m'][0][0]=patch['value'];expected['contacts']=m['contacts']
        require(row['injection']==patch,'actual explicit source fault patch changed')
        require(_same_numeric(m,expected),'raw fault measurements differ from exact controlled change')
        old=judge_native(m,cap_profile);require(row['checks']==old and row['observed_status']==next(c['status'] for c in old if c['check_id']==cid),'recorded source judgment differs from raw native measurements')
        status=next(c['status'] for c in judge_native(m,evaluation) if c['check_id']==cid)
        facts=dict(injection=patch,raw_measurements=m,selected_profile_rejudged=True,positive_qualification=False,source_scope='explicit_private_fault_copy_not_policy_trajectory')
        outcomes.append(dict(kind=kind,check_id=cid,status=status,expected_status='fail',facts=facts,measurements=[],reason='actual bound source fault raw measurements rejudged under selected numeric profile'))
    return outcomes


def search_control_outcomes(search,sidecar,dynamic,*,joint_names):
    require(search.get('schema_version')=='private_lift_search_controls_v1' and search.get('qualified') is False,'explicit source search controls required')
    checks=search['model_comparison']['checks'];require(search['model_comparison']['status']=='pass' and len(checks)==len(FIELDS) and {c['field'] for c in checks}==set(FIELDS) and all(c['pass'] is True for c in checks),'actual41-field search/source comparison incomplete')
    caps=dynamic['metadata']['applied_physics_profile'];p=search['search_parameters']
    expected=dict(attempts=8,max_iterations=100,position_tolerance_m=.002,rotation_tolerance_rad=math.radians(5),damping=.0001,max_joint_step=.1,rotation_weight_m_per_rad=.1,max_penetration_m=caps['max_penetration_m'],allowed_contact_depth_m=caps['allowed_contact_depth_m'],sweep_translation_step_m=.005,sweep_rotation_step_rad=math.radians(2),sweep_joint_step=math.radians(2))
    require(p==expected,'source finite search budget/geometry parameters changed')
    positives=search['key_pose_positive_controls'];require(len(positives)==3 and {x['phase'] for x in positives}=={'approach','descend','grasp_hold'},'source three positive consistency guards incomplete')
    for row in positives:
        result=row['result'];require(result['status']=='pass' and _finite(result['position_error_m']) and 0<=result['position_error_m']<=p['position_tolerance_m'] and _finite(result['rotation_error_rad']) and 0<=result['rotation_error_rad']<=p['rotation_tolerance_rad'],'source pose guard contradicts raw error measurements')
        require(len(result['qpos'])==sidecar['model_fields']['nq'] and all(_finite(x) for x in result['qpos']) and type(result['attempts_used']) is int and 0<result['attempts_used']<=p['attempts'] and type(result['iterations']) is int and 0<result['iterations']<=p['attempts']*p['max_iterations'],'finite actual source pose guard state/budget required')
    rows=search['bad_cases'];require(len(rows)==3 and {r['kind'] for r in rows}==set(SEARCH_FAULTS),'complete unique three unknown search controls required');unique([r['kind'] for r in rows],'search control')
    outcomes=[]
    for row in rows:
        kind=row['kind'];cid,reason=SEARCH_FAULTS[kind];observed=row['observed']
        require(row['check_id']==cid and row['expected_status']=='unknown' and observed['status']=='unknown' and observed['reason']==reason,'finite search/contact absence cannot become physical impossibility or success')
        if kind=='ik_search_miss':
            require(row['target_position_m']==[100.,100.,100.] and observed['attempts_used']==p['attempts'] and observed['iterations']==p['attempts']*p['max_iterations'] and _finite(observed['best_position_error_m']) and observed['best_position_error_m']>p['position_tolerance_m'] and _finite(observed['best_rotation_error_rad']),'actual finite exhausted IK budget/raw residual missing')
        elif kind=='path_search_miss':
            source=next(r for r in reversed(dynamic['rows']) if r['phase']=='approach');target=copy.deepcopy(source['qpos']);i=joint_names.index('robot0_joint1');target[sidecar['native_binding_arrays']['jnt_qposadr'][i]]=sidecar['model_fields']['jnt_range'][i][1]+.1
            require(row['target_qpos']==target and type(observed['samples_checked']) is int and observed['samples_checked']>0,'actual finite source candidate sweep patch/count changed')
        else:require(observed['samples_checked']==0,'missing true bilateral pad control unexpectedly attached')
        facts=dict(raw_observed=observed,positive_qualification=False,source_positive_guards=3,scope='unknown_classification_negative_only_not_source_search_process_origin_attestation',own_search_execution_origins_recorded=False,baseline_runtime_and_model_referenced=True)
        outcomes.append(dict(kind=kind,check_id=cid,status='unknown',expected_status='unknown',facts=facts,measurements=[],reason='finite source search/contact absence remains unknown; no physical impossibility or positive qualification claim'))
    return outcomes


def control_report(task_id,config_hash,profile_id,seed,check_id,status,evidence,measurements,reason):
    require(check_id in SEED_CHECKS and status in ('pass','fail','unknown'),'known target seed check required')
    checks=unknown_report(task_id,config_hash,profile_id,seed,'not measured by this specific source physics/search control')['checks']
    checks=[_check(check_id,status,profile_id,evidence,reason,measurements) if c['check_id']==check_id else c for c in checks]
    return combine_checks(task_id,config_hash,seed,profile_id,SEED_CHECKS,checks)


def native_fault_reports(producer,sample,physics_ref,search_ref,*,evaluation_profile_ref):
    """Validate existing real source controls and publish no new native claims.

    `sample` must come from producer.load_sample with physics_ref as its native
    binding sidecar. New numeric judgments use the selected evaluation, while
    old source checks are only integrity guards against the measured boundcaps.
    """
    root=producer.root;side=read_ref(physics_ref,root);search=read_ref(search_ref,root)
    require(side.get('schema_version')=='lift_native_binding_v1' and side.get('qualified') is False and side.get('profile_enabled') is False,'actual unqualified native control sidecar required')
    require(sample.get('supplement') is not None and side==sample['supplement'],'control sidecar differs from producer-validated actual41-field binding')
    require(side['producer']['sha256']==PHYSICS_PRODUCER_SHA and search['producer']['sha256']==SEARCH_PRODUCER_SHA,'source control producer version changed')
    read_ref(side['producer'],json_value=False);read_ref(search['producer'],json_value=False)
    require(side['config']==sample['build']['config'] and side['build_manifest']==sample['dynamic']['binding']['build_manifest'] and side['source_witness']==sample['dynamic_ref'],'physics controls borrowed another task/build/witness')
    require(side['execution']==sample['dynamic']['binding']['execution'] and side['execution']['code_manifest']==read_ref(sample['entry']['runtime_lock'],root)['code_manifest'],'physics source baseline runtime/code changed')
    require(side['exported_model'] in sample['build']['native_files'] and search['native_binding']==physics_ref and search['dynamic_witness']==sample['dynamic_ref'],'actual exported model/search/native input graph changed')
    fields=side['model_fields'];require(set(fields)==set(FIELDS) and len(fields)==41 and hashlib.sha256(canonical(fields).encode()).hexdigest()==side['model_fields_sha256']==sample['model_fields_sha256'],'complete actual41-field physical model binding changed')
    require((sample['label'],sample['seed']) in {tuple(row) for row in producer.run['planned']},'source bad controls were not part of measured calibration run')
    evaluation=read_ref(evaluation_profile_ref);validate_evaluation(evaluation,sample['cap_profile'])
    tree=ET.fromstring(read_ref(side['exported_model'],json_value=False));world=tree.find('worldbody');require(world is not None,'actual exported worldbody missing')
    joint_names=[el.get('name') for el in world.iter() if el.tag in ('joint','freejoint')];require(all(joint_names) and len(set(joint_names))==len(joint_names)==fields['njnt'],'actual exported joint inventory changed')
    outcomes=physics_fault_outcomes(side,evaluation,joint_names=joint_names,cap_profile=sample['cap_profile'])
    outcomes+=search_control_outcomes(search,side,sample['dynamic'],joint_names=joint_names)
    registry=dict(sample['registry'])
    for ref in (physics_ref,search_ref,evaluation_profile_ref,side['producer'],search['producer'],side['source_witness'],side['exported_model'],sample['entry']['runtime_lock']):register(registry,ref)
    reports=[];bad_cases=[]
    for outcome in outcomes:
        kind=outcome['kind'];cid=outcome['check_id'];status=outcome['status'];raw=physics_ref if kind in PHYSICS_FAULTS else search_ref
        if kind in PHYSICS_FAULTS:outcome['facts'].update(producer_captures_and_validates_fresh_binding=True,fresh_binding_field_persisted=False,execution_record_is_validated_baseline_copy=True)
        report=control_report(sample['entry']['task_id'],sample['build']['config']['sha256'],sample['config']['verification_profile'],sample['seed'],cid,status,list(registry),outcome['measurements'],outcome['reason'])
        reports.append(dict(label=sample['label'],kind=kind,report=report,facts=outcome['facts']))
        bad_cases.append(dict(kind=kind,check_id=cid,task_id=sample['entry']['task_id'],seed=sample['seed'],config=sample['build']['config'],build_manifest=sample['entry']['build'],expected_status=outcome['expected_status'],observed_status=status,status='detected' if status==outcome['expected_status'] else 'not_detected',raw_evidence=raw))
    return dict(schema_version='lift_native_bad_control_reports_v1',reports=reports,bad_cases=bad_cases,evidence_registry=registry,diagnostics=[],qualified=False,normal_entry_eligible=False)
