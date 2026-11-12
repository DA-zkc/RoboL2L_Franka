"""Shared necessary geometry and local-witness checks, never a task solver.

Inputs are private measurements collected from an independent native context.
A plan is executable independently of calibration availability. Missing measured
geometry is not evidence of impossibility and cannot qualify any seed.
"""
from dataclasses import dataclass
import math
from task_proposer.contracts import require


class MissingChecker(ValueError):
    """Global implementation fault; retrying seeds cannot repair this."""


@dataclass(frozen=True)
class CheckSpec:
    check_id: str
    kind: str
    condition_id: str | None
    profile_ref: str


def result(status, reason, /, **measurements):
    return dict(status=status,reason=reason,measurements=measurements)


def _finite(x):
    return type(x) in (float,int) and math.isfinite(x)


def evaluate_geometry(kind, m):
    """Judge measured necessary geometry. All lengths are in the stated frame.

    Certificates identify source-derived *interior/functional* geometry; outer
    collision bounds are never substituted for cavity, aperture or hook data.
    """
    if 'native_geometry_witness' in m:
        witness=m['native_geometry_witness']
        require(m.get('source_functional_records') is not None,'actual source/native geometry evidence required')
        normalized=normalize_witness(witness)
        return result(normalized['status'],normalized['reason'],**m)
    if kind in ('fit','thread') and 'bore_measurement' in m:
        from runtime_plugins.tg_generated_env.apertures import through_bore
        require(m.get('source_certificate'),'source-verified actual bore geometry required')
        bore=m['bore_measurement']
        ok=through_bore(bore['a'],bore['b'],bore['radial_half_extents'],bore['profile'],cross_section=bore['cross_section'])
        return result('pass' if ok else 'fail','actual_source_cross_section_fits' if ok else 'actual_source_cross_section_contradiction',**m)
    fields={
        'clearance':('available_m','required_m'),
        'grasp':('object_width_m','gripper_width_m','contact_span_m'),
        'support':('support_half_extents_m','object_half_extents_m','com_offset_m','support_gap_m','max_support_gap_m'),
        'cavity':('source_certificate','object_extents_m','cavity_extents_m','entry_extents_m','retreat_clearance_m','required_retreat_m'),
        'fit':('source_certificate','male_radius_m','female_radius_m','axis_error_rad','max_axis_error_rad','available_depth_m','required_depth_m'),
        'thread':('source_certificate','needle_radius_m','ring_radius_m','axis_error_rad','max_axis_error_rad','front_clearance_m','back_clearance_m','required_clearance_m'),
        'hang':('source_certificate','installed','hook_radius_m','hole_radius_m','support_overlap_m','release_clearance_m','required_release_m'),
        'joint':('native_joint_type','expected_joint_type','axis_norm','target_interval','native_limits','mechanism','expected_mechanism','unreleased_latch'),
        'push':('source_certificate','support_gap_m','max_support_gap_m','contact_height_m','object_height_m','corridor_width_m','object_width_m'),
    }
    require(kind in fields,'unknown geometry checker')
    if any(k not in m for k in fields[kind]):return result('unknown','required_geometry_measurement_missing')
    def nums(keys):return all(_finite(m[k]) for k in keys)
    def vec(key,n):return isinstance(m[key],(list,tuple)) and len(m[key])==n and all(_finite(v) for v in m[key])
    certificate=kind in ('cavity','fit','thread','hang','push')
    if certificate and not m['source_certificate']:return result('unknown','source_functional_geometry_certificate_missing')
    ok=False
    if kind=='clearance':
        require(nums(fields[kind]),'nonfinite clearance geometry');ok=m['available_m']>=m['required_m']>=0
    elif kind=='grasp':
        require(nums(fields[kind]),'nonfinite grasp geometry');ok=0<m['object_width_m']<=m['gripper_width_m'] and m['contact_span_m']>0
    elif kind=='support':
        require(all(vec(k,2) for k in fields[kind][:3]) and nums(fields[kind][3:]),'invalid support geometry')
        ok=all(a>0 and b>0 and abs(c)<a for a,b,c in zip(m['support_half_extents_m'],m['object_half_extents_m'],m['com_offset_m'])) and abs(m['support_gap_m'])<=m['max_support_gap_m']
    elif kind=='cavity':
        require(vec('object_extents_m',3) and vec('cavity_extents_m',3) and vec('entry_extents_m',2) and nums(fields[kind][-2:]),'invalid cavity geometry')
        ok=all(0<a<=b for a,b in zip(m['object_extents_m'],m['cavity_extents_m'])) and all(0<a<=b for a,b in zip(m['object_extents_m'][:2],m['entry_extents_m'])) and m['retreat_clearance_m']>=m['required_retreat_m']>=0
    elif kind in ('fit','thread'):
        require(nums(fields[kind][1:]),'invalid aperture geometry')
        male,female=('male_radius_m','female_radius_m') if kind=='fit' else ('needle_radius_m','ring_radius_m')
        ok=0<m[male]<m[female] and 0<=m['axis_error_rad']<=m['max_axis_error_rad']
        if kind=='fit':ok=ok and m['available_depth_m']>=m['required_depth_m']>0
        else:ok=ok and min(m['front_clearance_m'],m['back_clearance_m'])>=m['required_clearance_m']>0
    elif kind=='hang':
        require(type(m['installed']) is bool and nums(fields[kind][2:]),'invalid suspension geometry')
        ok=m['installed'] and 0<m['hook_radius_m']<m['hole_radius_m'] and m['support_overlap_m']>0 and m['release_clearance_m']>=m['required_release_m']>=0
    elif kind=='joint':
        require(vec('target_interval',2) and vec('native_limits',2) and _finite(m['axis_norm']) and type(m['unreleased_latch']) is bool,'invalid mechanism geometry')
        lo,hi=m['target_interval'];a,b=m['native_limits']
        ok=a<=lo<=hi<=b and abs(m['axis_norm']-1)<1e-6 and m['native_joint_type']==m['expected_joint_type'] and m['mechanism']==m['expected_mechanism'] and not m['unreleased_latch']
    elif kind=='push':
        require(nums(fields[kind][1:]),'invalid push geometry')
        ok=abs(m['support_gap_m'])<=m['max_support_gap_m'] and 0<=m['contact_height_m']<=m['object_height_m'] and m['corridor_width_m']>=m['object_width_m']>0
    return result('pass' if ok else 'fail','necessary_geometry_satisfied' if ok else 'measured_geometry_contradiction',**m)


def normalize_witness(value):
    require(value.get('status') in ('pass','fail','unknown') and value.get('reason'),'invalid local witness result')
    if value['status']=='pass':
        require(value.get('samples_checked',0)>0 or value.get('iterations',0)>0,'positive measured local witness required')
    return value


def evaluate_shared_scene(m):
    """Check required ordering/state/terminal packing; no whole-task rollout."""
    if not {'condition_ids','edges','terminal_boxes','state_requirements'}<=set(m):return result('unknown','shared_scene_measurements_missing')
    ids=m['condition_ids'];require(len(ids)==len(set(ids)),'duplicate shared-scene goal')
    edges=m['edges'];pending=set(ids);done=set()
    require(all(len(e)==2 and set(e)<=pending for e in edges),'unknown dependency endpoint')
    while pending:
        ready={node for node in pending if all(a in done for a,b in edges if b==node)}
        if not ready:return result('fail','dependency_cycle')
        pending-=ready;done|=ready
    # Requirements on a single joint at the same stage must intersect. Different
    # ordered stages can intentionally request different states (open/close).
    grouped={}
    for row in m['state_requirements']:
        key=(row['stage'],row['joint']);lo,hi=row['interval'];require(_finite(lo) and _finite(hi) and lo<=hi,'invalid state requirement')
        a,b=grouped.get(key,(lo,hi));grouped[key]=(max(a,lo),min(b,hi))
        if grouped[key][0]>grouped[key][1]:return result('fail','incompatible_shared_joint_state')
    boxes=m['terminal_boxes']
    for i,a in enumerate(boxes):
        for b in boxes[i+1:]:
            if a['entity']==b['entity'] or a.get('stage')!=b.get('stage'):continue
            if all(min(a['upper_m'][k],b['upper_m'][k])>max(a['lower_m'][k],b['lower_m'][k]) for k in range(3)):
                return result('fail','simultaneous_terminal_occupancy_conflict')
    if not m.get('geometry_complete',False):return result('unknown','shared_scene_local_space_evidence_missing')
    return result('pass','dependency_state_and_terminal_space_compatible',**m)


def _geometry(context,spec):return evaluate_geometry(spec.kind,context.measurements.get(spec.check_id,{}))
def _shared(context,spec):return evaluate_shared_scene(context.measurements.get(spec.check_id,{}))
def _witness(context,spec):
    if spec.check_id not in context.measurements:return result('unknown','required_local_witness_missing')
    return normalize_witness(context.measurements[spec.check_id])


CHECKERS={kind:_geometry for kind in ('clearance','grasp','support','cavity','fit','thread','hang','joint','push')}
CHECKERS.update({kind:_witness for kind in ('key_poses','local_path','object_sweep','mechanism_sweep','short_stability','push_process')})
CHECKERS['shared_scene']=_shared


def run_checks(context,plan,heartbeat,*,checkers=None):
    available=CHECKERS if checkers is None else checkers
    missing={spec.kind for spec in plan}-set(available)
    if missing:raise MissingChecker('global required checker implementation missing: '+','.join(sorted(missing)))
    checks=[]
    for spec in plan:
        heartbeat();value=available[spec.kind](context,spec)
        refs=context.evidence.get(spec.check_id,[])
        status=value['status'];reason=value['reason']
        if status in ('pass','fail') and not refs:status='unknown';reason='required_measured_evidence_missing'
        checks.append(dict(check_id=spec.check_id,status=status,required=True,profile_ref=spec.profile_ref,measurements=[],evidence_refs=list(refs),reason=reason))
    return checks


def aggregate_condition_checks(context,plan,checks,*,config_hash,seed):
    """Fixed profile check kinds with exact private per-condition coverage."""
    expected={s.check_id:s for s in plan};found={c['check_id']:c for c in checks}
    require(len(found)==len(checks) and set(found)<=set(expected),'duplicate or unplanned Oracle check')
    from .oracle_scope import ORACLE_PROTOCOL,COVERAGE_SCHEMA,COVERAGE_SCOPE,validate_measurement_claim
    local_v2=getattr(context,'profile',{}).get('oracle_protocol')==ORACLE_PROTOCOL
    grouped={};rows=[]
    for cid,spec in expected.items():
        c=found.get(cid,dict(check_id=cid,status='unknown',reason='required_condition_measurement_missing',evidence_refs=[]))
        require(c['status'] in ('pass','fail','unknown'),'invalid per-condition status')
        status=c['status'] if c['evidence_refs'] or c['status']=='unknown' else 'unknown'
        row=dict(check_id=cid,condition_id=spec.condition_id,kind=spec.kind,status=status,reason=c['reason'],evidence_refs=list(c['evidence_refs']))
        if local_v2:
            import copy
            claim=context.measurements.get(cid,{}).get('claim')
            require(claim is not None or status=='unknown','required measured local claim missing')
            if claim is not None:validate_measurement_claim(context.measurements[cid],check_id=cid,condition_id=spec.condition_id,task_id=context.config['definition'].get('task_id'),config_hash=config_hash,seed=seed,status=status)
            row['claim']=copy.deepcopy(claim)
        rows.append(row);grouped.setdefault(spec.kind,[]).append(row)
    aggregate=[]
    for kind,items in grouped.items():
        statuses={r['status'] for r in items}
        status='fail' if 'fail' in statuses else 'unknown' if 'unknown' in statuses else 'pass'
        aggregate.append(dict(check_id='oracle.'+kind,status=status,required=True,profile_ref=plan[0].profile_ref,
            measurements=[],evidence_refs=sorted({e for row in items for e in row['evidence_refs']}),
            reason='all_required_conditions_measured' if status=='pass' else 'per_condition_evidence_incomplete_or_failed'))
    coverage=dict(schema_version='oracle_condition_coverage_v1',task_id=context.config['definition'].get('task_id'),
                  config_hash=config_hash,seed=seed,checks=rows,
                  scope='necessary_geometry_and_local_witnesses_not_complete_policy')
    if local_v2:coverage.update(schema_version=COVERAGE_SCHEMA,scope=COVERAGE_SCOPE,oracle_protocol=ORACLE_PROTOCOL,full_solution_validated=False)
    return aggregate,coverage
