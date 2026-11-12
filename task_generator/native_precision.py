"""Bind measured local clearance to sampling and the interacting source pairs."""
import math
from task_proposer.contracts import require


def precision_parameters(parameters, measurement, *, precision_pairs, divisor=4, rotation_radius_m=None):
    clearance=measurement.get('minimum_clearance_m')
    require(type(clearance) in (int,float) and math.isfinite(clearance) and clearance>0,'positive measured source clearance required')
    require(type(divisor) in (int,float) and math.isfinite(divisor) and divisor>=4,'precision sampling divisor must be at least four')
    step=clearance/divisor;result=dict(parameters)
    result['sweep_translation_step_m']=min(parameters['sweep_translation_step_m'],step)
    if rotation_radius_m is not None:
        require(math.isfinite(rotation_radius_m) and rotation_radius_m>0,'positive actual rotational extent required')
        result['sweep_rotation_step_rad']=min(parameters['sweep_rotation_step_rad'],step/rotation_radius_m)
    caps=dict(parameters.get('allowed_contact_depth_m',{}))
    for a,b in precision_pairs:
        require(type(a) is int and type(b) is int and a>=0 and b>=0 and a!=b,'actual distinct precision collision IDs required')
        pair=':'.join(map(str,sorted((a,b))))
        caps[pair]=min(caps.get(pair,parameters['max_penetration_m']),step)
    result['allowed_contact_depth_m']=caps
    return result


def measure_precision_parameters(context, condition, parameters, *, divisor=4):
    """Read actual target geometry; zero support contact is not a zero bore width."""
    if condition['predicate'] not in ('inserted','threaded','hung'):
        return dict(status='not_applicable',parameters=dict(parameters))
    import numpy as np
    from runtime_plugins.tg_generated_env.functional_geometry import collect_functional_records
    from runtime_plugins.tg_generated_env.native_domain import native_physical_geoms
    from task_generator.native_candidates import functional_clearance
    source=collect_functional_records(context,condition);records=source['records']
    # Hanging deliberately reaches a bore wall. Sampling uses the available
    # central channel at the actual orientation, while the original checker
    # independently measures the wall contact and source penetration bound.
    centered=condition['predicate']=='hung'
    measurement=functional_clearance(records,center_axis=centered)
    if measurement is None or measurement.get('minimum_clearance_m') is None or measurement['minimum_clearance_m']<=0:
        return dict(status='unknown',reason='finite_target_has_no_measured_positive_precision_channel',parameters=dict(parameters),measurement=measurement,source_records=source)
    bore=next(r for r in records if r['kind']=='bore');shaft=next(r for r in records if r['kind']=='shaft')
    lookup=context.entry.sim.model.geom_name2id
    pairs=[(int(lookup(a)),int(lookup(b))) for a in bore['native_refs']['geoms'] for b in shaft['native_refs']['geoms']]
    body=context.bindings[condition['subject'].split('.')[0]]['body_id'];origin=context.data.xpos[body]
    radius=max(float(np.linalg.norm(context.data.geom_xpos[g]-origin))+float(np.linalg.norm(context.model.geom_aabb[g][:3]))+float(np.linalg.norm(context.model.geom_aabb[g][3:])) for g in native_physical_geoms(context.model,body))
    actual=precision_parameters(parameters,measurement,precision_pairs=pairs,divisor=divisor,rotation_radius_m=radius)
    return dict(status='pass',parameters=actual,measurement=measurement,source_records=source,precision_pairs=[list(pair) for pair in pairs],rotation_radius_m=radius,channel_mode='source_center_channel_at_actual_orientation' if centered else 'actual_target_channel')
