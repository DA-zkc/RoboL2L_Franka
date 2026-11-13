"""Calibration-only physical variants inside the actual public source domains."""
import copy
import hashlib
import math
from task_proposer.identity import canonical
from task_proposer.bindings import validate_resolution
from task_proposer.contracts import require


def derive_calibration_variant(config,inputs):
    """Translate the complete initial scene without rebuilding its operation graph.

    This proposes a distinct configuration, never a physical success. The real
    native calibration must still establish both configurations' validity.
    """
    def validate(value,task):
        bound=dict(inputs,approved_task=task)
        validate_resolution(dict(status='resolved',diagnostics=[],config=value),bound,mode='calibration')
    validate(config,inputs['approved_task'])
    poses=config['initialization_parameters'];require(poses,'initial scene required')
    domains={pose['entity']:[] for pose in poses}
    for wrapper in inputs['profiles']:
        for domain in wrapper['parameter_domains']:
            if domain['field']=='position_m' and domain['entity'] in domains:domains[domain['entity']].append(domain)
    require(all(domains.values()),'complete source position domains required')
    options=[]
    for axis in (0,1):
        lower=-math.inf;upper=math.inf;scales=[];sources=[]
        for pose in poses:
            radius=pose['position_radius_m']
            if radius>0:scales.append(radius/2)
            for domain in domains[pose['entity']]:
                lo,hi=domain['lower'][axis],domain['upper'][axis];origin=pose['position_m'][axis]
                if lo is not None:lower=max(lower,lo-origin)
                if hi is not None:upper=min(upper,hi-origin)
                if lo is not None and hi is not None and hi>lo:scales.append((hi-lo)/4)
                sources.append(dict(entity=pose['entity'],source_ref=domain['source_ref'],lower=lo,upper=hi,origin=origin))
        for sign in (1,-1):
            room=upper if sign>0 else -lower
            if room<=0:continue
            candidates=[v for v in scales if math.isfinite(v) and v>0]
            if math.isfinite(room):candidates.append(room/2)
            if not candidates:continue
            distance=min(candidates);distance=min(distance,room) if math.isfinite(room) else distance
            if not math.isfinite(distance) or distance<=0:continue
            delta=sign*distance
            if not all(p['position_m'][axis]+delta!=p['position_m'][axis] for p in poses):continue
            options.append((abs(delta),axis,delta,sources))
    if not options:return dict(status='unavailable',reason='no_source_backed_nonzero_shared_xy_variant',product_unsupported=False,qualified=False)
    rejected=[]
    for _,axis,delta,sources in sorted(options,key=lambda row:(row[0],row[1],row[2]<0)):
        variant=copy.deepcopy(config)
        for pose in variant['initialization_parameters']:pose['position_m'][axis]+=delta
        digest=hashlib.sha256(canonical(variant).encode()).hexdigest()[:16]
        variant['definition']['task_id']='calibration-'+digest
        try:validate(variant,variant['definition'])
        except ValueError as exc:
            rejected.append(dict(axis=axis,translation_m=delta,reason=str(exc)));continue
        break
    else:return dict(status='unavailable',reason='source_domain_variants_rejected',attempts=rejected,product_unsupported=False,qualified=False)
    definition=copy.deepcopy(variant['definition']);definition['task_id']=config['definition']['task_id']
    require(definition==config['definition'],'calibration variant changed approved operation graph')
    return dict(status='derived',config=variant,qualified=False,derivation=dict(kind='source_domain_rigid_initial_scene_translation',axis=axis,translation_m=delta,domains=sources,scale_basis='half existing source position radius, quarter finite domain width, or half available bound interval; smallest finite positive value',preserved='all entities/assets/relations/operations/goals/profiles; only new calibration task id and initial XY centers',scope='candidate_for_actual_calibration_not_a_qualification_or_task_domain_limit'))
