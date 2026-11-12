"""Private D59 local-evidence claims; never a proof of complete solvability.

These artifacts are versioned separately from the unchanged VerifierReport v1.
Constructed local states explicitly do not claim a trajectory from seeded reset.
"""
import copy
import math
from task_proposer.contracts import require

ORACLE_PROTOCOL='necessary_local_v2'
AUTOMATIC_SCHEMA='automatic_native_v2'
COVERAGE_SCHEMA='oracle_condition_coverage_v2'
CLAIM_SCHEMA='oracle_local_claim_v1'
EVIDENCE_SCOPE='necessary_conditions_and_local_witnesses_only'
COVERAGE_SCOPE='necessary_geometry_and_local_witnesses_not_complete_policy'
MODES={'source_geometry','kinematic_configuration','kinematic_segment','dynamic_probe','shared_configuration'}
ORIGINS={'original_seed_reset','constructed_local_configuration','constructed_predecessor_configuration'}


def _json(value):
    if value is None or type(value) in (str,bool,int):return True
    if type(value) is float:return math.isfinite(value)
    if isinstance(value,list):return all(_json(v) for v in value)
    if isinstance(value,dict):return all(type(key) is str and _json(v) for key,v in value.items())
    return False


def _exact(value,fields,label):
    require(isinstance(value,dict) and set(value)==set(fields),'invalid '+label+' fields')


def _vector(value):
    return isinstance(value,list) and len(value)==3 and all(type(v) in (int,float) and math.isfinite(v) for v in value)


def _validate_measured_interval(interval,parameters):
    _exact(interval,('kind','source_basis','start','end','complete_required_interval'),'local operation interval')
    require(interval['complete_required_interval'] is True,'required local operation interval incomplete')
    basis=interval['source_basis'];first=interval['start'];last=interval['end']
    require(isinstance(basis,dict) and basis and isinstance(first,dict) and first and isinstance(last,dict) and last,'actual interval basis and endpoints required')
    if interval['kind']=='composite':
        parts=basis.get('required_segments')
        require(isinstance(parts,list) and parts,'all required local segments must be listed')
        return sum(_validate_measured_interval(part,parameters) for part in parts)
    count=basis.get('measured_samples_checked')
    require(type(count) is int and count>=2,'each local segment needs measured endpoint/interior samples')
    if interval['kind']=='joint_sweep':
        a=basis.get('required_start_value');b=basis.get('required_end_value')
        require(all(type(v) in (int,float) and math.isfinite(v) for v in (a,b,first.get('joint_value'),last.get('joint_value'))),'actual finite requested joint interval required')
        require(first['joint_value']==a and last['joint_value']==b,'joint sweep truncated requested interval')
        return count
    a=basis.get('required_start_position_m');b=basis.get('required_end_position_m');axis=basis.get('axis_world');distance=basis.get('required_distance_m')
    require(_vector(a) and _vector(b) and _vector(axis) and _vector(first.get('position_m')) and _vector(last.get('position_m')),'actual source geometry and measured segment endpoints required')
    delta=[y-x for x,y in zip(a,b)];norm=math.sqrt(sum(v*v for v in delta))
    require(type(distance) in (int,float) and math.isfinite(distance) and distance>0 and abs(distance-norm)<=1e-9*max(1.,norm),'necessary geometry interval extent missing or inconsistent')
    require(abs(math.sqrt(sum(v*v for v in axis))-1)<=1e-9 and all(abs(v-distance*direction)<=1e-9*max(1.,distance) for v,direction in zip(delta,axis)),'local interval axis does not span required geometry')
    require(type(basis.get('reference_point')) is str and basis['reference_point'],'measured robot/payload reference point required')
    tolerance=parameters.get('position_tolerance_m')
    require(type(tolerance) in (int,float) and math.isfinite(tolerance) and tolerance>0,'actual local IK position tolerance required')
    for requested,actual in ((a,first),(b,last)):
        require(math.sqrt(sum((x-y)**2 for x,y in zip(requested,actual['position_m'])))<=tolerance,'measured local interval truncates required geometry')
        require(isinstance(actual.get('qpos'),list) and actual['qpos'] and all(type(v) in (int,float) and math.isfinite(v) for v in actual['qpos']),'actual local endpoint robot/payload state required')
    require(len(first['qpos'])==len(last['qpos']),'local segment endpoint state dimensions differ')
    return count


def validate_local_claim(claim,*,check_id,condition_id,task_id,config_hash,seed,status):
    _exact(claim,('schema_version','scope','evidence_mode','full_solution_validated','task_id','check_id','reference_state','operation_interval','samples_checked','parameters'),'local claim')
    require(_json(claim),'local claim must be finite JSON')
    require(claim['schema_version']==CLAIM_SCHEMA and claim['scope']==EVIDENCE_SCOPE and claim['full_solution_validated'] is False,'local claim cannot certify a complete solution')
    require(claim['task_id']==task_id and claim['check_id']==check_id,'local claim task/check identity changed')
    mode=claim['evidence_mode'];require(mode in MODES,'invalid local evidence mode')
    kind=check_id.rsplit('.',1)[-1]
    expected=({'dynamic_probe'} if kind in ('short_stability','push_process') else {'kinematic_segment','dynamic_probe'} if kind in ('local_path','object_sweep','mechanism_sweep') else {'kinematic_configuration'} if kind=='key_poses' else {'shared_configuration'} if kind=='shared_scene' else {'source_geometry','kinematic_configuration','dynamic_probe'})
    require(mode in expected,'local evidence mode cannot substitute another checker')
    state=claim['reference_state']
    _exact(state,('config_hash','seed','condition_id','origin','qpos','dynamically_reached_from_reset'),'reference state')
    require(state['config_hash']==config_hash and state['seed']==seed and state['condition_id']==condition_id,'local claim config/seed/condition identity changed')
    require(state['origin'] in ORIGINS,'local reference state origin missing')
    require(state['dynamically_reached_from_reset'] is (state['origin']=='original_seed_reset'),'constructed local state cannot claim a trajectory from reset')
    require(isinstance(state['qpos'],list) and state['qpos'] and all(type(v) in (int,float) and math.isfinite(v) for v in state['qpos']),'actual finite reference qpos required')
    interval=claim['operation_interval']
    _exact(interval,('kind','source_basis','start','end','complete_required_interval'),'local operation interval')
    require(type(interval['kind']) is str and interval['kind'],'local operation interval kind required')
    require(isinstance(interval['source_basis'],dict) and interval['source_basis'],'actual source basis required for local interval')
    require(isinstance(interval['start'],dict) and isinstance(interval['end'],dict) and type(interval['complete_required_interval']) is bool,'typed local interval endpoints and completeness required')
    require(type(claim['samples_checked']) is int and claim['samples_checked']>=0,'actual local sample count required')
    require(isinstance(claim['parameters'],dict),'actual local checker parameters required')
    require(status in ('pass','fail','unknown'),'explicit local check status required')
    if status=='pass':
        require(interval['complete_required_interval'] and interval['start'] and interval['end'],'pass requires the complete necessary operation interval')
        require(claim['samples_checked']>0 and claim['parameters'],'pass requires actual samples and checker parameters')
        if mode=='kinematic_segment':require(_validate_measured_interval(interval,claim['parameters'])==claim['samples_checked'],'local claim sample accounting differs from measured segments')
        if mode=='dynamic_probe':
            duration=interval['source_basis'].get('required_duration_s');start=interval['start'].get('time_s');end=interval['end'].get('time_s')
            require(all(type(v) in (int,float) and math.isfinite(v) for v in (duration,start,end)) and duration>0 and end-start>=duration-1e-9,'actual complete required dynamic time window missing')
    return True


def make_local_claim(context,spec,*,evidence_mode,reference_qpos,state_origin,operation_interval,samples_checked,parameters):
    claim=dict(schema_version=CLAIM_SCHEMA,scope=EVIDENCE_SCOPE,evidence_mode=evidence_mode,full_solution_validated=False,
        task_id=context.config['definition']['task_id'],check_id=spec.check_id,
        reference_state=dict(config_hash=context.build['config']['sha256'],seed=context.seed,condition_id=spec.condition_id,origin=state_origin,qpos=list(map(float,reference_qpos)),dynamically_reached_from_reset=state_origin=='original_seed_reset'),
        operation_interval=copy.deepcopy(operation_interval),samples_checked=samples_checked,parameters=copy.deepcopy(parameters))
    validate_local_claim(claim,check_id=spec.check_id,condition_id=spec.condition_id,task_id=claim['task_id'],config_hash=context.build['config']['sha256'],seed=context.seed,status='unknown')
    return claim


def validate_profile_protocol(profile):
    protocol=profile.get('oracle_protocol')
    require(protocol in ('necessary_local_v1',ORACLE_PROTOCOL),'unknown necessary-local profile protocol')
    plan=profile.get('native_measurement_plan')
    if protocol==ORACLE_PROTOCOL:
        require(isinstance(plan,dict) and plan.get('schema_version')==AUTOMATIC_SCHEMA,'new local profile requires versioned local collector')
    elif plan is not None:
        require(plan.get('schema_version')!=AUTOMATIC_SCHEMA,'legacy profile cannot certify new local semantics')
    return True


def validate_calibration_protocol(profile,calibration):
    if profile.get('oracle_protocol')==ORACLE_PROTOCOL:
        require(calibration.get('oracle_protocol')==ORACLE_PROTOCOL and calibration.get('full_solution_validated') is False,'legacy calibration cannot certify new local semantics')
    else:require(calibration.get('oracle_protocol')!=ORACLE_PROTOCOL,'local calibration/profile protocol mismatch')
    return True


def validate_local_negative(value,*,profile_sha256,case):
    require(value.get('schema_version')=='native_injected_fault_v2' and value.get('oracle_protocol')==ORACLE_PROTOCOL and value.get('full_solution_validated') is False,'legacy fault cannot certify new local checker semantics')
    require(value.get('profile_sha256')==profile_sha256 and value.get('config_hash')==case['config']['sha256'] and value.get('seed')==case['seed'] and value.get('build_manifest')==case['build_manifest'],'local negative evidence belongs to another profile/config/seed/build')
    if value.get('fault',{}).get('kind') in ('oracle_path_blocked','oracle_object_corridor_blocked','oracle_mechanism_blocked'):
        measured=value.get('measurement',{})
        require(measured.get('status')=='unknown' and type(measured.get('samples_checked')) is int and measured['samples_checked']>0,'local collision negative requires actual candidate sampling')
        require(measured.get('collision_evidence',{}).get('violating_contacts'),'local collision negative lacks measured collision contacts')
        baseline=measured.get('baseline',{})
        require(baseline.get('status')=='pass' and type(baseline.get('samples_checked')) is int and baseline['samples_checked']>0,'negative cannot count an already-unknown base as detected fault')
        require(measured.get('fault_injected') is True and measured.get('positive_interval') and measured['positive_interval']==measured.get('negative_interval'),'negative must compare the same actual interval before and after injection')
    return True


def validate_measurement_claim(measurement,**identity):
    require(isinstance(measurement,dict),'actual local measurement required')
    claim=measurement.get('claim');validate_local_claim(claim,**identity)
    require(type(measurement.get('samples_checked')) is int and measurement['samples_checked']==claim['samples_checked'],'local claim sample count differs from actual measurement')
    return True
